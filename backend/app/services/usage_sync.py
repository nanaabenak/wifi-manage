"""Automated Ruijie client and traffic synchronization.

Ruijie reports traffic per **MAC**; NetManager bills per **subscription**. This
module owns that translation:

    Ruijie STA row (MAC, IP, username, counters)
      → NetManager device        (subscription_devices.mac_normalized)
      → NetManager customer      (device → subscription → customer)
      → the customer's active subscription
      → usage

Two identification paths are used, strongest first. The portal identity
(`userName`, i.e. the voucher code or account username NetManager provisioned)
is authoritative when Ruijie returns it; otherwise a MAC already bound to a
device resolves the owner. A MAC that resolves to nobody is stored unattributed
rather than guessed at — see `RUIJIE_VERIFICATION.md` test 13, where STA →
credential correlation is still UNKNOWN.

Counter units are undocumented (`RUIJIE_API_NOTES.md` UNKNOWN #9). Samples are
always stored raw; they only convert to MB when an operator sets
`RUIJIE_TRAFFIC_UNIT` after lab verification.

The V1.00 CSV/XLSX import remains the fallback path and is untouched by this
module — see `recompute_usage_from_import()`.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.subscription import ProviderResource, Subscription, SubscriptionCredential
from app.models.subscription_device import SubscriptionDevice
from app.models.usage import SubscriptionTrafficRecord
from app.providers.network import CapabilityDisabled, ProviderError, get_network_provider
from app.services.devices import normalize_mac, upsert_device
from app.services.usage import record_usage_snapshot

logger = logging.getLogger("app.services.usage_sync")

STA_SOURCE = "ruijie_sta"
IMPORT_SOURCE = "import"

#: Subscriptions that may receive attributed traffic.
ATTRIBUTABLE_STATUSES = ("active", "pending_provision", "quota_exhausted")

#: Multipliers to MB. "unknown" is deliberately absent: no guess is made.
UNIT_TO_MB = {
    "bytes": Decimal(1) / Decimal(1024 * 1024),
    "kb": Decimal(1) / Decimal(1024),
    "mb": Decimal(1),
    "gb": Decimal(1024),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SyncStats:
    """Everything the job run records about one synchronization pass."""

    clients_seen: int = 0
    devices_created: int = 0
    devices_updated: int = 0
    records_processed: int = 0
    records_duplicate: int = 0
    records_rejected: int = 0
    records_unattributed: int = 0
    subscriptions_updated: int = 0
    pages_fetched: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    def reject(self, reason: str) -> None:
        self.records_rejected += 1
        self.reasons[reason] = self.reasons.get(reason, 0) + 1

    def note(self, reason: str) -> None:
        self.reasons[reason] = self.reasons.get(reason, 0) + 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "clients_seen": self.clients_seen,
            "devices_created": self.devices_created,
            "devices_updated": self.devices_updated,
            "records_processed": self.records_processed,
            "records_duplicate": self.records_duplicate,
            "records_rejected": self.records_rejected,
            "records_unattributed": self.records_unattributed,
            "subscriptions_updated": self.subscriptions_updated,
            "pages_fetched": self.pages_fetched,
            "reasons": self.reasons,
        }


@dataclass
class Resolution:
    subscription: Optional[Subscription]
    matched_by: str
    reason: Optional[str] = None


# --- identity resolution --------------------------------------------------


def _active_subscription_for_customer(
    db: Session, customer_id: int
) -> Optional[Subscription]:
    return (
        db.query(Subscription)
        .filter(
            Subscription.customer_id == customer_id,
            Subscription.status.in_(ATTRIBUTABLE_STATUSES),
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )


def _prefer_active(db: Session, candidate: Subscription) -> Optional[Subscription]:
    """
    A credential or device points at one subscription, but usage belongs to the
    customer's current one — renewals create a new row while the same laptop
    keeps its MAC.
    """
    if candidate.status in ATTRIBUTABLE_STATUSES:
        return candidate
    return _active_subscription_for_customer(db, candidate.customer_id)


def _by_credential(db: Session, username: str) -> Optional[Subscription]:
    wanted = username.strip().lower()
    if not wanted:
        return None
    credential = (
        db.query(SubscriptionCredential)
        .filter(
            func.lower(SubscriptionCredential.provider_code) == wanted,
        )
        .first()
    )
    if credential is None:
        credential = (
            db.query(SubscriptionCredential)
            .filter(func.lower(SubscriptionCredential.display_code) == wanted)
            .first()
        )
    if credential is None:
        return None
    return (
        db.query(Subscription)
        .filter(Subscription.id == credential.subscription_id)
        .first()
    )


def _by_device_mac(db: Session, mac_normalized: str) -> Optional[Subscription]:
    devices = (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.mac_normalized == mac_normalized)
        .all()
    )
    if not devices:
        return None
    subs = [
        db.query(Subscription).filter(Subscription.id == d.subscription_id).first()
        for d in devices
    ]
    subs = [s for s in subs if s is not None]
    if not subs:
        return None
    live = [s for s in subs if s.status in ATTRIBUTABLE_STATUSES]
    if live:
        return sorted(live, key=lambda s: s.created_at, reverse=True)[0]
    return sorted(subs, key=lambda s: s.created_at, reverse=True)[0]


def _by_provider_resource(db: Session, mac_normalized: str) -> Optional[Subscription]:
    resource = (
        db.query(ProviderResource)
        .filter(
            ProviderResource.resource_kind == "mac",
            ProviderResource.mac_normalized == mac_normalized,
        )
        .first()
    )
    if resource is None:
        return None
    return (
        db.query(Subscription)
        .filter(Subscription.id == resource.subscription_id)
        .first()
    )


def resolve_subscription(
    db: Session, *, mac_normalized: str, username: Optional[str] = None
) -> Resolution:
    """Ruijie MAC / portal identity → the subscription that should be billed."""
    if username:
        candidate = _by_credential(db, username)
        if candidate is not None:
            resolved = _prefer_active(db, candidate)
            if resolved is None:
                return Resolution(None, "credential", "subscription_inactive")
            return Resolution(resolved, "credential")

    for matched_by, lookup in (
        ("device_mac", _by_device_mac),
        ("provider_resource", _by_provider_resource),
    ):
        candidate = lookup(db, mac_normalized)
        if candidate is not None:
            resolved = _prefer_active(db, candidate)
            if resolved is None:
                return Resolution(None, matched_by, "subscription_inactive")
            return Resolution(resolved, matched_by)

    reason = "unknown_identity" if username else "unknown_mac"
    return Resolution(None, "unresolved", reason)


# --- traffic samples ------------------------------------------------------


def traffic_unit_is_verified() -> bool:
    return settings.RUIJIE_TRAFFIC_UNIT in UNIT_TO_MB


def to_mb(value: Optional[float]) -> Optional[Decimal]:
    """Convert a raw counter to MB, or None while the unit is unverified."""
    if value is None:
        return None
    multiplier = UNIT_TO_MB.get(settings.RUIJIE_TRAFFIC_UNIT)
    if multiplier is None:
        return None
    return (Decimal(str(value)) * multiplier).quantize(Decimal("0.001"))


def sample_fingerprint(
    *, source: str, mac_normalized: str, session_key: str, counters: tuple
) -> str:
    """
    Identity of one counter reading. Re-polling an unchanged session produces
    the same fingerprint, so the unique index absorbs the duplicate.
    """
    raw = "|".join(
        [source, mac_normalized, session_key, *(str(c) for c in counters)]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _session_key(row: dict[str, Any]) -> str:
    """
    STA counters are cumulative within a session, so usage aggregates by
    session rather than summing every sample.
    """
    for key in ("onlineTime", "online_time", "sessionId", "activeTime"):
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return "na"


def _counter(row: dict[str, Any], *names: str) -> Optional[float]:
    for name in names:
        if row.get(name) not in (None, ""):
            try:
                return float(row[name])
            except (TypeError, ValueError):
                return None
    return None


# --- the sync pass --------------------------------------------------------


def sync_clients_and_traffic(
    db: Session,
    *,
    group_id: Optional[str] = None,
    batch_id: Optional[str] = None,
) -> SyncStats:
    """
    One synchronization pass over Ruijie's online client list.

    Raises `CapabilityDisabled` when live sync is off and `ProviderError` on
    transport failures — the job wrapper turns those into a recorded run.
    """
    stats = SyncStats()
    gid = group_id or settings.RUIJIE_GROUP_ID
    if not gid:
        raise CapabilityDisabled(
            "ruijie.live_sta_sync", "RUIJIE_GROUP_ID is not configured"
        )

    provider = get_network_provider(db)
    batch = batch_id or f"sta-{_utcnow().strftime('%Y%m%dT%H%M%S')}"
    touched: dict[int, Subscription] = {}

    page_size = max(1, settings.RUIJIE_SYNC_PAGE_SIZE)
    for page_index in range(1, max(1, settings.RUIJIE_SYNC_MAX_PAGES) + 1):
        result = provider.list_online_clients(
            group_id=gid, page_index=page_index, page_size=page_size
        )
        if not result.ok:
            raise ProviderError(
                result.detail or "Provider returned no client data"
            )
        rows = (result.raw or {}).get("clients") or []
        stats.pages_fetched += 1

        for row in rows:
            if not isinstance(row, dict):
                stats.reject("malformed_row")
                continue
            subscription = _ingest_client_row(db, row, stats=stats, batch_id=batch)
            if subscription is not None:
                touched[subscription.id] = subscription

        if len(rows) < page_size:
            break

    for subscription in touched.values():
        if apply_usage(db, subscription):
            stats.subscriptions_updated += 1

    db.flush()
    logger.info("usage_sync.completed batch=%s stats=%s", batch, stats.as_dict())
    return stats


def _ingest_client_row(
    db: Session,
    row: dict[str, Any],
    *,
    stats: SyncStats,
    batch_id: str,
) -> Optional[Subscription]:
    stats.clients_seen += 1

    mac_raw = row.get("mac") or row.get("macAddress")
    mac_n = normalize_mac(mac_raw or "")
    if not mac_n:
        stats.reject("missing_mac")
        return None

    username = row.get("userName") or row.get("username") or None
    ip_address = row.get("userIp") or row.get("ip")
    resolution = resolve_subscription(db, mac_normalized=mac_n, username=username)

    device = None
    subscription = resolution.subscription
    if subscription is not None:
        existed = (
            db.query(SubscriptionDevice)
            .filter(
                SubscriptionDevice.subscription_id == subscription.id,
                SubscriptionDevice.mac_normalized == mac_n,
            )
            .first()
        )
        device = upsert_device(
            db,
            subscription=subscription,
            mac=str(mac_raw),
            ip_address=ip_address,
            mark_online=True,
            enforce_limit=False,  # sync reports reality; enforcement is separate
        )
        device.provider_raw = row
        if existed is None:
            stats.devices_created += 1
        else:
            stats.devices_updated += 1
    else:
        stats.records_unattributed += 1
        stats.note(resolution.reason or "unresolved")

    up = _counter(row, "wifiUp", "flowUp")
    down = _counter(row, "wifiDown", "flowDown")
    total = _counter(row, "wifiUpDown", "flowUpDown")
    if up is None and down is None and total is None:
        stats.reject("missing_counters")
        return subscription

    session_key = _session_key(row)
    fingerprint = sample_fingerprint(
        source=STA_SOURCE,
        mac_normalized=mac_n,
        session_key=session_key,
        counters=(up, down, total),
    )
    if (
        db.query(SubscriptionTrafficRecord)
        .filter(SubscriptionTrafficRecord.sync_fingerprint == fingerprint)
        .first()
    ):
        stats.records_duplicate += 1
        return subscription

    up_mb = to_mb(up) or Decimal("0")
    down_mb = to_mb(down) or Decimal("0")
    total_mb = to_mb(total)
    if total_mb is None:
        total_mb = up_mb + down_mb

    raw = dict(row)
    raw["session_key"] = session_key
    if not traffic_unit_is_verified():
        # Stored, but worth 0 MB: RUIJIE_TRAFFIC_UNIT has not been verified.
        raw["units_unverified"] = True
        raw["counters_raw"] = {"up": up, "down": down, "total": total}
        stats.reject("traffic_unit_unverified")

    record = SubscriptionTrafficRecord(
        subscription_id=subscription.id if subscription else None,
        subscription_device_id=device.id if device else None,
        mac_normalized=mac_n,
        recorded_at=_utcnow(),
        upload_mb=up_mb,
        download_mb=down_mb,
        total_mb=total_mb,
        provider_source=STA_SOURCE,
        provider_ref=session_key,
        sync_fingerprint=fingerprint,
        sync_batch_id=batch_id,
        raw=raw,
        created_at=_utcnow(),
    )
    db.add(record)
    db.flush()
    stats.records_processed += 1
    return subscription


# --- aggregation ----------------------------------------------------------


def device_usage_mb(
    db: Session, subscription_id: int, *, source: str = STA_SOURCE
) -> dict[str, Decimal]:
    """
    Usage per MAC for one subscription.

    Counters are cumulative per session, so each (MAC, session) contributes its
    highest sample — summing every poll would multiply usage by the poll count.
    """
    rows = (
        db.query(
            SubscriptionTrafficRecord.mac_normalized,
            SubscriptionTrafficRecord.provider_ref,
            func.max(SubscriptionTrafficRecord.total_mb),
        )
        .filter(
            SubscriptionTrafficRecord.subscription_id == subscription_id,
            SubscriptionTrafficRecord.provider_source == source,
        )
        .group_by(
            SubscriptionTrafficRecord.mac_normalized,
            SubscriptionTrafficRecord.provider_ref,
        )
        .all()
    )
    totals: dict[str, Decimal] = {}
    for mac, _session, peak in rows:
        totals[mac] = totals.get(mac, Decimal("0")) + Decimal(str(peak or 0))
    return totals


def subscription_usage_mb(
    db: Session, subscription_id: int, *, source: str = STA_SOURCE
) -> Decimal:
    """Every device on the subscription added together (3 GB + 2 GB = 5 GB)."""
    return sum(
        device_usage_mb(db, subscription_id, source=source).values(), Decimal("0")
    )


def apply_usage(
    db: Session, subscription: Subscription, *, source: str = STA_SOURCE
) -> bool:
    """Roll device totals into the subscription. Returns True when it changed."""
    per_device = device_usage_mb(db, subscription.id, source=source)
    total = sum(per_device.values(), Decimal("0"))

    for device in (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.subscription_id == subscription.id)
        .all()
    ):
        device.total_traffic_mb = per_device.get(device.mac_normalized, Decimal("0"))

    if Decimal(str(subscription.used_mb or 0)) == total:
        db.flush()
        return False

    snapshot_source = "sta_counters" if source == STA_SOURCE else "import_mac_sum"
    record_usage_snapshot(
        db,
        subscription=subscription,
        used_mb=total,
        source=snapshot_source,
        raw={"per_device_mb": {mac: float(mb) for mac, mb in per_device.items()}},
    )
    return True


# --- manual import fallback ----------------------------------------------


def recompute_usage_from_import(db: Session, subscription: Subscription) -> Decimal:
    """
    Fallback path: usage from the V1.00 CSV/XLSX import instead of live sync.

    Reuses the V1.00 MAC-sum calculation over `traffic_logs` (unchanged by this
    module) so the two paths cannot drift apart, and records the result as an
    `import_mac_sum` snapshot.
    """
    from app.services.usage_calculation_service import calculate_mac_usage_mb

    devices = (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.subscription_id == subscription.id)
        .all()
    )
    start_date = subscription.starts_at.date() if subscription.starts_at else None

    per_device: dict[str, Decimal] = {}
    for device in devices:
        mb = calculate_mac_usage_mb(
            db,
            device.mac_display or device.mac_normalized,
            start_date=start_date,
        )
        value = Decimal(str(mb)).quantize(Decimal("0.001"))
        per_device[device.mac_normalized] = value
        device.total_traffic_mb = value

    total = sum(per_device.values(), Decimal("0"))
    if Decimal(str(subscription.used_mb or 0)) != total:
        record_usage_snapshot(
            db,
            subscription=subscription,
            used_mb=total,
            source="import_mac_sum",
            raw={"per_device_mb": {mac: float(mb) for mac, mb in per_device.items()}},
        )
    else:
        db.flush()
    return total


def usage_breakdown(db: Session, subscription: Subscription) -> dict[str, Any]:
    """Per-device usage plus the source that produced it, for customer UI."""
    live = device_usage_mb(db, subscription.id, source=STA_SOURCE)
    source = "sta_counters" if live else "import_mac_sum"
    if not live:
        live = device_usage_mb(db, subscription.id, source=IMPORT_SOURCE)

    devices = (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.subscription_id == subscription.id)
        .all()
    )
    return {
        "subscription_id": subscription.id,
        "source": source,
        "total_mb": float(sum(live.values(), Decimal("0"))),
        "devices": [
            {
                "mac_normalized": d.mac_normalized,
                "mac_display": d.mac_display,
                "status": d.status,
                "last_seen_at": d.last_seen_at,
                "used_mb": float(live.get(d.mac_normalized, Decimal("0"))),
            }
            for d in devices
        ],
    }


def unattributed_traffic(
    db: Session, *, limit: int = 100
) -> list[SubscriptionTrafficRecord]:
    """Samples whose MAC resolved to no subscription — admin review queue."""
    return (
        db.query(SubscriptionTrafficRecord)
        .filter(SubscriptionTrafficRecord.subscription_id.is_(None))
        .order_by(SubscriptionTrafficRecord.recorded_at.desc())
        .limit(limit)
        .all()
    )

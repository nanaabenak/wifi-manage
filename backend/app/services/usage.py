"""Usage and traffic-record services (no invented live counters)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models.subscription import Subscription
from app.models.usage import SubscriptionTrafficRecord, UsageSnapshot
from app.services.audit import record_audit
from app.services.subscriptions import mark_quota_exhausted


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def list_snapshots(db: Session, subscription_id: int) -> list[UsageSnapshot]:
    return (
        db.query(UsageSnapshot)
        .filter(UsageSnapshot.subscription_id == subscription_id)
        .order_by(UsageSnapshot.captured_at.desc())
        .all()
    )


def list_traffic(db: Session, subscription_id: int) -> list[SubscriptionTrafficRecord]:
    return (
        db.query(SubscriptionTrafficRecord)
        .filter(SubscriptionTrafficRecord.subscription_id == subscription_id)
        .order_by(SubscriptionTrafficRecord.recorded_at.desc())
        .all()
    )


def record_usage_snapshot(
    db: Session,
    *,
    subscription: Subscription,
    used_mb: Decimal,
    source: str,
    raw: Optional[dict] = None,
) -> UsageSnapshot:
    snap = UsageSnapshot(
        subscription_id=subscription.id,
        captured_at=_utcnow(),
        used_mb=used_mb,
        source=source,
        raw=raw,
    )
    db.add(snap)
    subscription.used_mb = used_mb
    subscription.sync_remaining()
    db.flush()

    if (
        subscription.quota_mb is not None
        and float(subscription.used_mb) >= float(subscription.quota_mb)
        and subscription.status == "active"
    ):
        mark_quota_exhausted(db, subscription)

    record_audit(
        db,
        actor_type="system",
        action="usage.snapshot",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"used_mb": float(used_mb), "source": source},
    )
    return snap


def ingest_traffic_record(
    db: Session,
    *,
    subscription_id: int,
    mac_normalized: str,
    upload_mb: Decimal,
    download_mb: Decimal,
    provider_source: str,
    sync_fingerprint: str,
    provider_ref: Optional[str] = None,
) -> SubscriptionTrafficRecord:
    existing = (
        db.query(SubscriptionTrafficRecord)
        .filter(SubscriptionTrafficRecord.sync_fingerprint == sync_fingerprint)
        .first()
    )
    if existing:
        return existing

    total = upload_mb + download_mb
    rec = SubscriptionTrafficRecord(
        subscription_id=subscription_id,
        mac_normalized=mac_normalized,
        recorded_at=_utcnow(),
        upload_mb=upload_mb,
        download_mb=download_mb,
        total_mb=total,
        provider_source=provider_source,
        provider_ref=provider_ref,
        sync_fingerprint=sync_fingerprint,
        created_at=_utcnow(),
    )
    db.add(rec)
    db.flush()
    return rec


def get_usage_summary(db: Session, subscription: Subscription) -> dict:
    from app.core.config import settings
    from app.services.usage_sync import traffic_unit_is_verified

    latest = (
        db.query(UsageSnapshot)
        .filter(UsageSnapshot.subscription_id == subscription.id)
        .order_by(UsageSnapshot.captured_at.desc())
        .first()
    )
    source = latest.source if latest else "pending"
    live_sync = bool(settings.RUIJIE_ENABLED and settings.RUIJIE_LIVE_STA_SYNC)

    if live_sync and not traffic_unit_is_verified():
        message = (
            "Live sync is recording your sessions. Traffic volume is still "
            "measured from admin imports until counter units are verified."
        )
    elif live_sync:
        message = None
    elif latest:
        message = "Usage is measured from admin traffic imports."
    else:
        message = "Usage updates when network sync is available"

    return {
        "subscription_id": subscription.id,
        "quota_mb": subscription.quota_mb,
        "used_mb": float(subscription.used_mb or 0),
        "remaining_mb": float(subscription.remaining_mb)
        if subscription.remaining_mb is not None
        else None,
        "source": source,
        "live_sync_enabled": live_sync,
        "last_synced_at": latest.captured_at if latest else None,
        "message": message,
    }

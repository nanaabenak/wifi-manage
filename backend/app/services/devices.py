"""Subscription devices and the two-concurrent-device rule."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ServiceError
from app.models.subscription import Subscription
from app.models.subscription_device import SubscriptionDevice
from app.providers.network import (
    CapabilityDisabled,
    ProviderError,
    get_network_provider,
)
from app.services.audit import record_audit
from app.services.notifications import create_notification


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_mac(mac: str) -> str:
    """Same rule as the V1.00 usage calculator: lowercase, separators removed."""
    return "".join(c for c in mac.lower() if c.isalnum())


def list_devices(db: Session, subscription_id: int) -> list[SubscriptionDevice]:
    return (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.subscription_id == subscription_id)
        .order_by(SubscriptionDevice.last_seen_at.desc())
        .all()
    )


def upsert_device(
    db: Session,
    *,
    subscription: Subscription,
    mac: str,
    ip_address: Optional[str] = None,
    device_name: Optional[str] = None,
    mark_online: bool = True,
    enforce_limit: bool = True,
    enforce_status: bool = True,
) -> SubscriptionDevice:
    """
    `enforce_limit=False` / `enforce_status=False` are for synchronization:
    Ruijie reports which devices are actually online, and refusing to record a
    third one — or one on a cut-off subscription — would hide reality rather
    than enforce anything.
    """
    mac_n = normalize_mac(mac)
    if not mac_n:
        raise ServiceError("Invalid MAC", code="invalid_mac")

    if enforce_status and subscription.status in ("quota_exhausted", "expired", "revoked"):
        raise ServiceError(
            "This subscription is no longer active. Renew to connect a device.",
            code="subscription_inactive",
            status_code=409,
            data={"status": subscription.status, "can_renew": True},
        )

    devices = list_devices(db, subscription.id)
    existing = next((d for d in devices if d.mac_normalized == mac_n), None)
    now = _utcnow()
    max_devices = subscription.max_devices or 2

    if mark_online and enforce_limit:
        online = [
            d
            for d in devices
            if d.status in ("online", "disconnect_requested")
            and (existing is None or d.id != existing.id)
        ]
        already_online = existing is not None and existing.status in (
            "online",
            "disconnect_requested",
        )
        if not already_online and len(online) >= max_devices:
            # The customer needs to know which devices hold the slots so they
            # can free one; a bare 409 leaves them stuck.
            raise ServiceError(
                f"Maximum concurrent devices reached ({max_devices}). "
                "Disconnect one of your devices to connect this one.",
                code="device_limit",
                status_code=409,
                data={
                    "max_devices": max_devices,
                    "active_devices": [
                        {
                            "id": d.id,
                            "mac_display": d.mac_display or d.mac_normalized,
                            "device_name": d.device_name,
                            "ip_address": d.ip_address,
                            "status": d.status,
                            "last_seen_at": d.last_seen_at.isoformat()
                            if d.last_seen_at
                            else None,
                        }
                        for d in online
                    ],
                },
            )

    if existing:
        device = existing
        device.mac_display = mac
        if ip_address is not None:
            device.ip_address = ip_address
        if device_name is not None:
            device.device_name = device_name
        device.last_seen_at = now
        if mark_online and device.status != "online":
            device.status = "online"
            device.connected_at = now
            device.disconnected_at = None
    else:
        device = SubscriptionDevice(
            subscription_id=subscription.id,
            mac_normalized=mac_n,
            mac_display=mac,
            ip_address=ip_address,
            device_name=device_name,
            status="online" if mark_online else "offline",
            first_seen_at=now,
            last_seen_at=now,
            connected_at=now if mark_online else None,
        )
        db.add(device)
    db.flush()
    return device


def _owned_device(
    db: Session, subscription: Subscription, device_id: int
) -> SubscriptionDevice:
    device = (
        db.query(SubscriptionDevice)
        .filter(
            SubscriptionDevice.id == device_id,
            SubscriptionDevice.subscription_id == subscription.id,
        )
        .first()
    )
    if not device:
        raise ServiceError("Device not found", code="not_found", status_code=404)
    return device


def release_device(
    db: Session,
    *,
    subscription: Subscription,
    device_id: int,
    actor_type: str,
    actor_id: int,
) -> dict:
    """
    Free one of the concurrent-device slots so a new device can take it.

    This is NetManager bookkeeping. A kick is attempted first when the
    capability is enabled, but Ruijie documents no disconnect endpoint
    (capability matrix blocker 8), so the released device may stay connected
    until it drops on its own — the response says so rather than implying the
    session was killed.
    """
    device = _owned_device(db, subscription, device_id)
    now = _utcnow()

    kicked = False
    detail = (
        "Slot released in NetManager. Ruijie has no disconnect API, so this "
        "device may stay connected until it disconnects on its own."
    )
    if settings.RUIJIE_CLIENT_KICK:
        try:
            result = get_network_provider(db).kick_client(
                mac=device.mac_normalized, subscription_id=subscription.id
            )
            kicked = True
            detail = result.detail or "Disconnect requested from the network"
        except (CapabilityDisabled, ProviderError) as exc:
            detail = f"Slot released; network disconnect unavailable: {exc}"

    device.status = "offline"
    device.disconnected_at = now
    device.last_seen_at = now
    db.flush()

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="device.released",
        entity_type="subscription_device",
        entity_id=device.id,
        data={"kick_attempted": kicked, "detail": detail},
    )
    online = [
        d for d in list_devices(db, subscription.id) if d.status in ("online", "disconnect_requested")
    ]
    return {
        "device": device,
        "slot_released": True,
        "network_disconnected": kicked,
        "slots_in_use": len(online),
        "max_devices": subscription.max_devices or 2,
        "detail": detail,
    }


def request_disconnect(
    db: Session,
    *,
    subscription: Subscription,
    device_id: int,
    actor_type: str,
    actor_id: int,
) -> SubscriptionDevice:
    device = _owned_device(db, subscription, device_id)

    device.status = "disconnect_requested"
    db.flush()

    kick_attempted = False
    kick_detail = "Instant disconnect unavailable until ruijie.client_kick is verified."
    if settings.RUIJIE_CLIENT_KICK:
        try:
            provider = get_network_provider(db)
            result = provider.kick_client(
                mac=device.mac_normalized,
                subscription_id=subscription.id,
            )
            kick_attempted = True
            kick_detail = result.detail or "KICK queued"
        except CapabilityDisabled as exc:
            kick_detail = str(exc)

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="device.disconnect_requested",
        entity_type="subscription_device",
        entity_id=device.id,
        data={"kick_attempted": kick_attempted, "detail": kick_detail},
    )
    create_notification(
        db,
        customer_id=subscription.customer_id,
        title="Disconnect requested",
        body=kick_detail,
        event_type="device_disconnect_requested",
    )
    return device

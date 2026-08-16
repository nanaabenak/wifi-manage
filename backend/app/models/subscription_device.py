"""Subscription devices and append-only session history (2-device concurrent rule)."""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class SubscriptionDevice(Base):
    __tablename__ = "subscription_devices"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mac_normalized: Mapped[str] = mapped_column(String(32), nullable=False)
    mac_display: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    device_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="offline")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    connected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    disconnected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    total_traffic_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    provider_raw: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    sessions: Mapped[list["DeviceSession"]] = relationship(
        "DeviceSession",
        back_populates="device",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('online', 'offline', 'disconnect_requested')",
            name="ck_subscription_devices_status",
        ),
        UniqueConstraint(
            "subscription_id",
            "mac_normalized",
            name="uq_subscription_devices_sub_mac",
        ),
        Index("ix_subscription_devices_mac", "mac_normalized"),
        Index("ix_subscription_devices_sub_status", "subscription_id", "status"),
    )


class DeviceSession(Base):
    __tablename__ = "device_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_device_id: Mapped[int] = mapped_column(
        ForeignKey("subscription_devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    traffic_mb: Mapped[Optional[float]] = mapped_column(Numeric(14, 3), nullable=True)
    end_reason: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="ruijie_sync")

    device: Mapped["SubscriptionDevice"] = relationship(
        "SubscriptionDevice", back_populates="sessions"
    )

    __table_args__ = (
        CheckConstraint(
            "end_reason IS NULL OR end_reason IN ("
            "'idle', 'user_request', 'enforcement', 'unknown', 'provider_kick'"
            ")",
            name="ck_device_sessions_end_reason",
        ),
        CheckConstraint(
            "source IN ('ruijie_sync', 'import', 'manual')",
            name="ck_device_sessions_source",
        ),
        Index("ix_device_sessions_started", "started_at"),
    )


ONLINE_DEVICE_STATUSES = ("online", "disconnect_requested")


def count_online_devices(devices: list[SubscriptionDevice]) -> int:
    return sum(1 for d in devices if d.status in ONLINE_DEVICE_STATUSES)


def can_mark_device_online(
    devices: list[SubscriptionDevice],
    *,
    mac_normalized: str,
    max_devices: int = 2,
) -> bool:
    """Two-concurrent-device rule: allow if already counted or under max slots."""
    for d in devices:
        if d.mac_normalized == mac_normalized and d.status in ONLINE_DEVICE_STATUSES:
            return True
    return count_online_devices(devices) < max_devices

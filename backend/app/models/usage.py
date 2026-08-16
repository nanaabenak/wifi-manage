"""Usage snapshots and immutable raw traffic for V1.5 subscriptions."""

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
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UsageSnapshot(Base):
    __tablename__ = "usage_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    raw: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "source IN ('ruijie_used_quota', 'import_mac_sum', 'sta_counters')",
            name="ck_usage_snapshots_source",
        ),
        CheckConstraint("used_mb >= 0", name="ck_usage_snapshots_used_nonneg"),
        Index("ix_usage_snapshots_sub_captured", "subscription_id", "captured_at"),
    )


class SubscriptionTrafficRecord(Base):
    """
    Raw traffic samples for subscriptions (Ruijie sync / import).
    Never delete after usage aggregation — append-only operational history.
    V1.00 admin imports remain in `traffic_logs`.
    """

    __tablename__ = "subscription_traffic_records"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subscription_device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subscription_devices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    mac_normalized: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    upload_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    download_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    total_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    provider_source: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sync_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    sync_batch_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    raw: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "provider_source IN ('ruijie_sta', 'ruijie_used', 'import', 'manual')",
            name="ck_subscription_traffic_provider_source",
        ),
        CheckConstraint("upload_mb >= 0", name="ck_subscription_traffic_upload_nonneg"),
        CheckConstraint("download_mb >= 0", name="ck_subscription_traffic_download_nonneg"),
        CheckConstraint("total_mb >= 0", name="ck_subscription_traffic_total_nonneg"),
        UniqueConstraint(
            "sync_fingerprint",
            name="uq_subscription_traffic_sync_fingerprint",
        ),
        Index("ix_subscription_traffic_recorded", "recorded_at"),
        Index(
            "ix_subscription_traffic_sub_recorded",
            "subscription_id",
            "recorded_at",
        ),
    )

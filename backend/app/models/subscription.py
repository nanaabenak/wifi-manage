"""Customer subscriptions, credentials, and provider resource inventory."""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


# Canonical provisioning states exposed by the API, mapped onto the older
# provider_status column values. Revoke states have no canonical equivalent.
PROVISIONING_STATE_BY_COLUMN = {
    "unprovisioned": "PENDING",
    "provisioning": "PROVISIONING",
    "active": "ACTIVE",
    "failed": "FAILED",
}


class Subscription(Base, TimestampMixin):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    service_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="draft")
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    quota_mb: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_mb: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    remaining_mb: Mapped[Optional[float]] = mapped_column(Numeric(14, 3), nullable=True)
    max_devices: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    payment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey(
            "payments.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_subscriptions_payment_id",
        ),
        nullable=True,
        index=True,
    )
    renewed_from_subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="none")
    provider_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="unprovisioned"
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    credentials: Mapped[Optional["SubscriptionCredential"]] = relationship(
        "SubscriptionCredential",
        back_populates="subscription",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "service_type IN ('voucher', 'account')",
            name="ck_subscriptions_service_type",
        ),
        CheckConstraint(
            "status IN ("
            "'draft', 'pending_payment', 'pending_provision', 'active', "
            "'quota_exhausted', 'expired', 'revoked'"
            ")",
            name="ck_subscriptions_status",
        ),
        CheckConstraint(
            "provider IN ('ruijie', 'none')",
            name="ck_subscriptions_provider",
        ),
        CheckConstraint(
            "provider_status IN ("
            "'unprovisioned', 'provisioning', 'active', 'revoke_pending', 'revoked', 'failed'"
            ")",
            name="ck_subscriptions_provider_status",
        ),
        CheckConstraint("used_mb >= 0", name="ck_subscriptions_used_nonneg"),
        CheckConstraint("max_devices >= 1", name="ck_subscriptions_max_devices"),
        Index("ix_subscriptions_customer_status", "customer_id", "status"),
        Index("ix_subscriptions_ends_at", "ends_at"),
        Index("ix_subscriptions_provider_status", "provider_status"),
    )

    @property
    def provisioning_state(self) -> str:
        return PROVISIONING_STATE_BY_COLUMN.get(
            self.provider_status, (self.provider_status or "").upper()
        )

    def sync_remaining(self) -> None:
        """Derive remaining_mb from quota and used (unlimited → NULL)."""
        if self.quota_mb is None:
            self.remaining_mb = None
        else:
            self.remaining_mb = float(self.quota_mb) - float(self.used_mb or 0)

    def __repr__(self) -> str:
        return f"<Subscription(id={self.id}, status={self.status!r})>"


class SubscriptionCredential(Base, TimestampMixin):
    __tablename__ = "subscription_credentials"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    auth_kind: Mapped[str] = mapped_column(String(50), nullable=False)
    display_code: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_code: Mapped[str] = mapped_column(String(255), nullable=False)
    secret_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    custom_code_requested: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    custom_code_status: Mapped[str] = mapped_column(String(50), nullable=False, default="n/a")

    subscription: Mapped["Subscription"] = relationship(
        "Subscription", back_populates="credentials"
    )

    __table_args__ = (
        CheckConstraint(
            "auth_kind IN ('voucher', 'account')",
            name="ck_subscription_credentials_auth_kind",
        ),
        CheckConstraint(
            "custom_code_status IN ('accepted', 'rejected', 'generated_fallback', 'n/a')",
            name="ck_subscription_credentials_custom_status",
        ),
    )


class ProviderResource(Base, TimestampMixin):
    """
    Inventory of Ruijie-linked resources for a subscription.
    Complements credentials with sync/provisioning lifecycle for voucher,
    fixed account, client, and MAC bindings.
    """

    __tablename__ = "provider_resources"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resource_kind: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    mac_normalized: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    provision_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="pending"
    )
    sync_status: Mapped[str] = mapped_column(String(50), nullable=False, default="never")
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "resource_kind IN ('voucher', 'account', 'client', 'mac')",
            name="ck_provider_resources_kind",
        ),
        CheckConstraint(
            "provision_status IN ("
            "'pending', 'provisioning', 'active', 'revoked', 'failed'"
            ")",
            name="ck_provider_resources_provision_status",
        ),
        CheckConstraint(
            "sync_status IN ('never', 'ok', 'stale', 'error')",
            name="ck_provider_resources_sync_status",
        ),
        UniqueConstraint(
            "subscription_id",
            "resource_kind",
            "provider_ref",
            name="uq_provider_resources_sub_kind_ref",
        ),
        Index(
            "ix_provider_resources_subscription_kind",
            "subscription_id",
            "resource_kind",
        ),
    )

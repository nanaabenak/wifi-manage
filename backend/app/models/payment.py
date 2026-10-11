"""Payments and webhook event storage (no Paystack network calls here)."""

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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


# Canonical payment lifecycle (channel-agnostic). Channel adapters (Paystack,
# manual review) drive transitions; they must not invent their own statuses.
PAYMENT_STATUSES = (
    "pending",
    "processing",
    "verified",
    "provisioning",
    "completed",
    "rejected",
    "failed",
    "provisioning_failed",
)

# Money has been accepted. Subscription may exist but is not ACTIVE solely for
# that reason — activation requires successful Ruijie provisioning.
MONEY_VERIFIED_STATUSES = (
    "verified",
    "provisioning",
    "completed",
    "provisioning_failed",
)


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey(
            "subscriptions.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_payments_subscription_id",
        ),
        nullable=True,
        index=True,
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="GHS")
    method: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    # Channel-agnostic unique reference. Same value must never create two rows.
    transaction_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    paystack_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    paystack_access_code: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    manual_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    manual_proof_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    manual_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewer_admin_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column("metadata", JSON, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "method IN ('paystack', 'manual')",
            name="ck_payments_method",
        ),
        CheckConstraint(
            "status IN ("
            "'pending', 'processing', 'verified', 'provisioning', 'completed', "
            "'rejected', 'failed', 'provisioning_failed'"
            ")",
            name="ck_payments_status",
        ),
        CheckConstraint("amount >= 0", name="ck_payments_amount_nonneg"),
        UniqueConstraint("idempotency_key", name="uq_payments_idempotency_key"),
        UniqueConstraint(
            "transaction_reference", name="uq_payments_transaction_reference"
        ),
        UniqueConstraint("paystack_reference", name="uq_payments_paystack_reference"),
        Index("ix_payments_status", "status"),
        Index("ix_payments_customer_status", "customer_id", "status"),
        Index("ix_payments_transaction_reference", "transaction_reference"),
    )

    def __repr__(self) -> str:
        return f"<Payment(id={self.id}, status={self.status!r}, method={self.method!r})>"

    @property
    def authorization_url(self) -> Optional[str]:
        meta = self.metadata_json or {}
        url = meta.get("authorization_url")
        return str(url) if url else None


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False, default="paystack")
    event_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    signature_ok: Mapped[bool] = mapped_column(nullable=False, default=False)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_payment_webhook_provider_event"),
        Index("ix_payment_webhook_events_created", "created_at"),
    )

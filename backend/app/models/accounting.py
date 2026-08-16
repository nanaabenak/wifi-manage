"""Owner accounting ledger: obligations, payouts, FIFO allocations."""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.models.base import Base, TimestampMixin


class OwnerObligation(Base, TimestampMixin):
    __tablename__ = "owner_obligations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subscription_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    owner_share_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="open")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'partially_settled', 'settled', 'void')",
            name="ck_owner_obligations_status",
        ),
        CheckConstraint("gross_amount >= 0", name="ck_owner_obligations_gross_nonneg"),
        CheckConstraint(
            "owner_share_amount >= 0",
            name="ck_owner_obligations_share_nonneg",
        ),
        CheckConstraint(
            "allocated_amount >= 0",
            name="ck_owner_obligations_allocated_nonneg",
        ),
        CheckConstraint(
            "allocated_amount <= owner_share_amount",
            name="ck_owner_obligations_allocated_lte_share",
        ),
        Index("ix_owner_obligations_status_opened", "status", "opened_at"),
    )

    @property
    def remaining(self) -> Decimal:
        return Decimal(self.owner_share_amount) - Decimal(self.allocated_amount)


class OwnerPayout(Base, TimestampMixin):
    __tablename__ = "owner_payouts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="GHS")
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method_note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    admin_id: Mapped[int] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_owner_payouts_amount_positive"),
        Index("ix_owner_payouts_paid_at", "paid_at"),
    )


class PayoutAllocation(Base):
    __tablename__ = "payout_allocations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    payout_id: Mapped[int] = mapped_column(
        ForeignKey("owner_payouts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    obligation_id: Mapped[int] = mapped_column(
        ForeignKey("owner_obligations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payout_allocations_amount_positive"),
        UniqueConstraint(
            "payout_id",
            "obligation_id",
            name="uq_payout_allocations_payout_obligation",
        ),
    )


class AccountingError(ValueError):
    """Raised when payout allocation cannot proceed."""


def allocate_payout_fifo(db: Session, payout: OwnerPayout) -> list[PayoutAllocation]:
    """
    Apply payout amount against open obligations in FIFO order (opened_at, id).
    Rejects overpayment (remaining after full settlement of all open obligations).
    """
    remaining = Decimal(payout.amount)
    if remaining <= 0:
        raise AccountingError("Payout amount must be positive")

    obligations = (
        db.query(OwnerObligation)
        .filter(OwnerObligation.status.in_(("open", "partially_settled")))
        .order_by(OwnerObligation.opened_at.asc(), OwnerObligation.id.asc())
        .all()
    )

    allocations: list[PayoutAllocation] = []
    from datetime import timezone

    created = datetime.now(timezone.utc)

    for obl in obligations:
        if remaining <= 0:
            break
        take = min(obl.remaining, remaining)
        if take <= 0:
            continue
        alloc = PayoutAllocation(
            payout_id=payout.id,
            obligation_id=obl.id,
            amount=take,
            created_at=created,
        )
        db.add(alloc)
        allocations.append(alloc)
        obl.allocated_amount = Decimal(obl.allocated_amount) + take
        if obl.remaining == 0:
            obl.status = "settled"
        else:
            obl.status = "partially_settled"
        remaining -= take

    if remaining > 0:
        raise AccountingError(
            f"Payout exceeds open obligations by {remaining}; overpayment rejected"
        )

    db.flush()
    return allocations


def outstanding_owner_balance(db: Session) -> Decimal:
    rows = (
        db.query(OwnerObligation)
        .filter(OwnerObligation.status.in_(("open", "partially_settled")))
        .all()
    )
    return sum((r.remaining for r in rows), Decimal("0.00"))

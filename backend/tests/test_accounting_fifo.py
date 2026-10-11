"""Owner accounting FIFO allocation tests (no boolean paid flag)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.models import (
    AccountingError,
    OwnerObligation,
    OwnerPayout,
    Payment,
    PayoutAllocation,
    allocate_payout_fifo,
    outstanding_owner_balance,
)
from tests.conftest import utcnow


def _confirmed_payment(db, customer, plan, *, amount: str, key: str) -> Payment:
    p = Payment(
        customer_id=customer.id,
        plan_id=plan.id,
        amount=Decimal(amount),
        method="manual",
        status="verified",
        transaction_reference=f"ref-{key}",
        idempotency_key=key,
        confirmed_at=utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _obligation(db, payment, customer, *, share: str, opened_offset_seconds: int) -> OwnerObligation:
    obl = OwnerObligation(
        payment_id=payment.id,
        customer_id=customer.id,
        gross_amount=payment.amount,
        owner_share_amount=Decimal(share),
        allocated_amount=Decimal("0.00"),
        status="open",
        opened_at=utcnow() + timedelta(seconds=opened_offset_seconds),
    )
    db.add(obl)
    db.flush()
    return obl


def test_fifo_allocation_worked_example(db, customer, voucher_plan, admin):
    """A20,B20,C20 + payout 40 → A,B settled; C remaining 20."""
    pays = []
    for i, label in enumerate(("A", "B", "C")):
        pay = _confirmed_payment(db, customer, voucher_plan, amount="20.00", key=f"pay-{label}")
        pays.append(pay)
        _obligation(db, pay, customer, share="20.00", opened_offset_seconds=i)

    payout = OwnerPayout(
        amount=Decimal("40.00"),
        currency="GHS",
        paid_at=utcnow(),
        admin_id=admin.id,
        method_note="bank",
    )
    db.add(payout)
    db.flush()

    allocs = allocate_payout_fifo(db, payout)
    db.flush()
    assert len(allocs) == 2
    assert sum((a.amount for a in allocs), Decimal("0")) == Decimal("40.00")

    obls = (
        db.query(OwnerObligation)
        .order_by(OwnerObligation.opened_at.asc(), OwnerObligation.id.asc())
        .all()
    )
    assert obls[0].status == "settled" and obls[0].remaining == 0
    assert obls[1].status == "settled" and obls[1].remaining == 0
    assert obls[2].status == "open" and obls[2].remaining == Decimal("20.00")
    assert outstanding_owner_balance(db) == Decimal("20.00")


def test_partial_settlement(db, customer, voucher_plan, admin):
    pay = _confirmed_payment(db, customer, voucher_plan, amount="50.00", key="pay-partial")
    obl = _obligation(db, pay, customer, share="50.00", opened_offset_seconds=0)
    payout = OwnerPayout(
        amount=Decimal("20.00"),
        currency="GHS",
        paid_at=utcnow(),
        admin_id=admin.id,
    )
    db.add(payout)
    db.flush()
    allocate_payout_fifo(db, payout)
    db.refresh(obl)
    assert obl.status == "partially_settled"
    assert obl.remaining == Decimal("30.00")
    assert db.query(PayoutAllocation).count() == 1


def test_overpayment_rejected(db, customer, voucher_plan, admin):
    pay = _confirmed_payment(db, customer, voucher_plan, amount="10.00", key="pay-over")
    _obligation(db, pay, customer, share="10.00", opened_offset_seconds=0)
    payout = OwnerPayout(
        amount=Decimal("15.00"),
        currency="GHS",
        paid_at=utcnow(),
        admin_id=admin.id,
    )
    db.add(payout)
    db.flush()
    with pytest.raises(AccountingError, match="exceeds"):
        allocate_payout_fifo(db, payout)


def test_allocation_unique_per_payout_obligation(db, customer, voucher_plan, admin):
    pay = _confirmed_payment(db, customer, voucher_plan, amount="20.00", key="pay-uniq")
    obl = _obligation(db, pay, customer, share="20.00", opened_offset_seconds=0)
    payout = OwnerPayout(
        amount=Decimal("10.00"),
        currency="GHS",
        paid_at=utcnow(),
        admin_id=admin.id,
    )
    db.add(payout)
    db.flush()
    allocate_payout_fifo(db, payout)
    db.flush()
    # Second line against same pair should violate unique constraint
    from sqlalchemy.exc import IntegrityError

    dup = PayoutAllocation(
        payout_id=payout.id,
        obligation_id=obl.id,
        amount=Decimal("1.00"),
        created_at=utcnow(),
    )
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.flush()

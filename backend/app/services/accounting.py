"""Owner accounting service wrapping FIFO allocation."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models.accounting import (
    AccountingError,
    OwnerObligation,
    OwnerPayout,
    PayoutAllocation,
    allocate_payout_fifo,
    outstanding_owner_balance,
)
from app.services.audit import record_audit


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def dashboard(db: Session) -> dict:
    open_obls = (
        db.query(OwnerObligation)
        .filter(OwnerObligation.status.in_(("open", "partially_settled")))
        .order_by(OwnerObligation.opened_at.asc(), OwnerObligation.id.asc())
        .all()
    )
    return {
        "outstanding_payable": float(outstanding_owner_balance(db)),
        "open_obligation_count": len(open_obls),
        "next_obligation_id": open_obls[0].id if open_obls else None,
    }


def list_obligations(
    db: Session, *, status: Optional[str] = None
) -> list[OwnerObligation]:
    q = db.query(OwnerObligation)
    if status:
        q = q.filter(OwnerObligation.status == status)
    return q.order_by(OwnerObligation.opened_at.asc(), OwnerObligation.id.asc()).all()


def list_payouts(db: Session) -> list[OwnerPayout]:
    return db.query(OwnerPayout).order_by(OwnerPayout.paid_at.desc()).all()


def record_payout(
    db: Session,
    *,
    amount: Decimal,
    admin_id: int,
    method_note: Optional[str] = None,
    note: Optional[str] = None,
    currency: str = "GHS",
    paid_at: Optional[datetime] = None,
) -> tuple[OwnerPayout, list[PayoutAllocation]]:
    payout = OwnerPayout(
        amount=amount,
        currency=currency,
        paid_at=paid_at or _utcnow(),
        method_note=method_note,
        admin_id=admin_id,
        note=note,
    )
    db.add(payout)
    db.flush()
    try:
        allocs = allocate_payout_fifo(db, payout)
    except AccountingError as exc:
        raise ServiceError(str(exc), code="overpayment", status_code=400) from exc

    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="accounting.payout",
        entity_type="owner_payout",
        entity_id=payout.id,
        data={
            "amount": float(amount),
            "allocations": len(allocs),
        },
    )
    return payout, allocs


def payout_detail(db: Session, payout_id: int) -> dict:
    payout = db.query(OwnerPayout).filter(OwnerPayout.id == payout_id).first()
    if not payout:
        raise ServiceError("Payout not found", code="not_found", status_code=404)
    allocs = (
        db.query(PayoutAllocation)
        .filter(PayoutAllocation.payout_id == payout_id)
        .all()
    )
    return {"payout": payout, "allocations": allocs}

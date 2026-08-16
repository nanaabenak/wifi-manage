"""Owner accounting admin API."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.schemas.v15 import (
    AccountingDashboardOut,
    ObligationOut,
    PayoutCreate,
    PayoutOut,
)
from app.services import accounting as accounting_service

router = APIRouter(prefix="/admin/accounting", tags=["Accounting"])


@router.get("/dashboard", response_model=AccountingDashboardOut)
def dashboard(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return accounting_service.dashboard(db)


@router.get("/obligations", response_model=list[ObligationOut])
def obligations(
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return accounting_service.list_obligations(db, status=status)


@router.get("/payouts", response_model=list[PayoutOut])
def payouts(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return accounting_service.list_payouts(db)


@router.post("/payouts", response_model=PayoutOut)
def create_payout(
    body: PayoutCreate,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        payout, _allocs = accounting_service.record_payout(
            db,
            amount=body.amount,
            admin_id=admin.id,
            method_note=body.method_note,
            note=body.note,
            currency=body.currency,
        )
        db.commit()
        db.refresh(payout)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payout


@router.get("/payouts/{payout_id}")
def payout_detail(
    payout_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    try:
        detail = accounting_service.payout_detail(db, payout_id)
    except ServiceError as err:
        raise_http(err)
    return {
        "payout": PayoutOut.model_validate(detail["payout"]),
        "allocations": [
            {
                "id": a.id,
                "payout_id": a.payout_id,
                "obligation_id": a.obligation_id,
                "amount": a.amount,
                "created_at": a.created_at,
            }
            for a in detail["allocations"]
        ],
    }

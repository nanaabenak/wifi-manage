"""Payments — manual review + Paystack initialize/verify + admin controls."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_current_customer, get_db
from app.core.errors import ServiceError, forbidden, raise_http
from app.models.admin import AdminUser
from app.models.customer import Customer
from app.schemas.v15 import (
    AdminPaymentOut,
    ManualPaymentCreate,
    ManualPaymentInstructionsOut,
    PaymentOut,
    PaymentReject,
    PaymentReview,
    PaystackPaymentCreate,
    SubscriptionOut,
)
from app.services import payment_state
from app.services import payments as payment_service

router = APIRouter(tags=["Payments"])


class PaystackVerifyIn(BaseModel):
    """Client may pass the reference after redirect; server still verifies with Paystack."""

    reference: str


def _admin_payment_out(db: Session, payment) -> AdminPaymentOut:
    base = PaymentOut.model_validate(payment)
    extra = payment_service.enrich_payment_for_admin(db, payment)
    return AdminPaymentOut(**base.model_dump(), **extra)


@router.get("/payments/manual/instructions", response_model=ManualPaymentInstructionsOut)
def manual_instructions():
    """Public destination details for bank / MoMo transfers outside Paystack."""
    return payment_service.get_manual_payment_instructions()


@router.post("/payments/manual", response_model=PaymentOut)
def create_manual(
    body: ManualPaymentCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        payment = payment_service.create_manual_payment(
            db,
            customer=customer,
            plan_id=body.plan_id,
            manual_reference=body.manual_reference,
            manual_note=body.manual_note,
            idempotency_key=body.idempotency_key,
            custom_code_requested=body.custom_code_requested,
        )
        db.commit()
        db.refresh(payment)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payment


@router.post("/payments/paystack/initialize", response_model=PaymentOut)
def init_paystack(
    body: PaystackPaymentCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        payment = payment_service.initiate_paystack_payment(
            db,
            customer=customer,
            plan_id=body.plan_id,
            idempotency_key=body.idempotency_key,
            callback_url=body.callback_url,
        )
        db.commit()
        db.refresh(payment)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payment


@router.post("/payments/paystack/verify", response_model=SubscriptionOut)
def verify_paystack(
    body: PaystackVerifyIn,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """
    Backup path after browser return. Still verifies with Paystack — never
    trusts a frontend success flag alone.
    """
    try:
        payment = payment_state.get_by_transaction_reference(db, body.reference)
        if payment is None:
            raise ServiceError("Payment not found", code="not_found", status_code=404)
        if payment.customer_id != customer.id:
            raise forbidden("Not your payment")
        sub = payment_service.fulfill_paystack_reference(
            db,
            reference=body.reference,
            actor_type="customer",
            actor_id=customer.id,
        )
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub


@router.get("/payments/me", response_model=list[PaymentOut])
def my_payments(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return payment_service.list_customer_payments(db, customer.id)


@router.get("/admin/payments", response_model=list[AdminPaymentOut])
def admin_list(
    status: Optional[str] = Query(None),
    method: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    payments = payment_service.list_payments(db, status=status, method=method)
    return [_admin_payment_out(db, p) for p in payments]


@router.get("/admin/payments/{payment_id}", response_model=AdminPaymentOut)
def admin_detail(
    payment_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    try:
        payment = payment_service.get_payment(db, payment_id)
    except ServiceError as err:
        raise_http(err)
    return _admin_payment_out(db, payment)


@router.post("/admin/payments/{payment_id}/approve", response_model=SubscriptionOut)
def approve(
    payment_id: int,
    body: PaymentReview,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        payment = payment_service.get_payment(db, payment_id)
        sub = payment_service.confirm_payment(
            db,
            payment,
            actor_type="admin",
            actor_id=admin.id,
            review_note=body.review_note,
        )
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub


@router.post("/admin/payments/{payment_id}/reject", response_model=PaymentOut)
def reject(
    payment_id: int,
    body: PaymentReject,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        payment = payment_service.get_payment(db, payment_id)
        payment = payment_service.reject_payment(
            db, payment, admin_id=admin.id, review_note=body.review_note
        )
        db.commit()
        db.refresh(payment)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payment


@router.post(
    "/admin/payments/{payment_id}/retry-provision",
    response_model=SubscriptionOut,
)
def retry_provision(
    payment_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Retry Ruijie provisioning after VERIFIED / PROVISIONING_FAILED."""
    try:
        payment = payment_service.get_payment(db, payment_id)
        sub = payment_service.retry_provisioning(
            db, payment, actor_type="admin", actor_id=admin.id
        )
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub

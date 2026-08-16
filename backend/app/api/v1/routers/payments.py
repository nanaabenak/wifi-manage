"""Payments — customer manual/paystack stub + admin review."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_current_customer, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.models.customer import Customer
from app.schemas.v15 import (
    ManualPaymentCreate,
    PaymentOut,
    PaymentReview,
    PaystackPaymentCreate,
    SubscriptionOut,
)
from app.services import payments as payment_service

router = APIRouter(tags=["Payments"])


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
        )
        db.commit()
        db.refresh(payment)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payment


@router.get("/payments/me", response_model=list[PaymentOut])
def my_payments(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return payment_service.list_customer_payments(db, customer.id)


@router.get("/admin/payments", response_model=list[PaymentOut])
def admin_list(
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return payment_service.list_payments(db, status=status)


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
    body: PaymentReview,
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

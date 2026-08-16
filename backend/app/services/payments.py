"""Payment workflows — manual confirm pipeline; Paystack stubbed."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ServiceError
from app.models.accounting import OwnerObligation
from app.models.customer import Customer
from app.models.payment import Payment
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.providers.payments import get_payment_provider
from app.services.audit import record_audit
from app.services.notifications import create_notification
from app.services.plans import get_plan
from app.services.provisioning import ensure_placeholder_credentials, provision_subscription


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _owner_share(gross: Decimal) -> Decimal:
    pct = Decimal(str(settings.OWNER_SHARE_PERCENT))
    return (gross * pct / Decimal("100")).quantize(Decimal("0.01"))


def create_manual_payment(
    db: Session,
    *,
    customer: Customer,
    plan_id: int,
    manual_reference: str,
    manual_note: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    custom_code_requested: Optional[str] = None,
) -> Payment:
    plan = get_plan(db, plan_id)
    if not plan.is_published or not plan.is_active:
        raise ServiceError("Plan is not available", code="plan_unavailable", status_code=400)

    key = idempotency_key or f"manual:{customer.id}:{plan_id}:{uuid4().hex}"
    existing = db.query(Payment).filter(Payment.idempotency_key == key).first()
    if existing:
        return existing

    payment = Payment(
        customer_id=customer.id,
        plan_id=plan.id,
        amount=plan.price_amount,
        currency=plan.currency,
        method="manual",
        status="pending_review",
        manual_reference=manual_reference.strip(),
        manual_note=manual_note,
        idempotency_key=key,
        metadata_json={"custom_code_requested": custom_code_requested} if custom_code_requested else None,
    )
    db.add(payment)
    db.flush()
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="payment.manual_submit",
        entity_type="payment",
        entity_id=payment.id,
    )
    create_notification(
        db,
        customer_id=customer.id,
        title="Payment submitted for review",
        body="An admin will verify your payment. Access is granted after approval.",
        event_type="payment_pending_review",
    )
    return payment


def initiate_paystack_payment(
    db: Session,
    *,
    customer: Customer,
    plan_id: int,
    idempotency_key: Optional[str] = None,
) -> Payment:
    """Creates initiated payment then delegates to payment provider (stub when disabled)."""
    plan = get_plan(db, plan_id)
    if not plan.is_published or not plan.is_active:
        raise ServiceError("Plan is not available", code="plan_unavailable", status_code=400)

    key = idempotency_key or f"paystack:{customer.id}:{plan_id}:{uuid4().hex}"
    existing = db.query(Payment).filter(Payment.idempotency_key == key).first()
    if existing:
        return existing

    reference = f"NM-{secrets.token_hex(8)}"
    payment = Payment(
        customer_id=customer.id,
        plan_id=plan.id,
        amount=plan.price_amount,
        currency=plan.currency,
        method="paystack",
        status="initiated",
        paystack_reference=reference,
        idempotency_key=key,
    )
    db.add(payment)
    db.flush()

    provider = get_payment_provider()
    # Raises ServiceError when disabled / not implemented
    init = provider.initialize(
        amount=float(payment.amount),
        email=customer.email,
        reference=reference,
        currency=payment.currency,
    )
    payment.paystack_access_code = init.access_code
    db.flush()
    return payment


def confirm_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str,
    actor_id: str | int,
    review_note: Optional[str] = None,
) -> Subscription:
    """
    Idempotent confirm → subscription + obligation + provision outbox.
    """
    if payment.status == "confirmed" and payment.subscription_id:
        sub = db.query(Subscription).filter(Subscription.id == payment.subscription_id).first()
        if sub:
            return sub

    if payment.status not in ("pending_review", "initiated", "confirmed"):
        raise ServiceError(
            f"Cannot confirm payment in status {payment.status}",
            code="invalid_state",
            status_code=409,
        )

    if payment.status != "confirmed":
        payment.status = "confirmed"
        payment.confirmed_at = _utcnow()
        if review_note is not None:
            payment.review_note = review_note
        if actor_type == "admin":
            payment.reviewer_admin_id = int(actor_id)
            payment.reviewed_at = _utcnow()

    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first()
    if not plan:
        raise ServiceError("Plan missing", code="plan_missing", status_code=500)

    custom = None
    if payment.metadata_json:
        custom = payment.metadata_json.get("custom_code_requested")

    # A customer who was cut off is renewing; the new subscription has to pass
    # the restoration gate before it counts as access.
    previous = (
        db.query(Subscription)
        .filter(
            Subscription.customer_id == payment.customer_id,
            Subscription.status.in_(("quota_exhausted", "expired", "revoked")),
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )

    sub = Subscription(
        customer_id=payment.customer_id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status="pending_provision",
        quota_mb=plan.quota_mb,
        used_mb=Decimal("0"),
        max_devices=plan.max_devices,
        payment_id=payment.id,
        renewed_from_subscription_id=previous.id if previous else None,
        provider="none",
        provider_status="unprovisioned",
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()

    payment.subscription_id = sub.id
    ensure_placeholder_credentials(db, sub, custom_code_requested=custom)

    share = _owner_share(Decimal(str(payment.amount)))
    existing_obl = (
        db.query(OwnerObligation).filter(OwnerObligation.payment_id == payment.id).first()
    )
    if not existing_obl:
        db.add(
            OwnerObligation(
                payment_id=payment.id,
                customer_id=payment.customer_id,
                subscription_id=sub.id,
                gross_amount=Decimal(str(payment.amount)),
                owner_share_amount=share,
                allocated_amount=Decimal("0.00"),
                status="open",
                opened_at=_utcnow(),
            )
        )

    # Provisioning may fail; the payment stays confirmed either way and the
    # subscription only becomes active once the provider confirms.
    provision_subscription(
        db,
        sub,
        actor_type=actor_type,
        actor_id=int(actor_id) if actor_type == "admin" else None,
    )

    if previous is not None:
        # Restoration verifies the credential with the provider before the
        # renewal counts as access.
        from app.services.enforcement import restore_access

        restore_access(
            db,
            sub,
            actor_type=actor_type,
            actor_id=int(actor_id) if actor_type == "admin" else None,
        )

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="payment.confirmed",
        entity_type="payment",
        entity_id=payment.id,
        data={"subscription_id": sub.id},
    )
    create_notification(
        db,
        customer_id=payment.customer_id,
        title="Payment confirmed",
        body=(
            "Your payment was confirmed and your access is ready."
            if sub.status == "active"
            else "Your payment was confirmed. Network access setup is in progress."
        ),
        event_type="payment_confirmed",
    )
    db.flush()
    return sub


def reject_payment(
    db: Session,
    payment: Payment,
    *,
    admin_id: int,
    review_note: Optional[str] = None,
) -> Payment:
    if payment.status not in ("pending_review", "initiated"):
        raise ServiceError(
            f"Cannot reject payment in status {payment.status}",
            code="invalid_state",
            status_code=409,
        )
    payment.status = "rejected"
    payment.reviewer_admin_id = admin_id
    payment.reviewed_at = _utcnow()
    payment.review_note = review_note
    db.flush()
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="payment.rejected",
        entity_type="payment",
        entity_id=payment.id,
    )
    create_notification(
        db,
        customer_id=payment.customer_id,
        title="Payment rejected",
        body=review_note or "Your payment was rejected. Contact support if needed.",
        event_type="payment_rejected",
    )
    return payment


def list_customer_payments(db: Session, customer_id: int) -> list[Payment]:
    return (
        db.query(Payment)
        .filter(Payment.customer_id == customer_id)
        .order_by(Payment.created_at.desc())
        .all()
    )


def list_payments(
    db: Session, *, status: Optional[str] = None
) -> list[Payment]:
    q = db.query(Payment)
    if status:
        q = q.filter(Payment.status == status)
    return q.order_by(Payment.created_at.desc()).all()


def get_payment(db: Session, payment_id: int) -> Payment:
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise ServiceError("Payment not found", code="not_found", status_code=404)
    return payment

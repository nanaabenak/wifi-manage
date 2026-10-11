"""Payment workflows — thin channel adapters over the payment state machine.

Paystack initialize and manual-review specifics stay here. Lifecycle rules live
in ``app.services.payment_state`` so other agents call one clean surface.
"""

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
from app.models.payment import Payment, PaymentWebhookEvent
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.providers.payments import get_payment_provider
from app.services import payment_state
from app.services.audit import record_audit
from app.services.notifications import create_notification
from app.services.payment_state import PaymentStatus
from app.services.plans import get_plan
from app.services.provisioning import (
    ProvisioningState,
    ensure_placeholder_credentials,
    provision_subscription,
    provisioning_state,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _owner_share(gross: Decimal) -> Decimal:
    pct = Decimal(str(settings.OWNER_SHARE_PERCENT))
    return (gross * pct / Decimal("100")).quantize(Decimal("0.01"))


def get_manual_payment_instructions() -> dict:
    """Account / MoMo destination details from env — safe for customers to see."""
    number = (
        (settings.MANUAL_PAYMENT_NUMBER or "").strip()
        or (settings.MANUAL_PAYMENT_MOMO_NUMBER or "").strip()
        or (settings.MANUAL_PAYMENT_ACCOUNT_NUMBER or "").strip()
    )
    provider = (
        (settings.MANUAL_PAYMENT_PROVIDER or "").strip()
        or (settings.MANUAL_PAYMENT_MOMO_NAME or "").strip()
        or None
    )
    return {
        "title": settings.MANUAL_PAYMENT_TITLE,
        "payment_number": number or None,
        "payment_provider": provider,
        "account_name": settings.MANUAL_PAYMENT_ACCOUNT_NAME or None,
        "account_number": settings.MANUAL_PAYMENT_ACCOUNT_NUMBER or None,
        "bank_name": settings.MANUAL_PAYMENT_BANK_NAME or None,
        "momo_number": settings.MANUAL_PAYMENT_MOMO_NUMBER or number or None,
        "momo_name": settings.MANUAL_PAYMENT_MOMO_NAME or provider,
        "instructions": settings.MANUAL_PAYMENT_INSTRUCTIONS,
        "delivery_sla_hours": 24,
    }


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
    """
    Customer submits proof of an off-platform transfer.

    Always ends in PENDING. Access is not granted until an admin approves.
    """
    plan = get_plan(db, plan_id)
    if not plan.is_published or not plan.is_active:
        raise ServiceError("Plan is not available", code="plan_unavailable", status_code=400)

    reference = (manual_reference or "").strip()
    if not reference:
        raise ServiceError(
            "Payment reference is required",
            code="missing_reference",
            status_code=400,
        )

    key = idempotency_key or f"manual:{customer.id}:{plan_id}:{uuid4().hex}"
    metadata = {"custom_code_requested": custom_code_requested} if custom_code_requested else None
    if manual_note:
        metadata = {**(metadata or {}), "manual_note": manual_note}

    payment = payment_state.create_payment(
        db,
        customer_id=customer.id,
        plan_id=plan.id,
        amount=plan.price_amount,
        currency=plan.currency,
        method="manual",
        transaction_reference=reference,
        idempotency_key=key,
        actor_type="customer",
        actor_id=customer.id,
        metadata=metadata,
        manual_reference=reference,
    )
    if manual_note and payment.manual_note != manual_note:
        payment.manual_note = manual_note
        db.flush()

    # Never provision from this path. New submissions stay PENDING; an
    # idempotent replay may return an already-reviewed row unchanged.
    if payment.status == PaymentStatus.PENDING.value:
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
    callback_url: Optional[str] = None,
) -> Payment:
    """Create PENDING→PROCESSING payment and initialize a Paystack charge."""
    plan = get_plan(db, plan_id)
    if not plan.is_published or not plan.is_active:
        raise ServiceError("Plan is not available", code="plan_unavailable", status_code=400)

    key = idempotency_key or f"paystack:{customer.id}:{plan_id}:{uuid4().hex}"
    existing = payment_state.get_by_idempotency_key(db, key)
    if existing is not None:
        return existing

    reference = f"NM-{secrets.token_hex(8)}"
    payment = payment_state.create_payment(
        db,
        customer_id=customer.id,
        plan_id=plan.id,
        amount=plan.price_amount,
        currency=plan.currency,
        method="paystack",
        transaction_reference=reference,
        idempotency_key=key,
        actor_type="customer",
        actor_id=customer.id,
        paystack_reference=reference,
        metadata={
            "plan_id": plan.id,
            "plan_code": plan.code,
            "expected_amount": str(plan.price_amount),
            "expected_currency": plan.currency,
        },
    )

    if payment.status == PaymentStatus.PENDING.value:
        payment_state.mark_processing(
            db, payment, actor_type="customer", actor_id=customer.id
        )

    meta = payment.metadata_json or {}
    if meta.get("authorization_url") and payment.paystack_access_code:
        return payment

    provider = get_payment_provider()
    init_kwargs = {
        "amount": float(payment.amount),
        "email": customer.email,
        "reference": payment.transaction_reference,
        "currency": payment.currency,
    }
    from app.providers.payments.paystack import PaystackProvider

    if isinstance(provider, PaystackProvider):
        init = provider.initialize(
            **init_kwargs,
            callback_url=callback_url or _default_callback_url(),
            metadata={
                "payment_id": payment.id,
                "customer_id": customer.id,
                "plan_id": plan.id,
            },
        )
    else:
        init = provider.initialize(**init_kwargs)

    payment.paystack_access_code = init.access_code
    payment.metadata_json = {
        **(payment.metadata_json or {}),
        "authorization_url": init.authorization_url,
        "access_code": init.access_code,
    }
    db.flush()
    return payment


def _default_callback_url() -> Optional[str]:
    base = (settings.PUBLIC_API_BASE_URL or "").rstrip("/")
    if not base:
        return None
    return f"{base}/c/payments/return"


def confirm_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str,
    actor_id: str | int,
    review_note: Optional[str] = None,
) -> Subscription:
    """
    Verify money → draft subscription → provision → complete or mark
    provisioning_failed.

    Idempotent: a COMPLETED payment returns its subscription unchanged.
    """
    if payment.status == PaymentStatus.COMPLETED.value and payment.subscription_id:
        sub = db.query(Subscription).filter(Subscription.id == payment.subscription_id).first()
        if sub:
            return sub

    if payment.status in (
        PaymentStatus.REJECTED.value,
        PaymentStatus.FAILED.value,
    ):
        raise ServiceError(
            f"Cannot confirm payment in status {payment.status}",
            code="invalid_state",
            status_code=409,
        )

    # PENDING / PROCESSING → VERIFIED. Already-verified paths continue.
    if payment.status in (
        PaymentStatus.PENDING.value,
        PaymentStatus.PROCESSING.value,
    ):
        payment_state.verify_payment(
            db,
            payment,
            actor_type=actor_type,
            actor_id=actor_id,
            note=review_note,
        )
        if actor_type == "admin":
            payment.reviewer_admin_id = int(actor_id)
            payment.reviewed_at = _utcnow()
            db.flush()
    elif payment.status == PaymentStatus.PROVISIONING_FAILED.value:
        pass  # retry provisioning below
    elif payment.status not in (
        PaymentStatus.VERIFIED.value,
        PaymentStatus.PROVISIONING.value,
        PaymentStatus.COMPLETED.value,
    ):
        raise ServiceError(
            f"Cannot confirm payment in status {payment.status}",
            code="invalid_state",
            status_code=409,
        )

    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first()
    if not plan:
        raise ServiceError("Plan missing", code="plan_missing", status_code=500)

    custom = None
    if payment.metadata_json:
        custom = payment.metadata_json.get("custom_code_requested")

    previous = (
        db.query(Subscription)
        .filter(
            Subscription.customer_id == payment.customer_id,
            Subscription.status.in_(("quota_exhausted", "expired", "revoked")),
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )

    sub = payment_state.ensure_subscription_draft(
        db, payment, actor_type=actor_type, actor_id=actor_id
    )
    if previous is not None and sub.renewed_from_subscription_id is None:
        sub.renewed_from_subscription_id = previous.id
        db.flush()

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

    if payment.status in (
        PaymentStatus.VERIFIED.value,
        PaymentStatus.PROVISIONING_FAILED.value,
    ):
        payment_state.start_provisioning(
            db, payment, actor_type=actor_type, actor_id=actor_id
        )

    provision_subscription(
        db,
        sub,
        actor_type=actor_type,
        actor_id=int(actor_id) if actor_type == "admin" else None,
    )

    if previous is not None:
        from app.services.enforcement import restore_access

        restore_access(
            db,
            sub,
            actor_type=actor_type,
            actor_id=int(actor_id) if actor_type == "admin" else None,
        )

    if provisioning_state(sub) == ProvisioningState.ACTIVE.value:
        if payment.status == PaymentStatus.PROVISIONING.value:
            payment_state.complete_payment(
                db, payment, actor_type=actor_type, actor_id=actor_id
            )
    else:
        if payment.status == PaymentStatus.PROVISIONING.value:
            payment_state.fail_provisioning(
                db,
                payment,
                actor_type=actor_type,
                actor_id=actor_id,
                note=sub.last_error,
            )

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="payment.confirmed",
        entity_type="payment",
        entity_id=payment.id,
        data={"subscription_id": sub.id, "payment_status": payment.status},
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


def fulfill_paystack_reference(
    db: Session,
    *,
    reference: str,
    actor_type: str = "webhook",
    actor_id: Optional[str | int] = None,
    webhook_event_id: Optional[str] = None,
) -> Subscription:
    """
    Server-side verify against Paystack, then run the state machine through
    provisioning. Never trusts client claims about success.
    """
    payment = payment_state.get_by_transaction_reference(db, reference)
    if payment is None:
        payment = (
            db.query(Payment).filter(Payment.paystack_reference == reference).first()
        )
    if payment is None:
        raise ServiceError(
            f"No payment for reference {reference}",
            code="payment_not_found",
            status_code=404,
        )

    if payment.status == PaymentStatus.COMPLETED.value and payment.subscription_id:
        sub = (
            db.query(Subscription)
            .filter(Subscription.id == payment.subscription_id)
            .first()
        )
        if sub:
            return sub

    if payment.method != "paystack":
        raise ServiceError(
            "Payment is not a Paystack charge",
            code="wrong_method",
            status_code=409,
        )

    from app.providers.payments.paystack import PaystackProvider, amount_to_subunits

    provider = get_payment_provider()
    if not isinstance(provider, PaystackProvider):
        raise ServiceError(
            "Paystack provider is not available",
            code="paystack_disabled",
            status_code=503,
        )

    verification = provider.verify_transaction(reference=payment.transaction_reference)

    if not verification.ok:
        if payment.status in (
            PaymentStatus.PENDING.value,
            PaymentStatus.PROCESSING.value,
        ):
            payment_state.fail_payment(
                db,
                payment,
                actor_type=actor_type,
                actor_id=actor_id,
                note=f"Paystack status={verification.status}",
            )
        raise ServiceError(
            f"Paystack reports status {verification.status!r}, not success",
            code="paystack_not_successful",
            status_code=409,
        )

    expected_subunits = amount_to_subunits(payment.amount, payment.currency)
    if verification.amount_subunits != expected_subunits:
        if payment.status in (
            PaymentStatus.PENDING.value,
            PaymentStatus.PROCESSING.value,
        ):
            payment_state.fail_payment(
                db,
                payment,
                actor_type=actor_type,
                actor_id=actor_id,
                note=(
                    f"amount mismatch: paystack={verification.amount_subunits} "
                    f"expected={expected_subunits}"
                ),
            )
        record_audit(
            db,
            actor_type=actor_type,
            actor_id=actor_id,
            action="paystack.amount_mismatch",
            entity_type="payment",
            entity_id=payment.id,
            data={
                "paystack_amount": verification.amount_subunits,
                "expected_amount": expected_subunits,
                "reference": reference,
                "webhook_event_id": webhook_event_id,
            },
        )
        raise ServiceError(
            "Paid amount does not match the selected plan",
            code="amount_mismatch",
            status_code=409,
        )

    if verification.currency.upper() != (payment.currency or "").upper():
        if payment.status in (
            PaymentStatus.PENDING.value,
            PaymentStatus.PROCESSING.value,
        ):
            payment_state.fail_payment(
                db,
                payment,
                actor_type=actor_type,
                actor_id=actor_id,
                note=(
                    f"currency mismatch: paystack={verification.currency} "
                    f"expected={payment.currency}"
                ),
            )
        raise ServiceError(
            "Paid currency does not match the selected plan",
            code="currency_mismatch",
            status_code=409,
        )

    if verification.reference != payment.transaction_reference:
        raise ServiceError(
            "Paystack reference does not match stored payment",
            code="reference_mismatch",
            status_code=409,
        )

    payment.metadata_json = {
        **(payment.metadata_json or {}),
        "paystack_verify": {
            "status": verification.status,
            "amount": verification.amount_subunits,
            "currency": verification.currency,
            "paid_at": verification.paid_at,
            "gateway_response": verification.gateway_response,
            "webhook_event_id": webhook_event_id,
        },
    }
    db.flush()

    return confirm_payment(
        db,
        payment,
        actor_type=actor_type,
        actor_id=actor_id or "paystack",
        review_note="Verified with Paystack transaction/verify",
    )


def handle_paystack_webhook(
    db: Session,
    *,
    body: bytes,
    signature: str,
) -> dict:
    """
    Verify signature → persist event → on charge.success, verify with Paystack
    API and fulfill. Duplicate deliveries are no-ops.
    """
    import json

    from app.providers.payments.paystack import PaystackProvider

    if not settings.PAYSTACK_ENABLED:
        raise ServiceError(
            "Paystack webhooks disabled",
            code="paystack_disabled",
            status_code=503,
        )

    provider = get_payment_provider()
    if not isinstance(provider, PaystackProvider):
        raise ServiceError(
            "Paystack provider is not available",
            code="paystack_disabled",
            status_code=503,
        )

    signature_ok = provider.verify_webhook_signature(
        body=body, signature=signature or ""
    )
    if not signature_ok:
        event = PaymentWebhookEvent(
            provider="paystack",
            event_id=None,
            reference=None,
            signature_ok=False,
            payload={"raw_length": len(body)},
            processed_at=None,
            created_at=_utcnow(),
        )
        db.add(event)
        record_audit(
            db,
            actor_type="webhook",
            action="paystack.signature_rejected",
            entity_type="payment_webhook_event",
            data={"raw_length": len(body)},
        )
        db.flush()
        raise ServiceError(
            "Invalid Paystack webhook signature",
            code="invalid_signature",
            status_code=401,
        )

    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError(
            "Webhook body is not valid JSON",
            code="invalid_payload",
            status_code=400,
        ) from exc

    event_name = str(payload.get("event") or "")
    data = payload.get("data") or {}
    reference = data.get("reference")
    charge_id = data.get("id")
    event_id = f"{event_name}:{charge_id}" if charge_id is not None else None

    existing = None
    if event_id:
        existing = (
            db.query(PaymentWebhookEvent)
            .filter(
                PaymentWebhookEvent.provider == "paystack",
                PaymentWebhookEvent.event_id == event_id,
            )
            .first()
        )
    if existing and existing.processed_at is not None:
        return {
            "ok": True,
            "duplicate": True,
            "event_id": event_id,
            "payment_id": None,
            "subscription_id": None,
            "status": "already_processed",
        }

    row = existing or PaymentWebhookEvent(
        provider="paystack",
        event_id=event_id,
        reference=str(reference) if reference else None,
        signature_ok=True,
        payload=payload,
        processed_at=None,
        created_at=_utcnow(),
    )
    if existing is None:
        db.add(row)
        db.flush()

    if event_name != "charge.success":
        row.processed_at = _utcnow()
        db.flush()
        return {
            "ok": True,
            "ignored": True,
            "event": event_name,
            "event_id": event_id,
        }

    if not reference:
        raise ServiceError(
            "charge.success webhook missing reference",
            code="missing_reference",
            status_code=400,
        )

    sub = fulfill_paystack_reference(
        db,
        reference=str(reference),
        actor_type="webhook",
        actor_id="paystack",
        webhook_event_id=event_id,
    )
    row.processed_at = _utcnow()
    row.reference = str(reference)
    db.flush()

    payment = (
        payment_state.get_payment(db, sub.payment_id) if sub.payment_id else None
    )
    return {
        "ok": True,
        "duplicate": False,
        "event_id": event_id,
        "payment_id": payment.id if payment else None,
        "subscription_id": sub.id,
        "payment_status": payment.status if payment else None,
        "subscription_status": sub.status,
    }


def retry_provisioning(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "admin",
    actor_id: Optional[str | int] = None,
) -> Subscription:
    """Re-run provisioning for VERIFIED or PROVISIONING_FAILED payments."""
    if payment.status not in (
        PaymentStatus.VERIFIED.value,
        PaymentStatus.PROVISIONING_FAILED.value,
    ):
        raise ServiceError(
            f"Cannot retry provisioning from status {payment.status}",
            code="invalid_state",
            status_code=409,
        )
    return confirm_payment(
        db,
        payment,
        actor_type=actor_type,
        actor_id=actor_id or "system",
        review_note="Provisioning retry",
    )


def reject_payment(
    db: Session,
    payment: Payment,
    *,
    admin_id: int,
    review_note: str,
) -> Payment:
    reason = (review_note or "").strip()
    if not reason:
        raise ServiceError(
            "Rejection reason is required",
            code="missing_review_note",
            status_code=400,
        )

    payment_state.reject_payment(
        db,
        payment,
        actor_type="admin",
        actor_id=admin_id,
        note=reason,
    )
    payment.reviewer_admin_id = admin_id
    payment.reviewed_at = _utcnow()
    payment.review_note = reason
    db.flush()
    create_notification(
        db,
        customer_id=payment.customer_id,
        title="Payment rejected",
        body=reason,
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
    db: Session,
    *,
    status: Optional[str] = None,
    method: Optional[str] = None,
) -> list[Payment]:
    q = db.query(Payment)
    if status:
        q = q.filter(Payment.status == status)
    if method:
        q = q.filter(Payment.method == method)
    return q.order_by(Payment.created_at.desc()).all()


def get_payment(db: Session, payment_id: int) -> Payment:
    return payment_state.get_payment(db, payment_id)


def enrich_payment_for_admin(db: Session, payment: Payment) -> dict:
    """Attach customer/plan labels for admin list and detail views."""
    customer = db.query(Customer).filter(Customer.id == payment.customer_id).first()
    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first()
    return {
        "customer_email": customer.email if customer else None,
        "customer_name": customer.full_name if customer else None,
        "plan_code": plan.code if plan else None,
        "plan_name": plan.name if plan else None,
    }

"""Payment lifecycle state machine (channel-agnostic).

States:

    PENDING → PROCESSING → VERIFIED → PROVISIONING → COMPLETED

Failure terminals:

    REJECTED | FAILED | PROVISIONING_FAILED

Hard rules enforced here:

* Payment status and subscription status are independent. Reaching VERIFIED
  never sets a subscription to ACTIVE — that only happens after successful
  Ruijie provisioning (owned by the provisioning service).
* Every payment has a unique ``transaction_reference``. Creating again with the
  same reference (or the same idempotency key) returns the existing row.
* Every transition is written to ``audit_events`` with from/to status, timestamp,
  and actor when known.

Channel-specific flows (Paystack initialize, manual review UI) live outside this
module and call into these transitions. Do not put gateway or admin-form logic
here.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models.payment import MONEY_VERIFIED_STATUSES, Payment
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.services.audit import record_audit


class PaymentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    VERIFIED = "verified"
    PROVISIONING = "provisioning"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"
    PROVISIONING_FAILED = "provisioning_failed"


# Valid directed edges. Anything else is rejected as an invalid transition.
ALLOWED_TRANSITIONS: dict[PaymentStatus, frozenset[PaymentStatus]] = {
    PaymentStatus.PENDING: frozenset(
        {
            PaymentStatus.PROCESSING,
            PaymentStatus.VERIFIED,  # e.g. instant admin confirmation
            PaymentStatus.REJECTED,
            PaymentStatus.FAILED,
        }
    ),
    PaymentStatus.PROCESSING: frozenset(
        {
            PaymentStatus.VERIFIED,
            PaymentStatus.REJECTED,
            PaymentStatus.FAILED,
        }
    ),
    PaymentStatus.VERIFIED: frozenset(
        {
            PaymentStatus.PROVISIONING,
        }
    ),
    PaymentStatus.PROVISIONING: frozenset(
        {
            PaymentStatus.COMPLETED,
            PaymentStatus.PROVISIONING_FAILED,
        }
    ),
    PaymentStatus.PROVISIONING_FAILED: frozenset(
        {
            PaymentStatus.PROVISIONING,  # retry
        }
    ),
    PaymentStatus.COMPLETED: frozenset(),
    PaymentStatus.REJECTED: frozenset(),
    PaymentStatus.FAILED: frozenset(),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_status(value: str | PaymentStatus) -> PaymentStatus:
    try:
        return value if isinstance(value, PaymentStatus) else PaymentStatus(value)
    except ValueError as exc:
        raise ServiceError(
            f"Unknown payment status {value!r}",
            code="invalid_payment_status",
            status_code=400,
        ) from exc


def money_is_verified(payment: Payment) -> bool:
    """True when the payment has cleared financially (independent of access)."""
    return payment.status in MONEY_VERIFIED_STATUSES


# --- reads ----------------------------------------------------------------


def get_payment(db: Session, payment_id: int) -> Payment:
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise ServiceError("Payment not found", code="not_found", status_code=404)
    return payment


def get_by_transaction_reference(db: Session, reference: str) -> Optional[Payment]:
    return (
        db.query(Payment)
        .filter(Payment.transaction_reference == reference.strip())
        .first()
    )


def get_by_idempotency_key(db: Session, key: str) -> Optional[Payment]:
    return db.query(Payment).filter(Payment.idempotency_key == key).first()


# --- create (idempotent) --------------------------------------------------


def create_payment(
    db: Session,
    *,
    customer_id: int,
    plan_id: int,
    amount: Decimal | float | str,
    currency: str,
    method: str,
    transaction_reference: str,
    idempotency_key: str,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    metadata: Optional[dict[str, Any]] = None,
    manual_reference: Optional[str] = None,
    paystack_reference: Optional[str] = None,
) -> Payment:
    """
    Create a payment in PENDING, or return the existing one for the same
    ``transaction_reference`` / ``idempotency_key``.
    """
    reference = (transaction_reference or "").strip()
    if not reference:
        raise ServiceError(
            "transaction_reference is required",
            code="missing_reference",
            status_code=400,
        )
    if not idempotency_key:
        raise ServiceError(
            "idempotency_key is required",
            code="missing_idempotency_key",
            status_code=400,
        )

    existing = get_by_transaction_reference(db, reference)
    if existing is not None:
        return existing
    existing = get_by_idempotency_key(db, idempotency_key)
    if existing is not None:
        return existing

    plan = db.query(Plan).filter(Plan.id == plan_id).first()
    if plan is None:
        raise ServiceError("Plan not found", code="not_found", status_code=404)

    now = _utcnow()
    payment = Payment(
        customer_id=customer_id,
        plan_id=plan_id,
        amount=Decimal(str(amount)),
        currency=currency,
        method=method,
        status=PaymentStatus.PENDING.value,
        transaction_reference=reference,
        idempotency_key=idempotency_key,
        metadata_json=metadata,
        manual_reference=manual_reference,
        paystack_reference=paystack_reference,
        status_changed_at=now,
    )
    db.add(payment)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        raced = get_by_transaction_reference(db, reference) or get_by_idempotency_key(
            db, idempotency_key
        )
        if raced is not None:
            return raced
        raise ServiceError(
            "Payment create conflict",
            code="idempotency_conflict",
            status_code=409,
        ) from None

    _audit_transition(
        db,
        payment,
        from_status=None,
        to_status=PaymentStatus.PENDING,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return payment


# --- transitions ----------------------------------------------------------


def transition(
    db: Session,
    payment: Payment,
    to: PaymentStatus | str,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    note: Optional[str] = None,
    data: Optional[dict[str, Any]] = None,
) -> Payment:
    """Apply one legal status change and record the audit event."""
    target = _as_status(to)
    current = _as_status(payment.status)

    if current is target:
        return payment

    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ServiceError(
            f"Cannot transition payment from {current.value} to {target.value}",
            code="invalid_state",
            status_code=409,
            data={"from": current.value, "to": target.value},
        )

    previous = current.value
    now = _utcnow()
    payment.status = target.value
    payment.status_changed_at = now

    if target is PaymentStatus.VERIFIED and payment.confirmed_at is None:
        payment.confirmed_at = now
    if note is not None:
        payment.review_note = note

    db.flush()
    _audit_transition(
        db,
        payment,
        from_status=previous,
        to_status=target,
        actor_type=actor_type,
        actor_id=actor_id,
        note=note,
        data=data,
    )
    return payment


def mark_processing(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
) -> Payment:
    return transition(
        db, payment, PaymentStatus.PROCESSING, actor_type=actor_type, actor_id=actor_id
    )


def verify_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    note: Optional[str] = None,
) -> Payment:
    """
    Mark money as accepted.

    Does **not** activate any subscription. Callers that need a subscription
    row should use ``ensure_subscription_draft`` afterwards.
    """
    return transition(
        db,
        payment,
        PaymentStatus.VERIFIED,
        actor_type=actor_type,
        actor_id=actor_id,
        note=note,
    )


def start_provisioning(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
) -> Payment:
    """Enter PROVISIONING from VERIFIED or retry from PROVISIONING_FAILED."""
    return transition(
        db,
        payment,
        PaymentStatus.PROVISIONING,
        actor_type=actor_type,
        actor_id=actor_id,
    )


def complete_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
) -> Payment:
    """Mark the payment lifecycle complete after provisioning succeeded."""
    return transition(
        db, payment, PaymentStatus.COMPLETED, actor_type=actor_type, actor_id=actor_id
    )


def reject_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "admin",
    actor_id: Optional[str | int] = None,
    note: Optional[str] = None,
) -> Payment:
    return transition(
        db,
        payment,
        PaymentStatus.REJECTED,
        actor_type=actor_type,
        actor_id=actor_id,
        note=note,
    )


def fail_payment(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    note: Optional[str] = None,
) -> Payment:
    return transition(
        db,
        payment,
        PaymentStatus.FAILED,
        actor_type=actor_type,
        actor_id=actor_id,
        note=note,
    )


def fail_provisioning(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
    note: Optional[str] = None,
) -> Payment:
    """Money stays verified; access was not granted."""
    return transition(
        db,
        payment,
        PaymentStatus.PROVISIONING_FAILED,
        actor_type=actor_type,
        actor_id=actor_id,
        note=note,
    )


# --- subscription link (status stays independent) -------------------------


def ensure_subscription_draft(
    db: Session,
    payment: Payment,
    *,
    actor_type: str = "system",
    actor_id: Optional[str | int] = None,
) -> Subscription:
    """
    Attach a ``pending_provision`` subscription to a money-verified payment.

    The subscription is deliberately **not** ACTIVE. Activation belongs to the
    provisioning service after Ruijie confirms.
    """
    if not money_is_verified(payment):
        raise ServiceError(
            "Cannot create a subscription before the payment is verified",
            code="not_verified",
            status_code=409,
        )

    if payment.subscription_id:
        sub = (
            db.query(Subscription)
            .filter(Subscription.id == payment.subscription_id)
            .first()
        )
        if sub is not None:
            return sub

    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first()
    if plan is None:
        raise ServiceError("Plan missing", code="plan_missing", status_code=500)

    sub = Subscription(
        customer_id=payment.customer_id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status="pending_provision",
        quota_mb=plan.quota_mb,
        used_mb=Decimal("0"),
        max_devices=plan.max_devices,
        payment_id=payment.id,
        provider="none",
        provider_status="unprovisioned",
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    payment.subscription_id = sub.id
    db.flush()

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="payment.subscription_drafted",
        entity_type="payment",
        entity_id=payment.id,
        data={
            "subscription_id": sub.id,
            "subscription_status": sub.status,
            "payment_status": payment.status,
        },
    )
    return sub


def list_transitions(db: Session, payment_id: int) -> list:
    """Audit events that constitute this payment's state trail."""
    from app.models.audit import AuditEvent

    return (
        db.query(AuditEvent)
        .filter(
            AuditEvent.entity_type == "payment",
            AuditEvent.entity_id == str(payment_id),
            AuditEvent.action.in_(
                ("payment.created", "payment.transition", "payment.subscription_drafted")
            ),
        )
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .all()
    )


def _audit_transition(
    db: Session,
    payment: Payment,
    *,
    from_status: Optional[str],
    to_status: PaymentStatus,
    actor_type: str,
    actor_id: Optional[str | int],
    note: Optional[str] = None,
    data: Optional[dict[str, Any]] = None,
) -> None:
    action = "payment.created" if from_status is None else "payment.transition"
    payload: dict[str, Any] = {
        "from_status": from_status,
        "to_status": to_status.value,
        "transaction_reference": payment.transaction_reference,
        "status_changed_at": (payment.status_changed_at or _utcnow()).isoformat(),
    }
    if note is not None:
        payload["note"] = note
    if data:
        payload.update(data)
    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        entity_type="payment",
        entity_id=payment.id,
        data=payload,
    )

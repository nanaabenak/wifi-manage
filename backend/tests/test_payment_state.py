"""Payment state machine tests.

Covers valid/invalid transitions, idempotency on transaction_reference,
payment↔subscription separation (VERIFIED ≠ ACTIVE), and the audit trail.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.errors import ServiceError
from app.models.audit import AuditEvent
from app.models.payment import Payment
from app.models.subscription import Subscription
from app.services import payment_state
from app.services.payment_state import PaymentStatus


def _create(db, customer, plan, *, reference="TX-001", key="idemp-001", **kwargs):
    return payment_state.create_payment(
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
        **kwargs,
    )


def _transitions(db, payment_id: int) -> list[AuditEvent]:
    return payment_state.list_transitions(db, payment_id)


# --- valid happy path -----------------------------------------------------


def test_happy_path_states_do_not_activate_subscription(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan)
    assert payment.status == PaymentStatus.PENDING.value
    assert payment.subscription_id is None

    payment_state.mark_processing(db, payment, actor_type="system")
    assert payment.status == PaymentStatus.PROCESSING.value

    payment_state.verify_payment(db, payment, actor_type="admin", actor_id=1)
    assert payment.status == PaymentStatus.VERIFIED.value
    assert payment.confirmed_at is not None
    assert payment.subscription_id is None  # money ≠ access

    sub = payment_state.ensure_subscription_draft(db, payment, actor_type="admin", actor_id=1)
    assert sub.status == "pending_provision"
    assert sub.status != "active"
    assert payment.subscription_id == sub.id

    payment_state.start_provisioning(db, payment, actor_type="system")
    assert payment.status == PaymentStatus.PROVISIONING.value
    # Still not ACTIVE — provisioning service owns that flip.
    db.refresh(sub)
    assert sub.status == "pending_provision"

    payment_state.complete_payment(db, payment, actor_type="system")
    assert payment.status == PaymentStatus.COMPLETED.value
    db.refresh(sub)
    assert sub.status == "pending_provision"  # payment COMPLETED ≠ sub ACTIVE


def test_verified_without_subscription_is_legal(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan)
    payment_state.verify_payment(db, payment, actor_type="admin", actor_id=9)
    assert payment.status == PaymentStatus.VERIFIED.value
    assert db.query(Subscription).count() == 0


# --- invalid transitions --------------------------------------------------


@pytest.mark.parametrize(
    "start,attempt",
    [
        (PaymentStatus.PENDING, PaymentStatus.PROVISIONING),
        (PaymentStatus.PENDING, PaymentStatus.COMPLETED),
        (PaymentStatus.PROCESSING, PaymentStatus.PROVISIONING),
        (PaymentStatus.VERIFIED, PaymentStatus.COMPLETED),
        (PaymentStatus.VERIFIED, PaymentStatus.REJECTED),
        (PaymentStatus.COMPLETED, PaymentStatus.PENDING),
        (PaymentStatus.REJECTED, PaymentStatus.VERIFIED),
        (PaymentStatus.FAILED, PaymentStatus.PROCESSING),
    ],
)
def test_invalid_transitions_are_rejected(db, customer, voucher_plan, start, attempt):
    payment = _create(
        db, customer, voucher_plan, reference=f"TX-{start.value}-{attempt.value}", key=f"k-{start}-{attempt}"
    )
    # Drive to `start` along a legal path where needed.
    if start is PaymentStatus.PROCESSING:
        payment_state.mark_processing(db, payment)
    elif start is PaymentStatus.VERIFIED:
        payment_state.verify_payment(db, payment)
    elif start is PaymentStatus.COMPLETED:
        payment_state.verify_payment(db, payment)
        payment_state.start_provisioning(db, payment)
        payment_state.complete_payment(db, payment)
    elif start is PaymentStatus.REJECTED:
        payment_state.reject_payment(db, payment, actor_id=1)
    elif start is PaymentStatus.FAILED:
        payment_state.fail_payment(db, payment)

    with pytest.raises(ServiceError) as exc:
        payment_state.transition(db, payment, attempt)
    assert exc.value.code == "invalid_state"
    assert payment.status == start.value


def test_noop_same_status_is_allowed(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan)
    again = payment_state.transition(db, payment, PaymentStatus.PENDING)
    assert again.status == PaymentStatus.PENDING.value
    # Only the create audit, no duplicate transition.
    actions = [e.action for e in _transitions(db, payment.id)]
    assert actions == ["payment.created"]


# --- failure terminals ----------------------------------------------------


def test_reject_from_pending(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-REJ", key="rej")
    payment_state.reject_payment(db, payment, actor_type="admin", actor_id=2, note="bad proof")
    assert payment.status == PaymentStatus.REJECTED.value
    assert payment.review_note == "bad proof"


def test_fail_from_processing(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-FAIL", key="fail")
    payment_state.mark_processing(db, payment)
    payment_state.fail_payment(db, payment, note="gateway timeout")
    assert payment.status == PaymentStatus.FAILED.value


def test_provisioning_failed_then_retry(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-PF", key="pf")
    payment_state.verify_payment(db, payment)
    payment_state.start_provisioning(db, payment)
    payment_state.fail_provisioning(db, payment, note="ruijie down")
    assert payment.status == PaymentStatus.PROVISIONING_FAILED.value

    payment_state.start_provisioning(db, payment)  # retry
    payment_state.complete_payment(db, payment)
    assert payment.status == PaymentStatus.COMPLETED.value


def test_cannot_draft_subscription_before_verified(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-EARLY", key="early")
    with pytest.raises(ServiceError) as exc:
        payment_state.ensure_subscription_draft(db, payment)
    assert exc.value.code == "not_verified"


# --- idempotency ----------------------------------------------------------


def test_same_transaction_reference_returns_existing(db, customer, voucher_plan):
    first = _create(db, customer, voucher_plan, reference="TX-SAME", key="a")
    second = _create(db, customer, voucher_plan, reference="TX-SAME", key="b")
    assert first.id == second.id
    assert db.query(Payment).count() == 1


def test_same_idempotency_key_returns_existing(db, customer, voucher_plan):
    first = _create(db, customer, voucher_plan, reference="TX-A", key="same-key")
    second = _create(db, customer, voucher_plan, reference="TX-B", key="same-key")
    assert first.id == second.id
    assert first.transaction_reference == "TX-A"


def test_blank_transaction_reference_rejected(db, customer, voucher_plan):
    with pytest.raises(ServiceError) as exc:
        _create(db, customer, voucher_plan, reference="  ", key="blank")
    assert exc.value.code == "missing_reference"


# --- payment / subscription relationship ----------------------------------


def test_draft_subscription_is_idempotent(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-SUB", key="sub")
    payment_state.verify_payment(db, payment)
    first = payment_state.ensure_subscription_draft(db, payment)
    second = payment_state.ensure_subscription_draft(db, payment)
    assert first.id == second.id
    assert db.query(Subscription).count() == 1


def test_money_verified_helper(db, customer, voucher_plan):
    payment = _create(db, customer, voucher_plan, reference="TX-MV", key="mv")
    assert payment_state.money_is_verified(payment) is False
    payment_state.verify_payment(db, payment)
    assert payment_state.money_is_verified(payment) is True
    payment_state.start_provisioning(db, payment)
    payment_state.fail_provisioning(db, payment)
    assert payment_state.money_is_verified(payment) is True  # money still good


# --- audit trail ----------------------------------------------------------


def test_every_transition_is_audited_with_actor_and_timestamp(
    db, customer, voucher_plan
):
    payment = _create(db, customer, voucher_plan, reference="TX-AUD", key="aud")
    payment_state.mark_processing(db, payment, actor_type="system")
    payment_state.verify_payment(db, payment, actor_type="admin", actor_id=42, note="ok")
    payment_state.start_provisioning(db, payment, actor_type="system")
    payment_state.complete_payment(db, payment, actor_type="system")

    events = _transitions(db, payment.id)
    assert [e.action for e in events] == [
        "payment.created",
        "payment.transition",
        "payment.transition",
        "payment.transition",
        "payment.transition",
    ]

    created = events[0]
    assert created.data["from_status"] is None
    assert created.data["to_status"] == "pending"
    assert created.data["transaction_reference"] == "TX-AUD"
    assert created.data["status_changed_at"]
    assert created.actor_type == "customer"
    assert created.actor_id == str(customer.id)
    assert created.created_at is not None

    verified = events[2]
    assert verified.data["from_status"] == "processing"
    assert verified.data["to_status"] == "verified"
    assert verified.actor_type == "admin"
    assert verified.actor_id == "42"
    assert verified.data["note"] == "ok"

    trail = [(e.data["from_status"], e.data["to_status"]) for e in events]
    assert trail == [
        (None, "pending"),
        ("pending", "processing"),
        ("processing", "verified"),
        ("verified", "provisioning"),
        ("provisioning", "completed"),
    ]

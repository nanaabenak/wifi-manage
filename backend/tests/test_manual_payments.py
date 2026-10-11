"""Manual (off-Paystack) payment review flow."""

from __future__ import annotations

from cryptography.fernet import Fernet
import pytest

from app.core import crypto
from app.core.config import settings
from app.core.errors import ServiceError
from app.models.plan import PlanRuijieBinding
from app.models.subscription import Subscription
from app.providers.network.base import NetworkAccessProvider, ProviderResult
from app.services import payments as payment_service
from app.services.payment_state import PaymentStatus
from app.services.provisioning import ProvisioningState


class FakeNetwork(NetworkAccessProvider):
    def __init__(self):
        self.voucher_calls = 0

    def health(self) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_voucher(self, **kwargs) -> ProviderResult:
        self.voucher_calls += 1
        return ProviderResult(
            ok=True, code="manu-al01", provider_ref="v-manual", detail="created"
        )

    def create_fixed_account(self, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True, code="user1", provider_ref="a-1")

    def delete_fixed_account(self, *, account_id, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def kick_client(self, *, mac, group_id=None, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def list_online_clients(self, *, group_id, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True, raw={"clients": []})


@pytest.fixture()
def ruijie_ready(monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", True)
    monkeypatch.setattr(settings, "RUIJIE_ALLOW_MUTATIONS", True)
    monkeypatch.setattr(settings, "CREDENTIALS_FERNET_KEY", Fernet.generate_key().decode())
    crypto._cipher_for.cache_clear()
    yield
    crypto._cipher_for.cache_clear()


@pytest.fixture()
def network(monkeypatch):
    provider = FakeNetwork()
    monkeypatch.setattr(
        "app.services.provisioning.get_network_provider",
        lambda _db: provider,
    )
    return provider


def _bind_plan(db, plan):
    if plan.ruijie_binding:
        return
    db.add(
        PlanRuijieBinding(
            plan_id=plan.id,
            ruijie_group_id="1789",
            ruijie_user_group_id="3862",
            ruijie_profile_id="666934",
        )
    )
    db.flush()
    db.refresh(plan)


def test_manual_instructions_come_from_config(monkeypatch):
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_NUMBER", "0244123456")
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_PROVIDER", "MTN Mobile Money")
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_MOMO_NUMBER", "")
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_MOMO_NAME", "")
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_ACCOUNT_NUMBER", "")
    info = payment_service.get_manual_payment_instructions()
    assert info["payment_number"] == "0244123456"
    assert info["payment_provider"] == "MTN Mobile Money"
    assert info["momo_number"] == "0244123456"
    assert info["delivery_sla_hours"] == 24
    assert "admin" in info["instructions"].lower() or "Access" in info["instructions"]


def test_submit_stays_pending_without_access(db, customer, voucher_plan):
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="MOMO-ABC-1",
        manual_note="sent via MTN",
        idempotency_key="manual-pending-1",
    )
    assert payment.status == PaymentStatus.PENDING.value
    assert payment.method == "manual"
    assert payment.manual_reference == "MOMO-ABC-1"
    assert db.query(Subscription).count() == 0


def test_approve_triggers_provisioning_to_active(
    db, customer, voucher_plan, admin, ruijie_ready, network
):
    _bind_plan(db, voucher_plan)
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-OK-1",
        idempotency_key="manual-approve-1",
    )

    sub = payment_service.confirm_payment(
        db,
        payment,
        actor_type="admin",
        actor_id=admin.id,
        review_note="bank slip matches",
    )

    db.refresh(payment)
    assert payment.status == PaymentStatus.COMPLETED.value
    assert payment.reviewer_admin_id == admin.id
    assert payment.reviewed_at is not None
    assert payment.review_note == "bank slip matches"
    assert sub.status == "active"
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    assert network.voucher_calls == 1
    assert db.query(Subscription).count() == 1


def test_reject_records_admin_reason_and_skips_provisioning(
    db, customer, voucher_plan, admin, network
):
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-BAD-1",
        idempotency_key="manual-reject-1",
    )

    payment = payment_service.reject_payment(
        db,
        payment,
        admin_id=admin.id,
        review_note="reference not found in statement",
    )

    assert payment.status == PaymentStatus.REJECTED.value
    assert payment.reviewer_admin_id == admin.id
    assert payment.reviewed_at is not None
    assert payment.review_note == "reference not found in statement"
    assert db.query(Subscription).count() == 0
    assert network.voucher_calls == 0


def test_reject_without_reason_fails(db, customer, voucher_plan, admin):
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-NORSN",
        idempotency_key="manual-reject-empty",
    )
    with pytest.raises(ServiceError) as exc:
        payment_service.reject_payment(db, payment, admin_id=admin.id, review_note="  ")
    assert exc.value.code == "missing_review_note"
    db.refresh(payment)
    assert payment.status == PaymentStatus.PENDING.value


def test_double_approve_does_not_duplicate_subscription(
    db, customer, voucher_plan, admin, ruijie_ready, network
):
    _bind_plan(db, voucher_plan)
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-DUP-1",
        idempotency_key="manual-dup-1",
    )

    first = payment_service.confirm_payment(
        db, payment, actor_type="admin", actor_id=admin.id, review_note="ok"
    )
    second = payment_service.confirm_payment(
        db, payment, actor_type="admin", actor_id=admin.id, review_note="ok again"
    )

    assert first.id == second.id
    assert db.query(Subscription).count() == 1
    assert network.voucher_calls == 1

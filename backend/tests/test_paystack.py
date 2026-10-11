"""Paystack integration tests — mocked HTTP, real state machine + webhook path."""

from __future__ import annotations

import hashlib
import hmac
import json
from decimal import Decimal
import httpx
import pytest
from cryptography.fernet import Fernet

from app.core import crypto
from app.core.config import settings
from app.core.errors import ServiceError
from app.models.payment import PaymentWebhookEvent
from app.models.plan import PlanRuijieBinding
from app.models.subscription import Subscription
from app.providers.network import ProviderError
from app.providers.network.base import NetworkAccessProvider, ProviderResult
from app.providers.payments.paystack import (
    PaystackProvider,
    amount_to_subunits,
)
from app.services import payment_state
from app.services import payments as payment_service
from app.services.payment_state import PaymentStatus
from app.services.provisioning import ProvisioningState


SECRET = "sk_test_unit_secret_key_for_hmac"


def _sign(body: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha512).hexdigest()


def _charge_payload(
    *,
    reference: str,
    amount_subunits: int,
    currency: str = "GHS",
    charge_id: int = 9001,
    status: str = "success",
) -> dict:
    return {
        "event": "charge.success",
        "data": {
            "id": charge_id,
            "reference": reference,
            "amount": amount_subunits,
            "currency": currency,
            "status": status,
            "paid_at": "2026-08-20T12:00:00.000Z",
            "gateway_response": "Successful",
        },
    }


def _verify_body(
    *,
    reference: str,
    amount_subunits: int,
    currency: str = "GHS",
    status: str = "success",
) -> dict:
    return {
        "status": True,
        "message": "Verification successful",
        "data": {
            "status": status,
            "reference": reference,
            "amount": amount_subunits,
            "currency": currency,
            "paid_at": "2026-08-20T12:00:00.000Z",
            "gateway_response": "Successful",
        },
    }


class FakeNetwork(NetworkAccessProvider):
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.voucher_calls = 0

    def health(self) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_voucher(self, **kwargs) -> ProviderResult:
        self.voucher_calls += 1
        if self.fail:
            raise ServiceError("ruijie boom", code="provider_error", status_code=502)
        return ProviderResult(
            ok=True, code="abcd-efgh", provider_ref="v-1", detail="created"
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
def paystack_on(monkeypatch):
    monkeypatch.setattr(settings, "PAYSTACK_ENABLED", True)
    monkeypatch.setattr(settings, "PAYSTACK_SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", True)
    monkeypatch.setattr(settings, "RUIJIE_ALLOW_MUTATIONS", True)
    monkeypatch.setattr(settings, "CREDENTIALS_FERNET_KEY", Fernet.generate_key().decode())
    crypto._cipher_for.cache_clear()
    yield
    crypto._cipher_for.cache_clear()


@pytest.fixture()
def network(monkeypatch):
    holder = {"provider": FakeNetwork()}
    monkeypatch.setattr(
        "app.services.provisioning.get_network_provider",
        lambda _db: holder["provider"],
    )
    return holder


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


def _provider_with_handler(handler) -> PaystackProvider:
    transport = httpx.MockTransport(handler)
    return PaystackProvider(secret_key=SECRET, transport=transport)


# --- signature ------------------------------------------------------------


def test_webhook_signature_hmac_sha512():
    body = b'{"event":"charge.success","data":{"id":1}}'
    provider = PaystackProvider(secret_key=SECRET, transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    assert provider.verify_webhook_signature(body=body, signature=_sign(body)) is True
    assert provider.verify_webhook_signature(body=body, signature="deadbeef") is False
    assert provider.verify_webhook_signature(body=body, signature="") is False


def test_amount_to_subunits_ghs():
    assert amount_to_subunits(Decimal("20.00")) == 2000
    assert amount_to_subunits("10.50") == 1050


# --- successful payment ---------------------------------------------------


def test_successful_charge_verifies_and_provisions(
    db, customer, voucher_plan, paystack_on, network, monkeypatch
):
    _bind_plan(db, voucher_plan)
    amount = amount_to_subunits(voucher_plan.price_amount)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transaction/initialize"):
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "authorization_url": "https://checkout.paystack.com/abc",
                        "access_code": "access_abc",
                        "reference": json.loads(request.content)["reference"],
                    },
                },
            )
        if "/transaction/verify/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=_verify_body(reference=ref, amount_subunits=amount))
        raise AssertionError(request.url.path)

    provider = _provider_with_handler(handler)
    monkeypatch.setattr(payment_service, "get_payment_provider", lambda: provider)

    payment = payment_service.initiate_paystack_payment(
        db, customer=customer, plan_id=voucher_plan.id, idempotency_key="psk-ok-1"
    )
    assert payment.status == PaymentStatus.PROCESSING.value
    assert payment.authorization_url == "https://checkout.paystack.com/abc"

    payload = _charge_payload(reference=payment.transaction_reference, amount_subunits=amount)
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    result = payment_service.handle_paystack_webhook(
        db, body=body, signature=_sign(body)
    )

    db.refresh(payment)
    sub = db.query(Subscription).filter(Subscription.id == result["subscription_id"]).one()
    assert result["ok"] is True
    assert payment.status == PaymentStatus.COMPLETED.value
    assert sub.status == "active"
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    assert network["provider"].voucher_calls == 1


# --- webhook replay -------------------------------------------------------


def test_webhook_replay_does_not_double_provision(
    db, customer, voucher_plan, paystack_on, network, monkeypatch
):
    _bind_plan(db, voucher_plan)
    amount = amount_to_subunits(voucher_plan.price_amount)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transaction/initialize"):
            ref = json.loads(request.content)["reference"]
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "authorization_url": "https://checkout.paystack.com/x",
                        "access_code": "ac",
                        "reference": ref,
                    },
                },
            )
        if "/transaction/verify/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=_verify_body(reference=ref, amount_subunits=amount))
        raise AssertionError(request.url.path)

    monkeypatch.setattr(
        payment_service, "get_payment_provider", lambda: _provider_with_handler(handler)
    )
    payment = payment_service.initiate_paystack_payment(
        db, customer=customer, plan_id=voucher_plan.id, idempotency_key="psk-dup"
    )
    payload = _charge_payload(
        reference=payment.transaction_reference, amount_subunits=amount, charge_id=4242
    )
    body = json.dumps(payload).encode("utf-8")
    sig = _sign(body)

    first = payment_service.handle_paystack_webhook(db, body=body, signature=sig)
    second = payment_service.handle_paystack_webhook(db, body=body, signature=sig)

    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert db.query(Subscription).count() == 1
    assert network["provider"].voucher_calls == 1
    assert (
        db.query(PaymentWebhookEvent)
        .filter(PaymentWebhookEvent.event_id == "charge.success:4242")
        .count()
        == 1
    )


# --- signature failure ----------------------------------------------------


def test_bad_signature_is_rejected(db, paystack_on, monkeypatch):
    monkeypatch.setattr(
        payment_service,
        "get_payment_provider",
        lambda: PaystackProvider(secret_key=SECRET, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
    )
    body = b'{"event":"charge.success","data":{"id":1,"reference":"x"}}'
    with pytest.raises(ServiceError) as exc:
        payment_service.handle_paystack_webhook(db, body=body, signature="not-valid")
    assert exc.value.code == "invalid_signature"
    assert exc.value.status_code == 401
    assert db.query(PaymentWebhookEvent).filter_by(signature_ok=False).count() == 1
    assert db.query(Subscription).count() == 0


# --- amount mismatch ------------------------------------------------------


def test_amount_mismatch_fails_payment_without_subscription(
    db, customer, voucher_plan, paystack_on, network, monkeypatch
):
    _bind_plan(db, voucher_plan)
    expected = amount_to_subunits(voucher_plan.price_amount)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transaction/initialize"):
            ref = json.loads(request.content)["reference"]
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "authorization_url": "https://checkout.paystack.com/x",
                        "access_code": "ac",
                        "reference": ref,
                    },
                },
            )
        if "/transaction/verify/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            # Paystack reports a different amount than the plan
            return httpx.Response(
                200, json=_verify_body(reference=ref, amount_subunits=expected + 500)
            )
        raise AssertionError(request.url.path)

    monkeypatch.setattr(
        payment_service, "get_payment_provider", lambda: _provider_with_handler(handler)
    )
    payment = payment_service.initiate_paystack_payment(
        db, customer=customer, plan_id=voucher_plan.id, idempotency_key="psk-amt"
    )
    payload = _charge_payload(
        reference=payment.transaction_reference, amount_subunits=expected + 500
    )
    body = json.dumps(payload).encode("utf-8")

    with pytest.raises(ServiceError) as exc:
        payment_service.handle_paystack_webhook(db, body=body, signature=_sign(body))
    assert exc.value.code == "amount_mismatch"

    db.refresh(payment)
    assert payment.status == PaymentStatus.FAILED.value
    assert db.query(Subscription).count() == 0
    assert network["provider"].voucher_calls == 0


# --- provisioning failure after verified ----------------------------------


def test_provisioning_failure_keeps_money_verified(
    db, customer, voucher_plan, paystack_on, network, monkeypatch
):
    _bind_plan(db, voucher_plan)
    network["provider"] = FakeNetwork(fail=True)
    amount = amount_to_subunits(voucher_plan.price_amount)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transaction/initialize"):
            ref = json.loads(request.content)["reference"]
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "authorization_url": "https://checkout.paystack.com/x",
                        "access_code": "ac",
                        "reference": ref,
                    },
                },
            )
        if "/transaction/verify/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=_verify_body(reference=ref, amount_subunits=amount))
        raise AssertionError(request.url.path)

    monkeypatch.setattr(
        payment_service, "get_payment_provider", lambda: _provider_with_handler(handler)
    )
    class Boom(FakeNetwork):
        def create_voucher(self, **kwargs):
            self.voucher_calls += 1
            raise ProviderError("ruijie unreachable")

    network["provider"] = Boom()

    payment = payment_service.initiate_paystack_payment(
        db, customer=customer, plan_id=voucher_plan.id, idempotency_key="psk-prov-fail"
    )
    payload = _charge_payload(
        reference=payment.transaction_reference, amount_subunits=amount, charge_id=77
    )
    body = json.dumps(payload).encode("utf-8")
    result = payment_service.handle_paystack_webhook(db, body=body, signature=_sign(body))

    db.refresh(payment)
    sub = db.query(Subscription).one()
    assert payment.status == PaymentStatus.PROVISIONING_FAILED.value
    assert payment_state.money_is_verified(payment) is True
    assert sub.status == "pending_provision"
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    assert result["payment_status"] == "provisioning_failed"


def test_retry_provisioning_after_failure(
    db, customer, voucher_plan, paystack_on, network, monkeypatch
):
    _bind_plan(db, voucher_plan)
    amount = amount_to_subunits(voucher_plan.price_amount)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transaction/initialize"):
            ref = json.loads(request.content)["reference"]
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "authorization_url": "https://checkout.paystack.com/x",
                        "access_code": "ac",
                        "reference": ref,
                    },
                },
            )
        if "/transaction/verify/" in request.url.path:
            ref = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=_verify_body(reference=ref, amount_subunits=amount))
        raise AssertionError(request.url.path)

    monkeypatch.setattr(
        payment_service, "get_payment_provider", lambda: _provider_with_handler(handler)
    )

    class Flaky(FakeNetwork):
        def __init__(self):
            super().__init__()
            self.fail = True

        def create_voucher(self, **kwargs):
            self.voucher_calls += 1
            if self.fail:
                raise ProviderError("temporary")
            return ProviderResult(
                ok=True, code="wxyz-9999", provider_ref="v-9", detail="ok"
            )

    flaky = Flaky()
    network["provider"] = flaky

    payment = payment_service.initiate_paystack_payment(
        db, customer=customer, plan_id=voucher_plan.id, idempotency_key="psk-retry"
    )
    payload = _charge_payload(
        reference=payment.transaction_reference, amount_subunits=amount, charge_id=88
    )
    body = json.dumps(payload).encode("utf-8")
    payment_service.handle_paystack_webhook(db, body=body, signature=_sign(body))
    db.refresh(payment)
    assert payment.status == PaymentStatus.PROVISIONING_FAILED.value

    flaky.fail = False
    sub = payment_service.retry_provisioning(
        db, payment, actor_type="admin", actor_id=1
    )
    db.refresh(payment)
    assert payment.status == PaymentStatus.COMPLETED.value
    assert sub.status == "active"
    assert db.query(Subscription).count() == 1


def test_frontend_success_claim_without_paystack_verify_is_impossible(
    db, customer, voucher_plan, paystack_on, monkeypatch
):
    """Calling fulfill always hits Paystack verify — no local short-circuit on claim."""
    payment = payment_state.create_payment(
        db,
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        amount=voucher_plan.price_amount,
        currency=voucher_plan.currency,
        method="paystack",
        transaction_reference="NM-claim",
        idempotency_key="claim-1",
        paystack_reference="NM-claim",
    )
    payment_state.mark_processing(db, payment)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_verify_body(
                reference="NM-claim",
                amount_subunits=amount_to_subunits(voucher_plan.price_amount),
                status="abandoned",
            ),
        )

    monkeypatch.setattr(
        payment_service, "get_payment_provider", lambda: _provider_with_handler(handler)
    )
    with pytest.raises(ServiceError) as exc:
        payment_service.fulfill_paystack_reference(db, reference="NM-claim")
    assert exc.value.code == "paystack_not_successful"
    db.refresh(payment)
    assert payment.status == PaymentStatus.FAILED.value

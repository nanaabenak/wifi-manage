"""Provisioning state machine tests.

The provider is faked at the `NetworkAccessProvider` seam so these tests cover
NetManager's rules — state transitions, credential storage, failure handling,
duplicate prevention — and one end-to-end case drives the real Ruijie provider
over a mocked HTTP transport.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest
from cryptography.fernet import Fernet

from app.core import crypto
from app.core.config import settings
from app.core.errors import ServiceError
from app.models.payment import Payment
from app.models.plan import PlanRuijieBinding
from app.models.subscription import ProviderResource, Subscription, SubscriptionCredential
from app.providers.network.base import (
    CustomCodeRejected,
    NetworkAccessProvider,
    ProviderResult,
)
from app.providers.network.ruijie.errors import RuijieTimeoutError, RuijieTransportError
from app.services import payments as payment_service
from app.services import provisioning as provisioning_service
from app.services import subscriptions as subscription_service
from app.services.provisioning import ProvisioningState, provision_subscription

GROUP = "1789"
PACKAGE = "ug-1"
PROFILE = "p-1"


# --- fakes ----------------------------------------------------------------


class FakeProvider(NetworkAccessProvider):
    def __init__(
        self,
        *,
        voucher_error: Exception | None = None,
        custom_voucher_error: Exception | None = None,
        account_error: Exception | None = None,
    ):
        self.voucher_error = voucher_error
        self.custom_voucher_error = custom_voucher_error
        self.account_error = account_error
        self.voucher_calls: list[str | None] = []
        self.account_calls: list[tuple[str, str]] = []

    def health(self) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_voucher(
        self, *, group_id, custom_code=None, package_id=None, profile_id=None, **kwargs
    ) -> ProviderResult:
        self.voucher_calls.append(custom_code)
        if custom_code and self.custom_voucher_error:
            raise self.custom_voucher_error
        if self.voucher_error:
            raise self.voucher_error
        code = custom_code or f"gen{len(self.voucher_calls)}-code"
        return ProviderResult(
            ok=True,
            code=code,
            provider_ref=f"uuid-{code}",
            detail="Voucher created",
        )

    def create_fixed_account(
        self, *, group_id, username, password, package_id=None, profile_id=None, **kwargs
    ) -> ProviderResult:
        self.account_calls.append((username, password))
        if self.account_error:
            raise self.account_error
        return ProviderResult(
            ok=True,
            code=username,
            provider_ref=f"uuid-{username}",
            detail="Fixed account created",
        )

    def delete_fixed_account(self, *, account_id, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def kick_client(self, *, mac, group_id=None, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def list_online_clients(self, *, group_id) -> ProviderResult:
        return ProviderResult(ok=True)


@pytest.fixture()
def ruijie_live(monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", True)
    monkeypatch.setattr(settings, "RUIJIE_GROUP_ID", GROUP)
    monkeypatch.setattr(settings, "CREDENTIALS_FERNET_KEY", Fernet.generate_key().decode())
    crypto._cipher_for.cache_clear()
    yield
    crypto._cipher_for.cache_clear()


@pytest.fixture()
def fake_provider(monkeypatch):
    provider = FakeProvider()

    def install(p: FakeProvider) -> FakeProvider:
        monkeypatch.setattr(
            provisioning_service, "get_network_provider", lambda _db: p
        )
        return p

    install(provider)
    provider.install = install  # type: ignore[attr-defined]
    return provider


def bind_plan(db, plan) -> PlanRuijieBinding:
    binding = PlanRuijieBinding(
        plan_id=plan.id,
        ruijie_group_id=GROUP,
        ruijie_user_group_id=PACKAGE,
        ruijie_profile_id=PROFILE,
    )
    db.add(binding)
    db.flush()
    db.refresh(plan)
    return binding


def make_subscription(db, customer, plan, *, custom_code: str | None = None) -> Subscription:
    sub = Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status="pending_provision",
        quota_mb=plan.quota_mb,
        used_mb=Decimal("0"),
        max_devices=plan.max_devices,
        provider="none",
        provider_status="unprovisioned",
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    provisioning_service.ensure_placeholder_credentials(
        db, sub, custom_code_requested=custom_code
    )
    return sub


def credential_of(db, sub) -> SubscriptionCredential:
    return (
        db.query(SubscriptionCredential)
        .filter(SubscriptionCredential.subscription_id == sub.id)
        .one()
    )


def resource_of(db, sub) -> ProviderResource:
    return (
        db.query(ProviderResource)
        .filter(ProviderResource.subscription_id == sub.id)
        .one()
    )


# --- voucher creation -----------------------------------------------------


def test_voucher_provisioning_activates_and_stores_identifier(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)

    provision_subscription(db, sub)

    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    assert sub.status == "active"
    assert sub.provider == "ruijie"
    assert sub.starts_at is not None and sub.ends_at is not None
    assert sub.last_error is None

    cred = credential_of(db, sub)
    assert cred.provider_code == "gen1-code"
    assert cred.display_code == "gen1-code"
    assert cred.provider_ref == "uuid-gen1-code"

    resource = resource_of(db, sub)
    assert resource.resource_kind == "voucher"
    assert resource.provision_status == "active"
    assert resource.provider_ref == "uuid-gen1-code"
    assert resource.sync_status == "ok"


def test_voucher_credential_is_revealed_to_owner_only(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)
    provision_subscription(db, sub)

    revealed = subscription_service.reveal_credential(db, sub, customer_id=customer.id)
    assert revealed["provider_code"] == "gen1-code"
    assert revealed["is_usable"] is True
    assert revealed["provisioning_state"] == "ACTIVE"

    with pytest.raises(ServiceError) as err:
        subscription_service.reveal_credential(db, sub, customer_id=customer.id + 999)
    assert err.value.status_code == 403


def test_credentials_are_withheld_until_provisioning_succeeds(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)

    with pytest.raises(ServiceError) as err:
        subscription_service.reveal_credential(db, sub, customer_id=customer.id)
    assert err.value.status_code == 409
    assert err.value.code == "not_provisioned"


# --- account creation -----------------------------------------------------


def test_account_provisioning_stores_encrypted_password(
    db, customer, account_plan, ruijie_live, fake_provider
):
    bind_plan(db, account_plan)
    sub = make_subscription(db, customer, account_plan)

    provision_subscription(db, sub)

    cred = credential_of(db, sub)
    username, password = fake_provider.account_calls[0]
    assert username == cred.provider_code == f"nm{customer.id}s{sub.id}"
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    assert sub.status == "active"
    assert sub.quota_mb is None  # unlimited plan

    assert cred.secret_encrypted and password not in cred.secret_encrypted
    assert crypto.decrypt_secret(cred.secret_encrypted) == password

    revealed = subscription_service.reveal_credential(db, sub, customer_id=customer.id)
    assert revealed["password"] == password
    assert revealed["auth_kind"] == "account"


def test_account_retry_reuses_the_same_password(
    db, customer, account_plan, ruijie_live, fake_provider
):
    bind_plan(db, account_plan)
    sub = make_subscription(db, customer, account_plan)

    failing = fake_provider.install(
        FakeProvider(account_error=RuijieTransportError("connection reset"))
    )
    provision_subscription(db, sub)
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    first_password = failing.account_calls[0][1]

    healthy = fake_provider.install(FakeProvider())
    provision_subscription(db, sub)

    assert healthy.account_calls[0][1] == first_password
    assert crypto.decrypt_secret(credential_of(db, sub).secret_encrypted) == first_password


# --- failure, timeout, retry ---------------------------------------------


def test_failure_preserves_payment_and_subscription(
    db, customer, voucher_plan, admin, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    fake_provider.install(FakeProvider(voucher_error=RuijieTransportError("boom")))

    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-9",
        idempotency_key="prov-fail-1",
    )
    sub = payment_service.confirm_payment(
        db, payment, actor_type="admin", actor_id=admin.id
    )

    assert payment.status == "provisioning_failed"
    assert payment.subscription_id == sub.id
    assert db.query(Subscription).filter(Subscription.id == sub.id).one() is sub
    assert sub.status == "pending_provision"
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    assert "boom" in sub.last_error
    assert resource_of(db, sub).provision_status == "failed"


def test_timeout_is_recorded_as_failed_and_can_be_retried(
    db, customer, voucher_plan, admin, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)

    fake_provider.install(
        FakeProvider(voucher_error=RuijieTimeoutError("read timeout", endpoint="voucher/create"))
    )
    provision_subscription(db, sub)
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    assert sub.status == "pending_provision"

    healthy = fake_provider.install(FakeProvider())
    subscription_service.retry_provision(db, sub.id, admin_id=admin.id)

    assert healthy.voucher_calls == [None]
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    assert sub.status == "active"
    assert sub.last_error is None


def test_failed_provisioning_never_activates_the_subscription(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)
    fake_provider.install(FakeProvider(voucher_error=RuijieTransportError("nope")))
    provision_subscription(db, sub)

    with pytest.raises(ServiceError) as err:
        subscription_service.activate_for_display(db, sub)
    assert err.value.code == "not_provisioned"
    assert sub.status == "pending_provision"


def test_unbound_plan_fails_without_calling_the_provider(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    sub = make_subscription(db, customer, voucher_plan)

    provision_subscription(db, sub)

    assert fake_provider.voucher_calls == []
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    assert "ruijie_user_group_id" in sub.last_error


# --- duplicate provisioning ----------------------------------------------


def test_duplicate_provisioning_is_skipped(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)

    provision_subscription(db, sub)
    provision_subscription(db, sub)
    provision_subscription(db, sub)

    assert fake_provider.voucher_calls == [None]
    assert credential_of(db, sub).provider_code == "gen1-code"
    assert db.query(ProviderResource).filter(
        ProviderResource.subscription_id == sub.id
    ).count() == 1


def test_in_flight_provisioning_refuses_a_second_attempt(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)
    sub.provider_status = "provisioning"
    db.flush()

    with pytest.raises(ServiceError) as err:
        provision_subscription(db, sub)
    assert err.value.code == "provision_in_progress"
    assert fake_provider.voucher_calls == []


def test_confirming_a_payment_twice_provisions_once(
    db, customer, voucher_plan, admin, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-10",
        idempotency_key="prov-dup-1",
    )
    first = payment_service.confirm_payment(db, payment, actor_type="admin", actor_id=admin.id)
    second = payment_service.confirm_payment(db, payment, actor_type="admin", actor_id=admin.id)

    assert first.id == second.id
    assert fake_provider.voucher_calls == [None]
    assert db.query(Subscription).filter(Subscription.customer_id == customer.id).count() == 1


# --- custom voucher codes -------------------------------------------------


def test_unverified_custom_code_falls_back_to_a_generated_code(
    db, customer, voucher_plan, ruijie_live, fake_provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CUSTOM_VOUCHER_CODES", False)
    voucher_plan.allow_custom_voucher_code = True
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan, custom_code="ilovewifi")

    provision_subscription(db, sub)

    assert fake_provider.voucher_calls == [None]  # requested code never sent
    cred = credential_of(db, sub)
    assert cred.custom_code_requested == "ilovewifi"
    assert cred.custom_code_status == "generated_fallback"
    assert cred.provider_code == "gen1-code"
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value


def test_verified_custom_code_is_sent_in_documented_format(
    db, customer, voucher_plan, ruijie_live, fake_provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CUSTOM_VOUCHER_CODES", True)
    voucher_plan.allow_custom_voucher_code = True
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan, custom_code="ilovewifi")

    provision_subscription(db, sub)

    sent = fake_provider.voucher_calls[0]
    assert sent is not None and len(sent) == 9 and sent[4] == "-"
    cred = credential_of(db, sub)
    assert cred.custom_code_status == "accepted"
    assert cred.provider_code == sent


def test_plan_that_disallows_custom_codes_ignores_the_request(
    db, customer, voucher_plan, ruijie_live, fake_provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CUSTOM_VOUCHER_CODES", True)
    voucher_plan.allow_custom_voucher_code = False
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan, custom_code="abcd-efgh")

    provision_subscription(db, sub)

    assert fake_provider.voucher_calls == [None]
    assert credential_of(db, sub).custom_code_status == "generated_fallback"


def test_rejected_custom_code_falls_back_within_the_same_attempt(
    db, customer, voucher_plan, ruijie_live, fake_provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CUSTOM_VOUCHER_CODES", True)
    voucher_plan.allow_custom_voucher_code = True
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan, custom_code="abcd-efgh")
    fake_provider.install(
        FakeProvider(custom_voucher_error=CustomCodeRejected("abcd-efgh", "code in use"))
    )

    provision_subscription(db, sub)

    provider = provisioning_service.get_network_provider(db)
    assert provider.voucher_calls == ["abcd-efgh", None]
    cred = credential_of(db, sub)
    assert cred.custom_code_status == "rejected"
    assert cred.provider_code == "gen2-code"
    assert sub.provisioning_state == ProvisioningState.ACTIVE.value


# --- Ruijie disabled ------------------------------------------------------


def test_disabled_ruijie_records_intent_and_stays_pending(db, customer, voucher_plan, admin):
    payment = payment_service.create_manual_payment(
        db,
        customer=customer,
        plan_id=voucher_plan.id,
        manual_reference="BANK-11",
        idempotency_key="prov-off-1",
    )
    sub = payment_service.confirm_payment(db, payment, actor_type="admin", actor_id=admin.id)

    assert settings.RUIJIE_ENABLED is False
    assert sub.provisioning_state == ProvisioningState.PENDING.value
    assert sub.status == "pending_provision"
    assert sub.provider == "none"

    from app.models.provider import ProviderOutbox

    outbox = db.query(ProviderOutbox).filter(ProviderOutbox.command == "PROVISION").all()
    assert len(outbox) == 1
    assert outbox[0].payload["subscription_id"] == sub.id


# --- end-to-end through the real Ruijie provider --------------------------


def test_end_to_end_voucher_provisioning_over_mocked_http(
    db, customer, voucher_plan, ruijie_live, monkeypatch
):
    from app.providers.network.ruijie import (
        RuijieClientConfig,
        RuijieCloudClient,
        RuijieCloudProvider,
        RuijieTransport,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "access_token" in path:
            return httpx.Response(200, json={"code": 0, "msg": "OK.", "accessToken": "T" * 32})
        if "voucher/create" in path:
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "msg": "OK.",
                    "data": [
                        {
                            "uuid": "v-77",
                            "codeNo": "wxyz-1234",
                            "status": "1",
                            "quota": 10240,
                        }
                    ],
                },
            )
        raise AssertionError(f"unexpected path {path}")

    config = RuijieClientConfig(
        base_url="https://cloud-as.example.test",
        appid="Tartestxxxxx",
        secret="Dartestxxxxx",
        group_id=GROUP,
        backoff_base=0,
        allow_mutations=True,
    )
    transport = RuijieTransport(
        config.transport_config(),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _s: None,
    )
    provider = RuijieCloudProvider(RuijieCloudClient(config, transport=transport))
    monkeypatch.setattr(provisioning_service, "get_network_provider", lambda _db: provider)

    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)

    provision_subscription(db, sub)

    assert sub.provisioning_state == ProvisioningState.ACTIVE.value
    cred = credential_of(db, sub)
    assert cred.provider_code == "wxyz-1234"
    assert resource_of(db, sub).provider_ref == "v-77"


def test_provisioning_requires_an_encryption_key_for_account_secrets(
    db, customer, account_plan, ruijie_live, fake_provider, monkeypatch
):
    monkeypatch.setattr(settings, "CREDENTIALS_FERNET_KEY", "")
    bind_plan(db, account_plan)
    sub = make_subscription(db, customer, account_plan)

    provision_subscription(db, sub)

    assert fake_provider.account_calls == []
    assert sub.provisioning_state == ProvisioningState.FAILED.value
    assert "CREDENTIALS_FERNET_KEY" in sub.last_error


def test_audit_trail_records_success_and_failure(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    from app.models.audit import AuditEvent

    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)
    fake_provider.install(FakeProvider(voucher_error=RuijieTransportError("down")))
    provision_subscription(db, sub)
    fake_provider.install(FakeProvider())
    provision_subscription(db, sub)

    actions = [
        e.action
        for e in db.query(AuditEvent).filter(AuditEvent.entity_id == sub.id).all()
    ]
    assert "provision.failed" in actions
    assert "provision.succeeded" in actions


def test_provisioning_timestamps_use_plan_validity(
    db, customer, voucher_plan, ruijie_live, fake_provider
):
    bind_plan(db, voucher_plan)
    sub = make_subscription(db, customer, voucher_plan)
    provision_subscription(db, sub)

    starts = sub.starts_at
    ends = sub.ends_at
    if starts.tzinfo is None:
        starts = starts.replace(tzinfo=timezone.utc)
        ends = ends.replace(tzinfo=timezone.utc)
    assert starts <= datetime.now(timezone.utc)
    assert round((ends - starts).total_seconds() / 3600) == voucher_plan.validity_hours

"""Quota and time enforcement tests.

The provider is faked at the `NetworkAccessProvider` seam. What is asserted
here is NetManager's half: when cutoff happens, that it happens exactly once,
that a Ruijie failure never silently becomes a success, and that access comes
back only after a confirmed payment has been provisioned *and* verified.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.config import settings
from app.core.errors import ServiceError
from app.jobs import base as job_base
from app.jobs.handlers import EXPIRY_JOB_NAME, QUOTA_JOB_NAME
from app.jobs.handlers.enforcement import expiry_scan_handler, quota_enforcer_handler
from app.models.audit import AuditEvent, Notification
from app.models.payment import Payment
from app.models.subscription import ProviderResource, Subscription, SubscriptionCredential
from app.models.subscription_device import SubscriptionDevice
from app.providers.network.base import (
    CapabilityDisabled,
    NetworkAccessProvider,
    ProviderError,
    ProviderResult,
)
from app.services import devices as device_service
from app.services import enforcement
from app.services.enforcement import (
    EnforcementReason,
    access_state,
    enforce_subscription,
    evaluate,
    restore_access,
    scan_and_enforce,
)

MAC_A = "AA:BB:CC:DD:EE:01"
MAC_B = "AA:BB:CC:DD:EE:02"
MAC_C = "AA:BB:CC:DD:EE:03"


# --- fakes ----------------------------------------------------------------


class FakeProvider(NetworkAccessProvider):
    def __init__(
        self,
        *,
        delete_error: Exception | None = None,
        verify: ProviderResult | None = None,
        verify_error: Exception | None = None,
    ):
        self.delete_error = delete_error
        self.verify_result = verify
        self.verify_error = verify_error
        self.deleted: list[str] = []
        self.verified: list[str] = []
        self.kicked: list[str] = []

    def health(self) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_voucher(self, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def create_fixed_account(self, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True)

    def delete_fixed_account(self, *, account_id, **kwargs) -> ProviderResult:
        if self.delete_error:
            raise self.delete_error
        self.deleted.append(account_id)
        return ProviderResult(ok=True, provider_ref=account_id, detail="Account deleted")

    def kick_client(self, *, mac, group_id=None, **kwargs) -> ProviderResult:
        if not settings.RUIJIE_CLIENT_KICK:
            raise CapabilityDisabled("ruijie.client_kick")
        self.kicked.append(mac)
        return ProviderResult(ok=True, detail="KICK queued")

    def list_online_clients(self, *, group_id, **kwargs) -> ProviderResult:
        return ProviderResult(ok=True, raw={"clients": []})

    def verify_credential(self, *, group_id, auth_kind, code, **kwargs) -> ProviderResult:
        self.verified.append(code)
        if self.verify_error:
            raise self.verify_error
        if self.verify_result is not None:
            return self.verify_result
        return ProviderResult(ok=True, detail="Ruijie confirms the credential")


@pytest.fixture()
def provider(monkeypatch):
    holder = {"provider": FakeProvider()}
    monkeypatch.setattr(enforcement, "get_network_provider", lambda _db: holder["provider"])
    monkeypatch.setattr(device_service, "get_network_provider", lambda _db: holder["provider"])
    return holder


def install(holder, fake: FakeProvider) -> FakeProvider:
    holder["provider"] = fake
    return fake


# --- builders -------------------------------------------------------------


def make_subscription(
    db,
    customer,
    plan,
    *,
    status="active",
    used_mb="0",
    ends_in_hours: float | None = 24,
    provider_status="active",
    auth_kind=None,
    code="abcd-efgh",
    with_payment=True,
) -> Subscription:
    now = datetime.now(timezone.utc)
    sub = Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status=status,
        quota_mb=plan.quota_mb,
        used_mb=Decimal(used_mb),
        max_devices=plan.max_devices,
        provider="ruijie",
        provider_status=provider_status,
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=ends_in_hours) if ends_in_hours is not None else None,
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()

    if with_payment:
        payment = Payment(
            customer_id=customer.id,
            plan_id=plan.id,
            amount=plan.price_amount,
            currency=plan.currency,
            method="manual",
            status="verified",
            confirmed_at=now,
            manual_reference=f"ref-{sub.id}",
            transaction_reference=f"tx-{sub.id}",
            idempotency_key=f"key-{sub.id}",
            subscription_id=sub.id,
        )
        db.add(payment)
        db.flush()
        sub.payment_id = payment.id

    kind = auth_kind or plan.service_type
    db.add(
        SubscriptionCredential(
            subscription_id=sub.id,
            auth_kind=kind,
            display_code=code,
            provider_code=code,
            custom_code_status="n/a",
        )
    )
    db.add(
        ProviderResource(
            subscription_id=sub.id,
            resource_kind=kind,
            provider_ref=code,
            provision_status="active",
            sync_status="ok",
        )
    )
    db.flush()
    db.refresh(sub)
    return sub


def add_device(db, subscription, mac: str, *, status="online") -> SubscriptionDevice:
    now = datetime.now(timezone.utc)
    device = SubscriptionDevice(
        subscription_id=subscription.id,
        mac_normalized=device_service.normalize_mac(mac),
        mac_display=mac,
        status=status,
        first_seen_at=now,
        last_seen_at=now,
        connected_at=now,
    )
    db.add(device)
    db.flush()
    return device


def audits(db, action: str) -> list[AuditEvent]:
    return db.query(AuditEvent).filter(AuditEvent.action == action).all()


def notifications(db, event_type: str) -> list[Notification]:
    return db.query(Notification).filter(Notification.event_type == event_type).all()


# --- cutoff conditions ----------------------------------------------------


def test_exact_quota_limit_triggers_cutoff(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, used_mb=str(voucher_plan.quota_mb))

    assert evaluate(sub) == [EnforcementReason.QUOTA_EXHAUSTED]
    result = enforce_subscription(db, sub)

    assert result.changed is True
    assert result.status == "quota_exhausted"
    assert sub.status == "quota_exhausted"
    assert len(notifications(db, "quota_exhausted")) == 1
    assert len(audits(db, "subscription.enforced")) == 1


def test_exceeded_quota_triggers_cutoff(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, used_mb=str(voucher_plan.quota_mb + 500))

    result = enforce_subscription(db, sub)

    assert result.reasons == ["quota_exhausted"]
    assert sub.status == "quota_exhausted"
    assert float(sub.remaining_mb) < 0


def test_usage_below_quota_is_left_alone(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, used_mb="1024")

    result = enforce_subscription(db, sub)

    assert result.changed is False
    assert sub.status == "active"
    assert audits(db, "subscription.enforced") == []


def test_expiry_triggers_cutoff(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)

    assert evaluate(sub) == [EnforcementReason.EXPIRED]
    result = enforce_subscription(db, sub)

    assert result.status == "expired"
    assert sub.status == "expired"
    assert len(notifications(db, "subscription_expired")) == 1


def test_unlimited_plan_only_expires(db, customer, account_plan, provider):
    sub = make_subscription(db, customer, account_plan, used_mb="99999", ends_in_hours=5)

    assert evaluate(sub) == []
    assert enforce_subscription(db, sub).changed is False


def test_simultaneous_expiry_and_quota_records_both_reasons(
    db, customer, voucher_plan, provider
):
    sub = make_subscription(
        db,
        customer,
        voucher_plan,
        used_mb=str(voucher_plan.quota_mb),
        ends_in_hours=-2,
    )

    result = enforce_subscription(db, sub)

    assert set(result.reasons) == {"quota_exhausted", "expired"}
    # Expiry outranks quota for the stored status: time cannot be topped up.
    assert sub.status == "expired"
    event = audits(db, "subscription.enforced")[0]
    assert set(event.data["reasons"]) == {"quota_exhausted", "expired"}
    assert len(notifications(db, "subscription_expired")) == 1


def test_quota_exhausted_subscription_later_expires(db, customer, voucher_plan, provider):
    sub = make_subscription(
        db, customer, voucher_plan, used_mb=str(voucher_plan.quota_mb), ends_in_hours=1
    )
    enforce_subscription(db, sub)
    assert sub.status == "quota_exhausted"

    later = datetime.now(timezone.utc) + timedelta(hours=2)
    result = enforce_subscription(db, sub, now=later)

    assert result.changed is True
    assert sub.status == "expired"


# --- idempotency ----------------------------------------------------------


def test_repeated_enforcement_changes_nothing(db, customer, account_plan, provider, monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ACCOUNT_DELETE_REVOKE", True)
    monkeypatch.setattr(settings, "RUIJIE_ALLOW_MUTATIONS", True)
    fake = install(provider, FakeProvider())
    sub = make_subscription(db, customer, account_plan, ends_in_hours=-1, code="acct-1")

    first = enforce_subscription(db, sub)
    second = enforce_subscription(db, sub)
    third = scan_and_enforce(db)

    assert first.changed is True
    assert second.changed is False
    assert third.enforced == 0
    assert len(audits(db, "subscription.enforced")) == 1
    assert len(notifications(db, "subscription_expired")) == 1
    assert fake.deleted == ["acct-1"]  # exactly one Ruijie call
    assert sub.provider_status == "revoked"


# --- revocation mechanisms ------------------------------------------------


def test_voucher_cutoff_reports_that_ruijie_cannot_revoke(
    db, customer, voucher_plan, provider
):
    sub = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)

    result = enforce_subscription(db, sub)

    assert result.revoke.mechanism == "not_documented"
    assert result.revoke.performed is False
    assert "no voucher disable or delete endpoint" in result.revoke.detail
    assert sub.status == "expired"  # NetManager cutoff still stands
    assert sub.provider_status == "revoke_pending"


def test_account_cutoff_uses_the_documented_delete(
    db, customer, account_plan, provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_ACCOUNT_DELETE_REVOKE", True)
    monkeypatch.setattr(settings, "RUIJIE_ALLOW_MUTATIONS", True)
    fake = install(provider, FakeProvider())
    sub = make_subscription(db, customer, account_plan, ends_in_hours=-1, code="acct-9")

    result = enforce_subscription(db, sub)

    assert result.revoke.mechanism == "account_delete"
    assert result.revoke.performed is True
    assert fake.deleted == ["acct-9"]
    assert sub.provider_status == "revoked"
    resource = db.query(ProviderResource).filter_by(subscription_id=sub.id).one()
    assert resource.provision_status == "revoked"


def test_account_cutoff_records_intent_when_capability_is_off(
    db, customer, account_plan, provider
):
    install(provider, FakeProvider(delete_error=CapabilityDisabled("ruijie.account_delete_revoke")))
    sub = make_subscription(db, customer, account_plan, ends_in_hours=-1)

    result = enforce_subscription(db, sub)

    assert result.revoke.mechanism == "capability_disabled"
    assert result.revoke.performed is False
    assert sub.status == "expired"
    assert sub.provider_status == "revoke_pending"


def test_failed_ruijie_enforcement_is_recorded_not_swallowed(
    db, customer, account_plan, provider
):
    install(provider, FakeProvider(delete_error=ProviderError("cloud unreachable")))
    sub = make_subscription(db, customer, account_plan, ends_in_hours=-1)

    result = enforce_subscription(db, sub)

    assert result.revoke.performed is False
    assert result.revoke.error == "cloud unreachable"
    assert len(audits(db, "enforcement.revoke_failed")) == 1
    # The customer is still cut off in NetManager even though Ruijie failed.
    assert sub.status == "expired"
    assert sub.provider_status == "revoke_pending"
    assert "cloud unreachable" in sub.last_error


def test_admin_can_retry_a_failed_revoke(db, customer, account_plan, provider, monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ACCOUNT_DELETE_REVOKE", True)
    monkeypatch.setattr(settings, "RUIJIE_ALLOW_MUTATIONS", True)
    install(provider, FakeProvider(delete_error=ProviderError("boom")))
    sub = make_subscription(db, customer, account_plan, ends_in_hours=-1, code="acct-r")
    enforce_subscription(db, sub)

    fake = install(provider, FakeProvider())
    outcome = enforcement.retry_revoke(db, sub, admin_id=1)

    assert outcome.performed is True
    assert fake.deleted == ["acct-r"]
    assert sub.provider_status == "revoked"


def test_disconnect_is_reported_unsupported_not_claimed(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)
    device = add_device(db, sub, MAC_A)

    result = enforce_subscription(db, sub)

    assert result.disconnect.supported is False
    assert result.disconnect.requested == 0
    assert "no client disconnect endpoint" in result.disconnect.detail
    assert device.status == "online"  # unchanged: nothing was actually cut


def test_disconnect_is_attempted_when_the_capability_is_enabled(
    db, customer, voucher_plan, provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CLIENT_KICK", True)
    fake = install(provider, FakeProvider())
    sub = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)
    device = add_device(db, sub, MAC_A)

    result = enforce_subscription(db, sub)

    assert result.disconnect.supported is True
    assert result.disconnect.requested == 1
    assert fake.kicked == [device.mac_normalized]
    assert device.status == "disconnect_requested"


# --- background jobs ------------------------------------------------------


def test_expiry_job_enforces_without_any_request(db, customer, voucher_plan, provider):
    expired = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)
    healthy = make_subscription(db, customer, voucher_plan, ends_in_hours=48, code="wxyz-0002")

    run = job_base.run_job(db, EXPIRY_JOB_NAME, expiry_scan_handler)

    assert run.status == "succeeded"
    assert run.rows_touched == 1
    assert run.meta["expired"] == 1
    db.refresh(expired)
    db.refresh(healthy)
    assert expired.status == "expired"
    assert healthy.status == "active"


def test_quota_job_only_enforces_quota(db, customer, voucher_plan, provider):
    over = make_subscription(db, customer, voucher_plan, used_mb=str(voucher_plan.quota_mb))
    expired = make_subscription(
        db, customer, voucher_plan, ends_in_hours=-1, code="wxyz-0003"
    )

    run = job_base.run_job(db, QUOTA_JOB_NAME, quota_enforcer_handler)

    assert run.meta["quota_exhausted"] == 1
    db.refresh(over)
    db.refresh(expired)
    assert over.status == "quota_exhausted"
    assert expired.status == "active"  # left for the expiry scanner


def test_scan_is_safe_to_run_repeatedly(db, customer, voucher_plan, provider):
    make_subscription(db, customer, voucher_plan, ends_in_hours=-1)

    first = scan_and_enforce(db)
    second = scan_and_enforce(db)

    assert first.enforced == 1
    assert second.enforced == 0
    assert len(audits(db, "subscription.enforced")) == 1


# --- restoration ----------------------------------------------------------


def test_successful_restoration_after_verification(db, customer, voucher_plan, provider):
    fake = install(provider, FakeProvider())
    sub = make_subscription(
        db, customer, voucher_plan, status="pending_provision", ends_in_hours=None
    )

    result = restore_access(db, sub)

    assert result.restored is True
    assert result.verification == "verified"
    assert fake.verified == ["abcd-efgh"]
    assert sub.status == "active"
    assert sub.ends_at is not None
    assert len(notifications(db, "access_restored")) == 1


def test_restoration_refuses_when_the_provider_cannot_find_the_credential(
    db, customer, voucher_plan, provider
):
    install(
        provider,
        FakeProvider(verify=ProviderResult(ok=False, detail="Ruijie has no voucher matching")),
    )
    sub = make_subscription(db, customer, voucher_plan, status="pending_provision")

    result = restore_access(db, sub)

    assert result.restored is False
    assert result.verification == "failed"
    assert sub.status == "pending_provision"
    assert sub.provider_status == "failed"
    assert len(audits(db, "restore.verification_failed")) == 1


def test_restoration_refuses_on_a_payment_record_alone(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, status="pending_provision")
    payment = db.query(Payment).filter(Payment.id == sub.payment_id).one()
    payment.status = "pending"
    db.flush()

    result = restore_access(db, sub)

    assert result.restored is False
    assert result.verification == "payment_unconfirmed"
    assert sub.status == "pending_provision"


def test_restoration_refuses_before_provisioning_succeeds(db, customer, voucher_plan, provider):
    sub = make_subscription(
        db, customer, voucher_plan, status="pending_provision", provider_status="failed"
    )

    result = restore_access(db, sub)

    assert result.restored is False
    assert result.verification == "not_provisioned"
    assert sub.status == "pending_provision"


def test_restoration_proceeds_when_the_provider_cannot_verify(
    db, customer, voucher_plan, provider
):
    """Recording provider: 'cannot check' must not be read as 'not there'."""
    install(
        provider,
        FakeProvider(verify=ProviderResult(ok=False, skipped=True, detail="cannot verify")),
    )
    sub = make_subscription(db, customer, voucher_plan, status="pending_provision")

    result = restore_access(db, sub)

    assert result.restored is True
    assert result.verification == "unsupported"
    assert sub.status == "active"


def test_transport_failure_during_verification_does_not_condemn_the_credential(
    db, customer, voucher_plan, provider
):
    install(provider, FakeProvider(verify_error=ProviderError("timeout")))
    sub = make_subscription(db, customer, voucher_plan, status="pending_provision")

    result = restore_access(db, sub)

    assert result.verification == "unsupported"
    assert sub.provider_status != "failed"


# --- two-device rule ------------------------------------------------------


def test_third_device_is_refused_and_names_the_occupied_slots(
    db, customer, voucher_plan, provider
):
    sub = make_subscription(db, customer, voucher_plan)
    device_service.upsert_device(db, subscription=sub, mac=MAC_A)
    device_service.upsert_device(db, subscription=sub, mac=MAC_B)

    with pytest.raises(ServiceError) as exc:
        device_service.upsert_device(db, subscription=sub, mac=MAC_C)

    assert exc.value.code == "device_limit"
    assert exc.value.status_code == 409
    active = exc.value.data["active_devices"]
    assert exc.value.data["max_devices"] == 2
    assert {d["mac_display"] for d in active} == {MAC_A, MAC_B}


def test_releasing_a_device_frees_the_slot_for_the_third(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan)
    first = device_service.upsert_device(db, subscription=sub, mac=MAC_A)
    device_service.upsert_device(db, subscription=sub, mac=MAC_B)

    released = device_service.release_device(
        db, subscription=sub, device_id=first.id, actor_type="customer", actor_id=customer.id
    )

    assert released["slot_released"] is True
    # No Ruijie disconnect API, so the session itself is not claimed as killed.
    assert released["network_disconnected"] is False
    assert "may stay connected" in released["detail"]
    assert released["slots_in_use"] == 1
    assert first.status == "offline"

    third = device_service.upsert_device(db, subscription=sub, mac=MAC_C)
    assert third.status == "online"
    assert len(audits(db, "device.released")) == 1


def test_release_attempts_a_kick_when_supported(
    db, customer, voucher_plan, provider, monkeypatch
):
    monkeypatch.setattr(settings, "RUIJIE_CLIENT_KICK", True)
    fake = install(provider, FakeProvider())
    sub = make_subscription(db, customer, voucher_plan)
    device = device_service.upsert_device(db, subscription=sub, mac=MAC_A)

    released = device_service.release_device(
        db, subscription=sub, device_id=device.id, actor_type="customer", actor_id=customer.id
    )

    assert released["network_disconnected"] is True
    assert fake.kicked == [device.mac_normalized]


def test_cut_off_subscription_refuses_new_devices(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, ends_in_hours=-1)
    enforce_subscription(db, sub)

    with pytest.raises(ServiceError) as exc:
        device_service.upsert_device(db, subscription=sub, mac=MAC_A)

    assert exc.value.code == "subscription_inactive"
    assert exc.value.data["can_renew"] is True


# --- customer-facing state ------------------------------------------------


def test_access_state_shows_cutoff_and_renewal_offer(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, used_mb=str(voucher_plan.quota_mb))
    add_device(db, sub, MAC_A)
    enforce_subscription(db, sub)

    state = access_state(db, sub)

    assert state["is_usable"] is False
    assert state["status"] == "quota_exhausted"
    assert state["reasons"] == ["quota_exhausted"]
    assert state["can_renew"] is True
    assert state["renew_plan_id"] == voucher_plan.id
    assert state["network_revocation_supported"] is False
    assert state["client_disconnect_supported"] is False
    assert "Renew" in state["message"]


def test_access_state_is_quiet_while_active(db, customer, voucher_plan, provider):
    sub = make_subscription(db, customer, voucher_plan, used_mb="10")

    state = access_state(db, sub)

    assert state["is_usable"] is True
    assert state["reasons"] == []
    assert state["can_renew"] is False
    assert state["message"] is None

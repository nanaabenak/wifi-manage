"""V1.5 schema, constraints, and duplicate-prevention tests."""

from __future__ import annotations

from datetime import timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    Customer,
    Payment,
    Plan,
    PlanRuijieBinding,
    ProviderOutbox,
    ProviderResource,
    Subscription,
    SubscriptionCredential,
    SubscriptionDevice,
    SubscriptionTrafficRecord,
    UsageSnapshot,
    can_mark_device_online,
)
from tests.conftest import utcnow


def test_customer_email_unique(db, customer):
    dup = Customer(
        email=customer.email,
        password_hash="x",
        full_name="Other",
        status="active",
    )
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.flush()


def test_customer_status_check(db):
    bad = Customer(
        email="bad@example.com",
        password_hash="x",
        full_name="Bad",
        status="nope",
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()


def test_plan_voucher_requires_quota(db):
    plan = Plan(
        code="BAD",
        name="Bad",
        service_type="voucher",
        price_amount=Decimal("10"),
        quota_mb=None,
        validity_hours=24,
    )
    db.add(plan)
    with pytest.raises(IntegrityError):
        db.flush()


def test_plan_account_unlimited(db, account_plan):
    assert account_plan.quota_mb is None
    assert account_plan.is_active is True


def test_plan_ruijie_binding_unique(db, voucher_plan):
    b1 = PlanRuijieBinding(
        plan_id=voucher_plan.id,
        ruijie_group_id="g1",
        ruijie_user_group_id="ug1",
        ruijie_profile_id="p1",
    )
    db.add(b1)
    db.flush()
    b2 = PlanRuijieBinding(plan_id=voucher_plan.id, ruijie_group_id="g2")
    db.add(b2)
    with pytest.raises(IntegrityError):
        db.flush()


def test_subscription_remaining_and_states(db, customer, voucher_plan):
    sub = Subscription(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        service_type="voucher",
        status="active",
        starts_at=utcnow(),
        ends_at=utcnow() + timedelta(days=30),
        quota_mb=10240,
        used_mb=Decimal("100.5"),
        max_devices=2,
        provider="ruijie",
        provider_status="active",
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    assert float(sub.remaining_mb) == pytest.approx(10240 - 100.5)


def test_payment_idempotency(db, customer, voucher_plan):
    p1 = Payment(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        amount=Decimal("20.00"),
        method="manual",
        status="pending",
        transaction_reference="ref-chk-1",
        idempotency_key="chk-1",
    )
    db.add(p1)
    db.flush()
    p2 = Payment(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        amount=Decimal("20.00"),
        method="manual",
        status="pending",
        transaction_reference="ref-chk-1b",
        idempotency_key="chk-1",
    )
    db.add(p2)
    with pytest.raises(IntegrityError):
        db.flush()


def test_paystack_reference_unique(db, customer, voucher_plan):
    for i in range(2):
        db.add(
            Payment(
                customer_id=customer.id,
                plan_id=voucher_plan.id,
                amount=Decimal("20.00"),
                method="paystack",
                status="pending",
                transaction_reference=f"tx-PSK-{i}",
                paystack_reference="PSK-1",
                idempotency_key=f"idemp-{i}",
            )
        )
    with pytest.raises(IntegrityError):
        db.flush()


def test_subscription_credentials_and_provider_resource(db, customer, voucher_plan):
    sub = Subscription(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        service_type="voucher",
        status="pending_provision",
        quota_mb=10240,
        used_mb=0,
        max_devices=2,
        provider="ruijie",
        provider_status="provisioning",
    )
    db.add(sub)
    db.flush()
    cred = SubscriptionCredential(
        subscription_id=sub.id,
        auth_kind="voucher",
        display_code="HOME-WIFI",
        provider_code="abcd-efgh",
        custom_code_status="generated_fallback",
    )
    db.add(cred)
    res = ProviderResource(
        subscription_id=sub.id,
        resource_kind="voucher",
        provider_ref="uuid-1",
        provision_status="active",
        sync_status="ok",
        last_synced_at=utcnow(),
    )
    db.add(res)
    db.flush()
    assert cred.subscription_id == sub.id


def test_device_mac_unique_per_subscription_and_two_device_rule(db, customer, voucher_plan):
    sub = Subscription(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        service_type="voucher",
        status="active",
        quota_mb=10240,
        used_mb=0,
        max_devices=2,
        provider="none",
        provider_status="unprovisioned",
    )
    db.add(sub)
    db.flush()
    now = utcnow()
    d1 = SubscriptionDevice(
        subscription_id=sub.id,
        mac_normalized="aabbccddeeff",
        status="online",
        first_seen_at=now,
        last_seen_at=now,
        connected_at=now,
    )
    d2 = SubscriptionDevice(
        subscription_id=sub.id,
        mac_normalized="112233445566",
        status="online",
        first_seen_at=now,
        last_seen_at=now,
        connected_at=now,
    )
    db.add_all([d1, d2])
    db.flush()
    devices = [d1, d2]
    assert can_mark_device_online(devices, mac_normalized="aabbccddeeff", max_devices=2)
    assert not can_mark_device_online(devices, mac_normalized="998877665544", max_devices=2)

    dup = SubscriptionDevice(
        subscription_id=sub.id,
        mac_normalized="aabbccddeeff",
        status="offline",
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.flush()


def test_traffic_fingerprint_dedupe_and_usage_snapshot(db, customer, voucher_plan):
    sub = Subscription(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        service_type="voucher",
        status="active",
        quota_mb=10240,
        used_mb=0,
        max_devices=2,
        provider="ruijie",
        provider_status="active",
    )
    db.add(sub)
    db.flush()
    now = utcnow()
    rec = SubscriptionTrafficRecord(
        subscription_id=sub.id,
        mac_normalized="aabbccddeeff",
        recorded_at=now,
        upload_mb=Decimal("1.5"),
        download_mb=Decimal("8.5"),
        total_mb=Decimal("10.0"),
        provider_source="ruijie_sta",
        provider_ref="sta-1",
        sync_fingerprint="fp-abc",
        created_at=now,
    )
    db.add(rec)
    db.flush()
    # Raw records are kept after usage snapshot
    snap = UsageSnapshot(
        subscription_id=sub.id,
        captured_at=now,
        used_mb=Decimal("10.0"),
        source="sta_counters",
    )
    db.add(snap)
    db.flush()
    assert db.query(SubscriptionTrafficRecord).count() == 1

    dup = SubscriptionTrafficRecord(
        subscription_id=sub.id,
        mac_normalized="aabbccddeeff",
        recorded_at=now,
        upload_mb=1,
        download_mb=1,
        total_mb=2,
        provider_source="ruijie_sta",
        sync_fingerprint="fp-abc",
        created_at=now,
    )
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.flush()


def test_provider_outbox_dedupe(db):
    db.add(
        ProviderOutbox(
            command="PROVISION",
            payload={"subscription_id": 1},
            status="pending",
            dedupe_key="provision:sub:1",
        )
    )
    db.flush()
    db.add(
        ProviderOutbox(
            command="PROVISION",
            payload={"subscription_id": 1},
            status="pending",
            dedupe_key="provision:sub:1",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_v100_traffic_fingerprint_still_unique(db):
    from app.models import TrafficLog

    t1 = TrafficLog(
        mac_address="AA:BB",
        traffic_mb=1.0,
        fingerprint="legacy-fp-1",
        created_at=utcnow().replace(tzinfo=None),
    )
    db.add(t1)
    db.flush()
    t2 = TrafficLog(
        mac_address="AA:BB",
        traffic_mb=2.0,
        fingerprint="legacy-fp-1",
        created_at=utcnow().replace(tzinfo=None),
    )
    db.add(t2)
    with pytest.raises(IntegrityError):
        db.flush()

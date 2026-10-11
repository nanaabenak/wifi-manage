"""Soft subscription alert job: quota thresholds + expiry approaching."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.jobs import base as job_base
from app.jobs.handlers import ALERTS_JOB_NAME
from app.jobs.handlers.alerts import subscription_alerts_handler
from app.jobs.scheduler import default_jobs
from app.models.audit import Notification
from app.models.payment import Payment
from app.models.subscription import Subscription
from app.services.subscription_alerts import scan_and_alert


def _make_sub(
    db,
    customer,
    plan,
    *,
    used_mb: str,
    ends_in_hours: float = 48,
) -> Subscription:
    now = datetime.now(timezone.utc)
    sub = Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        service_type=plan.service_type,
        status="active",
        quota_mb=plan.quota_mb,
        used_mb=Decimal(used_mb),
        max_devices=plan.max_devices,
        provider="ruijie",
        provider_status="active",
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=ends_in_hours),
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    payment = Payment(
        customer_id=customer.id,
        plan_id=plan.id,
        amount=plan.price_amount,
        currency=plan.currency,
        method="manual",
        status="verified",
        confirmed_at=now,
        manual_reference=f"ref-alert-{sub.id}",
        transaction_reference=f"tx-alert-{sub.id}",
        idempotency_key=f"key-alert-{sub.id}",
        subscription_id=sub.id,
    )
    db.add(payment)
    db.flush()
    return sub


def test_quota_warning_at_threshold(db, customer, voucher_plan):
    # 80% of a typical voucher plan quota
    quota = float(voucher_plan.quota_mb)
    _make_sub(db, customer, voucher_plan, used_mb=str(quota * 0.80))
    stats = scan_and_alert(db)
    db.commit()
    assert stats.quota_warnings == 1
    notes = db.query(Notification).filter_by(customer_id=customer.id).all()
    assert any(n.event_type == "quota_warning" for n in notes)

    # Idempotent
    stats2 = scan_and_alert(db)
    assert stats2.quota_warnings == 0
    assert (
        db.query(Notification)
        .filter_by(customer_id=customer.id, event_type="quota_warning")
        .count()
        == 1
    )
    remaining = (
        db.query(Subscription).filter_by(customer_id=customer.id).one()
    )
    assert remaining.status == "active"


def test_quota_escalates_warning_to_critical(db, customer, voucher_plan):
    quota = float(voucher_plan.quota_mb)
    sub = _make_sub(db, customer, voucher_plan, used_mb=str(quota * 0.80))
    scan_and_alert(db)
    db.commit()

    sub.used_mb = Decimal(str(quota * 0.90))
    sub.sync_remaining()
    db.flush()
    stats = scan_and_alert(db)
    db.commit()
    assert stats.quota_critical == 1
    types = {
        n.event_type
        for n in db.query(Notification).filter_by(customer_id=customer.id).all()
    }
    assert "quota_warning" in types
    assert "quota_critical" in types


def test_quota_jump_to_danger_skips_lower_levels(db, customer, voucher_plan):
    quota = float(voucher_plan.quota_mb)
    _make_sub(db, customer, voucher_plan, used_mb=str(quota * 0.96))
    stats = scan_and_alert(db)
    db.commit()
    assert stats.quota_danger == 1
    assert stats.quota_warnings == 0
    notes = db.query(Notification).filter_by(customer_id=customer.id).all()
    assert [n.event_type for n in notes] == ["quota_danger"]


def test_expiry_approaching_within_window(db, customer, voucher_plan, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "EXPIRY_WARNING_HOURS", 24.0)
    _make_sub(db, customer, voucher_plan, used_mb="0", ends_in_hours=12)
    stats = scan_and_alert(db)
    db.commit()
    assert stats.expiry_approaching == 1
    note = (
        db.query(Notification)
        .filter_by(customer_id=customer.id, event_type="expiry_approaching")
        .one()
    )
    assert "hour" in note.body.lower()

    stats2 = scan_and_alert(db)
    assert stats2.expiry_approaching == 0


def test_expiry_approaching_outside_window_silent(db, customer, voucher_plan, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "EXPIRY_WARNING_HOURS", 24.0)
    _make_sub(db, customer, voucher_plan, used_mb="0", ends_in_hours=48)
    stats = scan_and_alert(db)
    assert stats.expiry_approaching == 0
    assert (
        db.query(Notification)
        .filter_by(customer_id=customer.id, event_type="expiry_approaching")
        .count()
        == 0
    )


def test_alerts_job_registered_and_runs(db, customer, voucher_plan):
    names = {j.name for j in default_jobs()}
    assert ALERTS_JOB_NAME in names

    quota = float(voucher_plan.quota_mb)
    _make_sub(db, customer, voucher_plan, used_mb=str(quota * 0.85))
    run = job_base.run_job(db, ALERTS_JOB_NAME, subscription_alerts_handler)
    assert run.status == "succeeded"
    assert run.rows_touched >= 1

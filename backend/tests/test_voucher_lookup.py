"""Public voucher lookup (read-only) + rate limiting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.deps import get_db
from app.core.rate_limit import reset_rate_limits
from app.main import app
from app.models import Base
from app.models.subscription import Subscription, SubscriptionCredential
from app.models.voucher import Voucher
from app.services import voucher_lookup as lookup_service


@pytest.fixture(autouse=True)
def _clear_limits():
    reset_rate_limits()
    yield
    reset_rate_limits()


@pytest.fixture()
def api_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c, TestingSessionLocal
    app.dependency_overrides.clear()


def test_lookup_legacy_voucher_returns_usage_only(db):
    v = Voucher(
        voucher_code="ABCD-EFGH",
        client_name="Legacy Customer",
        amount=20.0,
        quota_gb=10.0,
        used_gb=2.5,
        remaining_gb=7.5,
        usage_percentage=25.0,
        status="active",
        mac_addresses='["AA:BB:CC:DD:EE:01"]',
        notes="secret note",
    )
    db.add(v)
    db.flush()

    result = lookup_service.lookup_voucher_usage(db, code="abcd-efgh")
    assert result is not None
    assert result["status"] == "active"
    assert result["quota_mb"] == pytest.approx(10.0 * 1024)
    assert result["used_mb"] == pytest.approx(2.5 * 1024)
    assert result["remaining_mb"] == pytest.approx(7.5 * 1024)
    assert result["expires_at"] is None
    assert "client_name" not in result
    assert "mac" not in str(result).lower()


def test_lookup_subscription_credential(db, customer, voucher_plan):
    now = datetime.now(timezone.utc)
    sub = Subscription(
        customer_id=customer.id,
        plan_id=voucher_plan.id,
        service_type="voucher",
        status="active",
        quota_mb=voucher_plan.quota_mb,
        used_mb=Decimal("512"),
        max_devices=2,
        provider="ruijie",
        provider_status="active",
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(days=3),
    )
    sub.sync_remaining()
    db.add(sub)
    db.flush()
    db.add(
        SubscriptionCredential(
            subscription_id=sub.id,
            auth_kind="voucher",
            display_code="wxyz-9999",
            provider_code="wxyz-9999",
            secret_encrypted=None,
        )
    )
    db.flush()

    result = lookup_service.lookup_voucher_usage(db, code="WXYZ-9999")
    assert result is not None
    assert result["status"] == "active"
    assert result["quota_mb"] == float(voucher_plan.quota_mb)
    assert result["used_mb"] == 512.0
    assert result["expires_at"] is not None


def test_lookup_missing_is_none(db):
    assert lookup_service.lookup_voucher_usage(db, code="no-such-code") is None
    assert lookup_service.lookup_voucher_usage(db, code="  ") is None


def test_lookup_api_valid_and_generic_404(api_client):
    client, SessionLocal = api_client
    db = SessionLocal()
    try:
        db.add(
            Voucher(
                voucher_code="look-up01",
                client_name="Hidden",
                amount=5.0,
                quota_gb=1.0,
                used_gb=0.1,
                remaining_gb=0.9,
                usage_percentage=10.0,
                status="active",
            )
        )
        db.commit()
    finally:
        db.close()

    ok = client.get("/api/v1/vouchers/lookup", params={"code": "look-up01"})
    assert ok.status_code == 200
    body = ok.json()
    assert set(body.keys()) == {
        "quota_mb",
        "used_mb",
        "remaining_mb",
        "expires_at",
        "status",
    }
    assert "Hidden" not in str(body)

    missing = client.get("/api/v1/vouchers/lookup", params={"code": "zzzz-zzzz"})
    assert missing.status_code == 404
    detail = missing.json()["detail"]
    assert detail["code"] == "not_found"
    assert detail["message"] == "Voucher not found"


def test_instructions_api_exposes_number_from_config(api_client, monkeypatch):
    client, _ = api_client
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_NUMBER", "0555123456")
    monkeypatch.setattr(settings, "MANUAL_PAYMENT_PROVIDER", "MTN Mobile Money")
    r = client.get("/api/v1/payments/manual/instructions")
    assert r.status_code == 200
    body = r.json()
    assert body["payment_number"] == "0555123456"
    assert body["payment_provider"] == "MTN Mobile Money"
    assert body["delivery_sla_hours"] == 24


def test_lookup_rate_limited(api_client, monkeypatch):
    client, _ = api_client
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "VOUCHER_LOOKUP_ATTEMPTS", 3)
    monkeypatch.setattr(settings, "VOUCHER_LOOKUP_WINDOW_SECONDS", 60)
    reset_rate_limits()

    for _ in range(3):
        r = client.get("/api/v1/vouchers/lookup", params={"code": "nope-0001"})
        assert r.status_code == 404

    limited = client.get("/api/v1/vouchers/lookup", params={"code": "nope-0002"})
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "rate_limited"

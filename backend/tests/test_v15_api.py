"""API integration tests for V1.5 FastAPI foundation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.deps import get_db
from app.core.security import hash_password
from app.db.init_db import init_db
from app.main import app
from app.models import AdminUser, Base
from datetime import datetime, timezone


@pytest.fixture()
def client():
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

    db = TestingSessionLocal()
    db.add(
        AdminUser(
            username="admin",
            password_hash=hash_password("admin123"),
            role="admin",
            must_change_password=False,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
    )
    db.commit()
    db.close()

    def _override():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _admin_headers(client: TestClient) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _customer_headers(client: TestClient, email: str = "buyer@example.com") -> dict:
    r = client.post(
        "/api/v1/customers/register",
        json={
            "email": email,
            "password": "secret123",
            "full_name": "Buyer",
        },
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "healthy"
    assert body["v100_compatible"] is True


def test_admin_login_v100(client: TestClient):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200
    assert r.json()["role"] == "admin"
    assert "access_token" in r.json()


def test_customer_cannot_hit_vouchers(client: TestClient):
    headers = _customer_headers(client)
    r = client.get("/api/v1/vouchers", headers=headers)
    assert r.status_code == 403


def test_admin_can_hit_vouchers(client: TestClient):
    headers = _admin_headers(client)
    r = client.get("/api/v1/vouchers", headers=headers)
    assert r.status_code == 200


def test_plan_and_manual_payment_pipeline(client: TestClient):
    admin = _admin_headers(client)
    # create plan
    r = client.post(
        "/api/v1/admin/plans",
        headers=admin,
        json={
            "code": "V10",
            "name": "10GB",
            "service_type": "voucher",
            "price_amount": "20.00",
            "quota_mb": 10240,
            "validity_hours": 720,
            "is_published": True,
            "ruijie_binding": {"ruijie_group_id": "g1", "ruijie_user_group_id": "ug1"},
        },
    )
    assert r.status_code == 200, r.text
    plan_id = r.json()["id"]

    # public plans
    r = client.get("/api/v1/plans")
    assert r.status_code == 200
    assert any(p["id"] == plan_id for p in r.json())

    cust = _customer_headers(client)
    r = client.post(
        "/api/v1/payments/manual",
        headers=cust,
        json={"plan_id": plan_id, "manual_reference": "BANK-1", "idempotency_key": "k1"},
    )
    assert r.status_code == 200, r.text
    payment_id = r.json()["id"]
    assert r.json()["status"] == "pending"

    # idempotent
    r2 = client.post(
        "/api/v1/payments/manual",
        headers=cust,
        json={"plan_id": plan_id, "manual_reference": "BANK-1", "idempotency_key": "k1"},
    )
    assert r2.json()["id"] == payment_id

    # approve
    r = client.post(
        f"/api/v1/admin/payments/{payment_id}/approve",
        headers=admin,
        json={"review_note": "ok"},
    )
    assert r.status_code == 200, r.text
    sub = r.json()
    assert sub["status"] == "pending_provision"
    assert sub["provisioning_state"] == "PENDING"
    assert sub["credentials"]["display_code"]

    # Ruijie disabled: no credential to reveal, and no activation shortcut
    r = client.get(f"/api/v1/subscriptions/{sub['id']}/credential", headers=cust)
    assert r.status_code == 409
    r = client.post(
        f"/api/v1/admin/subscriptions/{sub['id']}/activate", headers=admin
    )
    assert r.status_code == 409

    # another customer cannot read this subscription's credential
    other = _customer_headers(client, email="other@example.com")
    r = client.get(f"/api/v1/subscriptions/{sub['id']}/credential", headers=other)
    assert r.status_code == 403

    # second approve idempotent-ish (already confirmed)
    r = client.post(
        f"/api/v1/admin/payments/{payment_id}/approve",
        headers=admin,
        json={},
    )
    assert r.status_code == 200
    assert r.json()["id"] == sub["id"]

    # accounting obligation
    r = client.get("/api/v1/admin/accounting/dashboard", headers=admin)
    assert r.status_code == 200
    assert r.json()["outstanding_payable"] == 20.0

    # devices limit
    sid = sub["id"]
    r = client.post(
        f"/api/v1/devices/subscription/{sid}",
        headers=cust,
        json={"mac": "AA:BB:CC:DD:EE:01"},
    )
    assert r.status_code == 200
    r = client.post(
        f"/api/v1/devices/subscription/{sid}",
        headers=cust,
        json={"mac": "AA:BB:CC:DD:EE:02"},
    )
    assert r.status_code == 200
    r = client.post(
        f"/api/v1/devices/subscription/{sid}",
        headers=cust,
        json={"mac": "AA:BB:CC:DD:EE:03"},
    )
    assert r.status_code == 409
    # The refusal names the occupied slots so the customer can free one.
    occupied = r.json()["detail"]["data"]["active_devices"]
    assert {d["mac_display"] for d in occupied} == {
        "AA:BB:CC:DD:EE:01",
        "AA:BB:CC:DD:EE:02",
    }

    # release one slot, then the third device fits
    r = client.post(
        f"/api/v1/devices/subscription/{sid}/{occupied[0]['id']}/release",
        headers=cust,
    )
    assert r.status_code == 200, r.text
    assert r.json()["slot_released"] is True
    assert r.json()["network_disconnected"] is False
    r = client.post(
        f"/api/v1/devices/subscription/{sid}",
        headers=cust,
        json={"mac": "AA:BB:CC:DD:EE:03"},
    )
    assert r.status_code == 200

    # disconnect request (no kick)
    device_id = client.get(f"/api/v1/devices/subscription/{sid}", headers=cust).json()[0]["id"]
    r = client.post(
        f"/api/v1/devices/subscription/{sid}/{device_id}/disconnect",
        headers=cust,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "disconnect_requested"

    # usage summary honest
    r = client.get(f"/api/v1/usage/subscription/{sid}/summary", headers=cust)
    assert r.status_code == 200
    assert r.json()["live_sync_enabled"] is False

    # per-device usage breakdown
    r = client.get(f"/api/v1/usage/subscription/{sid}/breakdown", headers=cust)
    assert r.status_code == 200
    body = r.json()
    assert body["total_mb"] == 0.0
    assert len(body["devices"]) == 3  # two slots plus the released device

    # notifications
    r = client.get("/api/v1/notifications", headers=cust)
    assert r.status_code == 200
    assert len(r.json()) >= 1

    # paystack disabled
    r = client.post(
        "/api/v1/payments/paystack/initialize",
        headers=cust,
        json={"plan_id": plan_id},
    )
    assert r.status_code == 503


def test_enforcement_endpoints(client: TestClient):
    admin = _admin_headers(client)
    cust = _customer_headers(client, email="cutoff@example.com")
    r = client.post(
        "/api/v1/admin/plans",
        headers=admin,
        json={
            "code": "V5",
            "name": "5G",
            "service_type": "voucher",
            "price_amount": "10.00",
            "quota_mb": 5120,
            "validity_hours": 24,
            "is_published": True,
        },
    )
    plan_id = r.json()["id"]
    r = client.post(
        "/api/v1/payments/manual",
        headers=cust,
        json={"plan_id": plan_id, "manual_reference": "MOMO-CUT"},
    )
    payment_id = r.json()["id"]
    sid = client.post(
        f"/api/v1/admin/payments/{payment_id}/approve", headers=admin, json={}
    ).json()["id"]

    r = client.get(f"/api/v1/subscriptions/{sid}/access", headers=cust)
    assert r.status_code == 200
    body = r.json()
    assert body["is_usable"] is False  # never provisioned: Ruijie is disabled
    assert body["client_disconnect_supported"] is False
    assert body["network_revocation_supported"] is False

    # Admin cutoff runs the same enforcement path as the scanner.
    r = client.post(f"/api/v1/admin/subscriptions/{sid}/force-expire", headers=admin)
    assert r.status_code == 200
    assert r.json()["status"] == "expired"

    r = client.get(f"/api/v1/subscriptions/{sid}/access", headers=cust)
    body = r.json()
    assert body["status"] == "expired"
    assert body["can_renew"] is True
    assert body["renew_plan_id"] == plan_id

    # Enforcing again changes nothing.
    r = client.post(f"/api/v1/admin/subscriptions/{sid}/enforce", headers=admin)
    assert r.status_code == 200
    assert r.json()["changed"] is False

    # Restoration refuses while provisioning never succeeded.
    r = client.post(f"/api/v1/admin/subscriptions/{sid}/restore", headers=admin)
    assert r.status_code == 200
    assert r.json()["restored"] is False
    assert r.json()["verification"] == "not_provisioned"

    # A cut-off subscription accepts no new devices.
    r = client.post(
        f"/api/v1/devices/subscription/{sid}",
        headers=cust,
        json={"mac": "AA:BB:CC:DD:EE:09"},
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "subscription_inactive"

    r = client.get(f"/api/v1/subscriptions/{sid}/access", headers=_customer_headers(
        client, email="nosy@example.com"
    ))
    assert r.status_code == 403


def test_admin_job_endpoints(client: TestClient):
    admin = _admin_headers(client)
    cust = _customer_headers(client, email="jobs@example.com")

    r = client.get("/api/v1/admin/jobs", headers=cust)
    assert r.status_code == 403

    r = client.get("/api/v1/admin/jobs", headers=admin)
    assert r.status_code == 200
    assert r.json()[0]["job_name"] == "ruijie_sta_sync"
    assert r.json()[0]["last_attempt_at"] is None

    # Manual trigger works without a browser session driving it, and records
    # why it did nothing while the Ruijie lab is blocked.
    r = client.post("/api/v1/admin/jobs/ruijie_sta_sync/run", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "succeeded"
    assert "RUIJIE_LIVE_STA_SYNC" in body["meta"]["skipped_reason"]

    r = client.post("/api/v1/admin/jobs/does-not-exist/run", headers=admin)
    assert r.status_code == 404

    r = client.get("/api/v1/admin/jobs/runs", headers=admin)
    assert len(r.json()) == 1

    r = client.get("/api/v1/admin/traffic/unattributed", headers=admin)
    assert r.json() == []

    r = client.get("/api/v1/admin/jobs/config", headers=admin)
    assert r.json()["traffic_unit_verified"] is False
    assert r.json()["worker_enabled"] is False


def test_accounting_payout_fifo(client: TestClient):
    admin = _admin_headers(client)
    r = client.post(
        "/api/v1/admin/plans",
        headers=admin,
        json={
            "code": "V20",
            "name": "20G",
            "service_type": "voucher",
            "price_amount": "20.00",
            "quota_mb": 20480,
            "validity_hours": 720,
            "is_published": True,
        },
    )
    plan_id = r.json()["id"]

    for i, email in enumerate(("a@ex.com", "b@ex.com", "c@ex.com")):
        cust = _customer_headers(client, email=email)
        r = client.post(
            "/api/v1/payments/manual",
            headers=cust,
            json={
                "plan_id": plan_id,
                "manual_reference": f"R{i}",
                "idempotency_key": f"fifo-{i}",
            },
        )
        pid = r.json()["id"]
        client.post(f"/api/v1/admin/payments/{pid}/approve", headers=admin, json={})

    r = client.post(
        "/api/v1/admin/accounting/payouts",
        headers=admin,
        json={"amount": "40.00", "method_note": "bank"},
    )
    assert r.status_code == 200, r.text
    dash = client.get("/api/v1/admin/accounting/dashboard", headers=admin).json()
    assert dash["outstanding_payable"] == 20.0


def test_paystack_webhook_disabled_when_flag_off(client: TestClient):
    """PAYSTACK_ENABLED=false (default in tests) → webhook refuses."""
    r = client.post("/api/v1/webhooks/paystack", content=b"{}")
    assert r.status_code == 503

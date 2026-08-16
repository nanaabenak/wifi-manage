"""Authentication & authorization tests (V1.5 accounts, V1.00 admin preserved)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.deps import get_db
from app.core.rate_limit import reset_rate_limits
from app.core.security import hash_password
from app.main import app
from app.models import AdminUser, AuthSession, Base, PasswordResetToken


@pytest.fixture()
def sessionmaker_and_client():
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
    reset_rate_limits()
    with TestClient(app) as c:
        yield TestingSessionLocal, c
    app.dependency_overrides.clear()
    reset_rate_limits()


@pytest.fixture()
def client(sessionmaker_and_client):
    return sessionmaker_and_client[1]


@pytest.fixture()
def db_factory(sessionmaker_and_client):
    return sessionmaker_and_client[0]


def _register(client: TestClient, email="user@example.com", password="secret123"):
    return client.post(
        "/api/v1/customers/register",
        json={"email": email, "password": password, "full_name": "User"},
    )


def _login(client: TestClient, email="user@example.com", password="secret123"):
    return client.post(
        "/api/v1/customers/login", json={"email": email, "password": password}
    )


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _admin_token(client: TestClient) -> str:
    r = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "admin123"}
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


# --- registration ---------------------------------------------------------


def test_register_returns_token_and_hashes_password(client, db_factory):
    r = _register(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "customer"
    assert body["access_token"]
    assert "password" not in body and "password_hash" not in body

    db = db_factory()
    from app.models import Customer

    stored = db.query(Customer).filter(Customer.email == "user@example.com").first()
    assert stored.password_hash != "secret123"
    assert stored.password_hash.startswith("$2")
    db.close()


def test_register_duplicate_email_conflicts(client):
    assert _register(client).status_code == 200
    r = _register(client)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "email_taken"


def test_register_rejects_short_password(client):
    r = client.post(
        "/api/v1/customers/register",
        json={"email": "short@example.com", "password": "123", "full_name": "S"},
    )
    assert r.status_code == 422


# --- login / invalid credentials -----------------------------------------


def test_login_success_creates_session(client, db_factory):
    _register(client)
    r = _login(client)
    assert r.status_code == 200
    token = r.json()["access_token"]

    me = client.get("/api/v1/customers/me", headers=_bearer(token))
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"

    db = db_factory()
    assert db.query(AuthSession).filter(AuthSession.actor_type == "customer").count() >= 1
    db.close()


def test_login_wrong_password_rejected(client):
    _register(client)
    r = _login(client, password="wrongpass1")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "auth_failed"


def test_login_unknown_email_rejected(client):
    r = _login(client, email="ghost@example.com")
    assert r.status_code == 401


def test_disabled_account_cannot_login_or_use_token(client):
    reg = _register(client)
    token = reg.json()["access_token"]
    admin = _admin_token(client)
    customer_id = reg.json()["customer_id"]

    r = client.patch(
        f"/api/v1/admin/customers/{customer_id}",
        headers=_bearer(admin),
        json={"status": "disabled"},
    )
    assert r.status_code == 200

    assert client.get("/api/v1/customers/me", headers=_bearer(token)).status_code == 403
    assert _login(client).status_code == 403


# --- logout ---------------------------------------------------------------


def test_logout_revokes_current_token(client):
    token = _register(client).json()["access_token"]
    assert client.get("/api/v1/customers/me", headers=_bearer(token)).status_code == 200

    r = client.post("/api/v1/customers/logout", headers=_bearer(token), json={})
    assert r.status_code == 200
    assert r.json()["sessions_revoked"] == 1

    after = client.get("/api/v1/customers/me", headers=_bearer(token))
    assert after.status_code == 401


def test_logout_all_revokes_every_session(client):
    _register(client)
    t1 = _login(client).json()["access_token"]
    t2 = _login(client).json()["access_token"]

    r = client.post(
        "/api/v1/customers/logout", headers=_bearer(t2), json={"all_sessions": True}
    )
    assert r.status_code == 200
    assert r.json()["sessions_revoked"] >= 2

    assert client.get("/api/v1/customers/me", headers=_bearer(t1)).status_code == 401
    assert client.get("/api/v1/customers/me", headers=_bearer(t2)).status_code == 401


def test_admin_logout_revokes_admin_token(client):
    token = _admin_token(client)
    assert client.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 200

    r = client.post("/api/v1/auth/logout", headers=_bearer(token), json={})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 401


# --- password reset -------------------------------------------------------


def test_password_reset_full_flow(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    _register(client)
    old_token = _login(client).json()["access_token"]

    r = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert r.status_code == 200
    reset_token = r.json()["reset_token"]
    assert reset_token

    r = client.post(
        "/api/v1/customers/password-reset/confirm",
        json={"token": reset_token, "new_password": "brandnew123"},
    )
    assert r.status_code == 200

    # old sessions revoked, old password dead, new password works
    assert client.get("/api/v1/customers/me", headers=_bearer(old_token)).status_code == 401
    assert _login(client, password="secret123").status_code == 401
    assert _login(client, password="brandnew123").status_code == 200


def test_password_reset_token_is_single_use(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    _register(client)
    token = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "user@example.com"},
    ).json()["reset_token"]

    assert (
        client.post(
            "/api/v1/customers/password-reset/confirm",
            json={"token": token, "new_password": "brandnew123"},
        ).status_code
        == 200
    )
    second = client.post(
        "/api/v1/customers/password-reset/confirm",
        json={"token": token, "new_password": "another12345"},
    )
    assert second.status_code == 400
    assert second.json()["detail"]["code"] == "invalid_token"


def test_password_reset_unknown_email_does_not_leak(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    r = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "nobody@example.com"},
    )
    assert r.status_code == 200
    assert r.json()["reset_token"] is None


def test_password_reset_token_hidden_outside_development(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    _register(client)
    r = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert r.status_code == 200
    assert r.json()["reset_token"] is None


def test_password_reset_rejects_invalid_token(client):
    r = client.post(
        "/api/v1/customers/password-reset/confirm",
        json={"token": "not-a-real-token", "new_password": "brandnew123"},
    )
    assert r.status_code == 400


def test_password_reset_rejects_expired_token(client, db_factory, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    _register(client)
    raw = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "user@example.com"},
    ).json()["reset_token"]

    db = db_factory()
    record = db.query(PasswordResetToken).first()
    record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    db.close()

    r = client.post(
        "/api/v1/customers/password-reset/confirm",
        json={"token": raw, "new_password": "brandnew123"},
    )
    assert r.status_code == 400


def test_change_password_revokes_customer_sessions(client):
    token = _register(client).json()["access_token"]
    r = client.post(
        "/api/v1/customers/me/password",
        headers=_bearer(token),
        json={"current_password": "secret123", "new_password": "changed12345"},
    )
    assert r.status_code == 200
    assert client.get("/api/v1/customers/me", headers=_bearer(token)).status_code == 401
    assert _login(client, password="changed12345").status_code == 200


# --- unauthorized / role isolation ---------------------------------------


def test_missing_token_rejected(client):
    assert client.get("/api/v1/customers/me").status_code == 401
    assert client.get("/api/v1/vouchers").status_code == 401


def test_garbage_token_rejected(client):
    assert (
        client.get("/api/v1/customers/me", headers=_bearer("not.a.jwt")).status_code
        == 401
    )


def test_customer_token_blocked_from_admin_apis(client):
    token = _register(client).json()["access_token"]
    for path in (
        "/api/v1/vouchers",
        "/api/v1/admin/customers",
        "/api/v1/admin/plans",
        "/api/v1/admin/accounting/dashboard",
        "/api/v1/admin/audit",
        "/api/v1/auth/me",
    ):
        r = client.get(path, headers=_bearer(token))
        assert r.status_code == 403, f"{path} returned {r.status_code}"


def test_admin_token_blocked_from_customer_apis(client):
    token = _admin_token(client)
    for path in ("/api/v1/customers/me", "/api/v1/notifications", "/api/v1/payments/me"):
        r = client.get(path, headers=_bearer(token))
        assert r.status_code == 403, f"{path} returned {r.status_code}"


def test_admin_keeps_v100_access(client):
    token = _admin_token(client)
    assert client.get("/api/v1/vouchers", headers=_bearer(token)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 200


def test_admin_change_password_keeps_caller_session(client):
    token = _admin_token(client)
    other = _admin_token(client)

    r = client.post(
        "/api/v1/auth/change-password",
        headers=_bearer(other),
        json={"current_password": "admin123", "new_password": "newadmin123"},
    )
    assert r.status_code == 200
    # caller stays authenticated; the other session is revoked
    assert client.get("/api/v1/auth/me", headers=_bearer(other)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_bearer(token)).status_code == 401


# --- rate limiting --------------------------------------------------------


def test_login_rate_limited(client, monkeypatch):
    _register(client)
    monkeypatch.setattr(settings, "AUTH_LOGIN_ATTEMPTS", 3)
    reset_rate_limits()

    codes = [_login(client, password="wrongpass1").status_code for _ in range(3)]
    assert codes == [401, 401, 401]

    limited = _login(client)
    assert limited.status_code == 429
    assert limited.json()["detail"]["code"] == "rate_limited"


def test_password_reset_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PASSWORD_RESET_ATTEMPTS", 2)
    reset_rate_limits()
    for _ in range(2):
        assert (
            client.post(
                "/api/v1/customers/password-reset/request",
                json={"email": "user@example.com"},
            ).status_code
            == 200
        )
    r = client.post(
        "/api/v1/customers/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert r.status_code == 429


def test_rate_limit_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", False)
    monkeypatch.setattr(settings, "AUTH_LOGIN_ATTEMPTS", 1)
    reset_rate_limits()
    _register(client)
    for _ in range(4):
        assert _login(client).status_code == 200


# --- audit ----------------------------------------------------------------


def test_auth_events_are_audited(client):
    token = _register(client).json()["access_token"]
    client.post("/api/v1/customers/logout", headers=_bearer(token), json={})
    admin = _admin_token(client)

    events = client.get("/api/v1/admin/audit", headers=_bearer(admin)).json()
    actions = {e["action"] for e in events}
    assert "customer.register" in actions
    assert "auth.logout" in actions
    assert "auth.login" in actions


def test_sessions_endpoint_lists_own_sessions_only(client):
    token = _register(client).json()["access_token"]
    r = client.get("/api/v1/customers/me/sessions", headers=_bearer(token))
    assert r.status_code == 200
    assert all(s["actor_type"] == "customer" for s in r.json())

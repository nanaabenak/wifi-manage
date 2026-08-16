"""Shared fixtures for DB tests (SQLite by default; set TEST_DATABASE_URL for Postgres)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.security import hash_password
from app.models import (
    AdminUser,
    Base,
    Customer,
    Plan,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture(scope="session")
def database_url() -> str:
    return os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")


@pytest.fixture()
def engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    eng = create_engine(database_url, connect_args=connect_args, future=True)

    if database_url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _fk(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    if not database_url.startswith("sqlite"):
        # Isolate: drop/recreate public schema for integration runs
        from sqlalchemy import text

        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))

    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()


@pytest.fixture()
def db(engine):
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = Session()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


@pytest.fixture()
def admin(db) -> AdminUser:
    user = AdminUser(
        username="admin",
        password_hash=hash_password("admin123"),
        role="admin",
        must_change_password=False,
        created_at=utcnow().replace(tzinfo=None),
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture()
def customer(db) -> Customer:
    c = Customer(
        email="user@example.com",
        phone="+233111111111",
        password_hash=hash_password("secret"),
        full_name="Test User",
        status="active",
    )
    db.add(c)
    db.flush()
    return c


@pytest.fixture()
def voucher_plan(db) -> Plan:
    plan = Plan(
        code="VOUCH-10GB",
        name="10GB Voucher",
        service_type="voucher",
        price_amount=Decimal("20.00"),
        currency="GHS",
        quota_mb=10 * 1024,
        validity_hours=24 * 30,
        max_devices=2,
        is_published=True,
        is_active=True,
    )
    db.add(plan)
    db.flush()
    return plan


@pytest.fixture()
def account_plan(db) -> Plan:
    plan = Plan(
        code="ACCT-UNLIMITED",
        name="Unlimited Monthly",
        service_type="account",
        price_amount=Decimal("100.00"),
        currency="GHS",
        quota_mb=None,
        validity_hours=24 * 30,
        max_devices=2,
        is_published=True,
        is_active=True,
    )
    db.add(plan)
    db.flush()
    return plan

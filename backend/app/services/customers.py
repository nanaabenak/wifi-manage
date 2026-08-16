"""Customer identity service."""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.core.security import hash_password, verify_password
from app.models.customer import Customer
from app.services.audit import record_audit
from app.services.notifications import create_notification


def register_customer(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str = "",
    phone: Optional[str] = None,
) -> Customer:
    email_n = email.strip().lower()
    if db.query(Customer).filter(Customer.email == email_n).first():
        raise ServiceError("Email already registered", code="email_taken", status_code=409)
    if phone and db.query(Customer).filter(Customer.phone == phone).first():
        raise ServiceError("Phone already registered", code="phone_taken", status_code=409)

    customer = Customer(
        email=email_n,
        phone=phone,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        status="active",
    )
    db.add(customer)
    db.flush()
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="customer.register",
        entity_type="customer",
        entity_id=customer.id,
    )
    create_notification(
        db,
        customer_id=customer.id,
        title="Welcome to NetManager",
        body="Your account is ready. Browse plans to get started.",
        event_type="registration",
    )
    return customer


def authenticate_customer(db: Session, *, email: str, password: str) -> Customer:
    email_n = email.strip().lower()
    customer = db.query(Customer).filter(Customer.email == email_n).first()
    if not customer or not verify_password(password, customer.password_hash):
        raise ServiceError("Invalid email or password", code="auth_failed", status_code=401)
    if customer.status != "active":
        raise ServiceError("Account is disabled", code="disabled", status_code=403)
    return customer


def update_profile(
    db: Session,
    customer: Customer,
    *,
    full_name: Optional[str] = None,
    phone: Optional[str] = None,
) -> Customer:
    if full_name is not None:
        customer.full_name = full_name.strip()
    if phone is not None:
        if phone:
            other = (
                db.query(Customer)
                .filter(Customer.phone == phone, Customer.id != customer.id)
                .first()
            )
            if other:
                raise ServiceError("Phone already in use", code="phone_taken", status_code=409)
        customer.phone = phone or None
    db.flush()
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="customer.profile_update",
        entity_type="customer",
        entity_id=customer.id,
    )
    return customer


def change_password(
    db: Session, customer: Customer, *, current_password: str, new_password: str
) -> None:
    if not verify_password(current_password, customer.password_hash):
        raise ServiceError("Current password is incorrect", code="bad_password", status_code=400)
    customer.password_hash = hash_password(new_password)
    db.flush()
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="customer.password_change",
        entity_type="customer",
        entity_id=customer.id,
    )


def list_customers(
    db: Session, *, q: Optional[str] = None, status: Optional[str] = None
) -> list[Customer]:
    query = db.query(Customer)
    if status:
        query = query.filter(Customer.status == status)
    if q:
        like = f"%{q}%"
        query = query.filter(
            (Customer.email.ilike(like))
            | (Customer.full_name.ilike(like))
            | (Customer.phone.ilike(like))
        )
    return query.order_by(Customer.created_at.desc()).all()


def set_customer_status(
    db: Session, *, customer_id: int, status: str, admin_id: int
) -> Customer:
    if status not in ("active", "disabled"):
        raise ServiceError("Invalid status", code="invalid_status")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise ServiceError("Customer not found", code="not_found", status_code=404)
    customer.status = status
    db.flush()
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action=f"customer.{status}",
        entity_type="customer",
        entity_id=customer.id,
    )
    return customer

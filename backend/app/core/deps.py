from typing import Generator, Union

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import forbidden, unauthorized
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.admin import AdminUser
from app.models.customer import Customer

security_scheme = HTTPBearer()


def get_db() -> Generator:
    """Yield a database session, ensuring it's closed after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _payload(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> dict:
    token = credentials.credentials
    payload = decode_access_token(token)
    if payload is None:
        raise unauthorized("Invalid or expired token")

    # Tokens minted before session tracking (V1.00) carry no jti and stay valid.
    jti = payload.get("jti")
    if jti:
        from app.services.auth import session_is_revoked

        if session_is_revoked(db, jti):
            raise unauthorized("Session has been logged out")
    return payload


def get_token_payload(payload: dict = Depends(_payload)) -> dict:
    return payload


def get_current_user(
    payload: dict = Depends(_payload),
    db: Session = Depends(get_db),
) -> AdminUser:
    """
    V1.00-compatible admin dependency.
    Tokens without role (legacy) or role=admin resolve to AdminUser.
    """
    role = payload.get("role") or "admin"
    if role != "admin":
        raise forbidden("Admin access required")

    username: str | None = payload.get("sub")
    if not username:
        raise unauthorized("Invalid token payload")

    user = db.query(AdminUser).filter(AdminUser.username == username).first()
    if user is None:
        raise unauthorized("User not found")
    return user


def get_current_admin(
    user: AdminUser = Depends(get_current_user),
) -> AdminUser:
    return user


def get_current_customer(
    payload: dict = Depends(_payload),
    db: Session = Depends(get_db),
) -> Customer:
    if payload.get("role") != "customer":
        raise forbidden("Customer access required")

    uid = payload.get("uid")
    email = payload.get("sub")
    q = db.query(Customer)
    customer = None
    if uid is not None:
        customer = q.filter(Customer.id == int(uid)).first()
    elif email:
        customer = q.filter(Customer.email == email).first()

    if customer is None:
        raise unauthorized("Customer not found")
    if customer.status != "active":
        raise forbidden("Customer account is disabled")
    return customer


def get_optional_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
    db: Session = Depends(get_db),
) -> Union[AdminUser, Customer, None]:
    if credentials is None:
        return None
    payload = decode_access_token(credentials.credentials)
    if not payload:
        return None
    role = payload.get("role") or "admin"
    if role == "customer":
        uid = payload.get("uid")
        if uid is None:
            return None
        return db.query(Customer).filter(Customer.id == int(uid)).first()
    username = payload.get("sub")
    if not username:
        return None
    return db.query(AdminUser).filter(AdminUser.username == username).first()

"""Session issuance/revocation and customer password reset."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ServiceError
from app.core.security import (
    create_session_token,
    generate_reset_token,
    hash_password,
    hash_token,
)
from app.models.auth import AuthSession, PasswordResetToken
from app.models.customer import Customer
from app.services.audit import record_audit


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; normalize before comparing."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def issue_session(
    db: Session,
    *,
    actor_type: str,
    actor_id: int,
    claims: dict,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> str:
    token, jti, expires_at = create_session_token(claims)
    db.add(
        AuthSession(
            jti=jti,
            actor_type=actor_type,
            actor_id=actor_id,
            issued_at=_utcnow(),
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    db.flush()
    return token


def session_is_revoked(db: Session, jti: str) -> bool:
    session = db.query(AuthSession).filter(AuthSession.jti == jti).first()
    if session is None:
        # Unknown jti means the session record is gone — treat as revoked.
        return True
    return session.revoked_at is not None


def revoke_session(db: Session, *, jti: str) -> bool:
    session = db.query(AuthSession).filter(AuthSession.jti == jti).first()
    if session is None or session.revoked_at is not None:
        return False
    session.revoked_at = _utcnow()
    db.flush()
    return True


def revoke_all_sessions(db: Session, *, actor_type: str, actor_id: int) -> int:
    sessions = (
        db.query(AuthSession)
        .filter(
            AuthSession.actor_type == actor_type,
            AuthSession.actor_id == actor_id,
            AuthSession.revoked_at.is_(None),
        )
        .all()
    )
    now = _utcnow()
    for s in sessions:
        s.revoked_at = now
    db.flush()
    return len(sessions)


def logout(
    db: Session,
    *,
    jti: Optional[str],
    actor_type: str,
    actor_id: int,
    all_sessions: bool = False,
) -> int:
    if all_sessions:
        count = revoke_all_sessions(db, actor_type=actor_type, actor_id=actor_id)
    else:
        count = 1 if (jti and revoke_session(db, jti=jti)) else 0

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="auth.logout",
        entity_type=actor_type,
        entity_id=actor_id,
        data={"sessions_revoked": count, "all": all_sessions},
    )
    return count


def list_sessions(db: Session, *, actor_type: str, actor_id: int) -> list[AuthSession]:
    return (
        db.query(AuthSession)
        .filter(
            AuthSession.actor_type == actor_type,
            AuthSession.actor_id == actor_id,
        )
        .order_by(AuthSession.issued_at.desc())
        .all()
    )


def request_password_reset(db: Session, *, email: str) -> Optional[str]:
    """
    Returns the raw token when the customer exists, else None.
    Callers must not reveal existence to the client.
    """
    email_n = email.strip().lower()
    customer = db.query(Customer).filter(Customer.email == email_n).first()
    if not customer:
        record_audit(
            db,
            actor_type="system",
            action="auth.password_reset_requested_unknown_email",
            entity_type="customer",
        )
        return None

    # Invalidate outstanding tokens so only the newest works.
    for old in (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.customer_id == customer.id,
            PasswordResetToken.used_at.is_(None),
        )
        .all()
    ):
        old.used_at = _utcnow()

    raw = generate_reset_token()
    db.add(
        PasswordResetToken(
            customer_id=customer.id,
            token_hash=hash_token(raw),
            expires_at=_utcnow()
            + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_MINUTES),
            created_at=_utcnow(),
        )
    )
    db.flush()
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="auth.password_reset_requested",
        entity_type="customer",
        entity_id=customer.id,
    )
    return raw


def reset_password(db: Session, *, token: str, new_password: str) -> Customer:
    if len(new_password) < settings.PASSWORD_MIN_LENGTH:
        raise ServiceError(
            f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters",
            code="weak_password",
        )

    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == hash_token(token))
        .first()
    )
    if record is None or record.used_at is not None:
        raise ServiceError(
            "Invalid or expired reset token", code="invalid_token", status_code=400
        )
    if _aware(record.expires_at) < _utcnow():
        raise ServiceError(
            "Invalid or expired reset token", code="invalid_token", status_code=400
        )

    customer = db.query(Customer).filter(Customer.id == record.customer_id).first()
    if customer is None:
        raise ServiceError("Customer not found", code="not_found", status_code=404)

    customer.password_hash = hash_password(new_password)
    record.used_at = _utcnow()
    db.flush()

    revoked = revoke_all_sessions(db, actor_type="customer", actor_id=customer.id)
    record_audit(
        db,
        actor_type="customer",
        actor_id=customer.id,
        action="auth.password_reset_completed",
        entity_type="customer",
        entity_id=customer.id,
        data={"sessions_revoked": revoked},
    )
    return customer

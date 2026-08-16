"""Subscription lifecycle helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.crypto import decrypt_secret
from app.core.errors import ServiceError
from app.models.subscription import Subscription
from app.services.audit import record_audit
from app.services.provisioning import (
    ProvisioningState,
    provision_subscription,
    provisioning_state,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def list_for_customer(db: Session, customer_id: int) -> list[Subscription]:
    return (
        db.query(Subscription)
        .filter(Subscription.customer_id == customer_id)
        .order_by(Subscription.created_at.desc())
        .all()
    )


def get_subscription(db: Session, subscription_id: int) -> Subscription:
    sub = db.query(Subscription).filter(Subscription.id == subscription_id).first()
    if not sub:
        raise ServiceError("Subscription not found", code="not_found", status_code=404)
    return sub


def get_active_for_customer(db: Session, customer_id: int) -> Optional[Subscription]:
    return (
        db.query(Subscription)
        .filter(
            Subscription.customer_id == customer_id,
            Subscription.status.in_(("active", "pending_provision")),
        )
        .order_by(Subscription.created_at.desc())
        .first()
    )


def list_subscriptions(
    db: Session,
    *,
    status: Optional[str] = None,
    customer_id: Optional[int] = None,
) -> list[Subscription]:
    q = db.query(Subscription)
    if status:
        q = q.filter(Subscription.status == status)
    if customer_id is not None:
        q = q.filter(Subscription.customer_id == customer_id)
    return q.order_by(Subscription.created_at.desc()).all()


def activate_for_display(db: Session, subscription: Subscription) -> Subscription:
    """
    Start the NetManager clock for a subscription the provider already
    confirmed. Refuses anything else: access must exist before it is sold as
    active.
    """
    if provisioning_state(subscription) != ProvisioningState.ACTIVE.value:
        raise ServiceError(
            "Subscription cannot be activated before provisioning succeeds "
            f"(provisioning state: {provisioning_state(subscription)})",
            code="not_provisioned",
            status_code=409,
        )

    from app.models.plan import Plan

    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    now = _utcnow()
    subscription.status = "active"
    subscription.starts_at = subscription.starts_at or now
    if plan and not subscription.ends_at:
        subscription.ends_at = now + timedelta(hours=plan.validity_hours)
    subscription.sync_remaining()
    db.flush()
    return subscription


def retry_provision(db: Session, subscription_id: int, *, admin_id: int) -> Subscription:
    sub = get_subscription(db, subscription_id)
    provision_subscription(db, sub, actor_type="admin", actor_id=admin_id)
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="subscription.retry_provision",
        entity_type="subscription",
        entity_id=sub.id,
    )
    return sub


def reveal_credential(
    db: Session, subscription: Subscription, *, customer_id: int
) -> dict:
    """
    Return the working network credential to its owner.

    Only released once the provider confirmed provisioning: before that the
    stored values are NetManager placeholders, not access.
    """
    if subscription.customer_id != customer_id:
        raise ServiceError("Not your subscription", code="forbidden", status_code=403)

    state = provisioning_state(subscription)
    if state != ProvisioningState.ACTIVE.value:
        raise ServiceError(
            f"Credentials are not available yet (provisioning state: {state})",
            code="not_provisioned",
            status_code=409,
        )

    credential = subscription.credentials
    if credential is None:
        raise ServiceError(
            "Credential record missing", code="credential_missing", status_code=500
        )

    password = None
    if credential.secret_encrypted:
        password = decrypt_secret(credential.secret_encrypted)

    record_audit(
        db,
        actor_type="customer",
        actor_id=customer_id,
        action="credential.revealed",
        entity_type="subscription",
        entity_id=subscription.id,
    )
    return {
        "subscription_id": subscription.id,
        "auth_kind": credential.auth_kind,
        "display_code": credential.display_code,
        "provider_code": credential.provider_code,
        "password": password,
        "custom_code_requested": credential.custom_code_requested,
        "custom_code_status": credential.custom_code_status,
        "provisioning_state": state,
        "is_usable": subscription.status == "active",
        "expires_at": subscription.ends_at,
    }


def force_expire(db: Session, subscription_id: int, *, admin_id: int) -> Subscription:
    """Admin cutoff: same enforcement path as the expiry scanner."""
    from app.services import enforcement

    sub = get_subscription(db, subscription_id)
    enforcement.enforce_subscription(
        db,
        sub,
        reasons=[enforcement.EnforcementReason.EXPIRED],
        actor_type="admin",
        actor_id=admin_id,
    )
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="subscription.force_expire",
        entity_type="subscription",
        entity_id=sub.id,
    )
    return sub


def mark_quota_exhausted(db: Session, subscription: Subscription) -> Subscription:
    """Quota cutoff triggered by a usage update rather than the periodic scan."""
    from app.services import enforcement

    enforcement.enforce_subscription(
        db,
        subscription,
        reasons=[enforcement.EnforcementReason.QUOTA_EXHAUSTED],
        actor_type="system",
    )
    return subscription

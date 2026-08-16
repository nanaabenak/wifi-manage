"""Subscriptions for customers and admins."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_current_customer, get_db
from app.core.errors import ServiceError, forbidden, raise_http
from app.models.admin import AdminUser
from app.models.customer import Customer
from app.schemas.v15 import (
    AccessStateOut,
    CredentialRevealOut,
    EnforcementOut,
    MessageOut,
    RestoreOut,
    SubscriptionOut,
)
from app.services import enforcement as enforcement_service
from app.services import subscriptions as subscription_service

router = APIRouter(tags=["Subscriptions"])


@router.get("/subscriptions/me", response_model=list[SubscriptionOut])
def my_subscriptions(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return subscription_service.list_for_customer(db, customer.id)


@router.get("/subscriptions/me/active", response_model=Optional[SubscriptionOut])
def my_active(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return subscription_service.get_active_for_customer(db, customer.id)


@router.get("/subscriptions/{subscription_id}", response_model=SubscriptionOut)
def get_one(
    subscription_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
    except ServiceError as err:
        raise_http(err)
    if sub.customer_id != customer.id:
        raise forbidden("Not your subscription")
    return sub


@router.get(
    "/subscriptions/{subscription_id}/credential",
    response_model=CredentialRevealOut,
)
def reveal_credential(
    subscription_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Owner-only reveal of the provisioned network credential."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
        payload = subscription_service.reveal_credential(
            db, sub, customer_id=customer.id
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return payload


@router.get("/subscriptions/{subscription_id}/access", response_model=AccessStateOut)
def access_state(
    subscription_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Whether access is usable, why it stopped, and the renewal offer."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
    except ServiceError as err:
        raise_http(err)
    if sub.customer_id != customer.id:
        raise forbidden("Not your subscription")
    return enforcement_service.access_state(db, sub)


@router.get("/admin/subscriptions", response_model=list[SubscriptionOut])
def admin_list(
    status: Optional[str] = Query(None),
    customer_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return subscription_service.list_subscriptions(
        db, status=status, customer_id=customer_id
    )


@router.post(
    "/admin/subscriptions/{subscription_id}/retry-provision",
    response_model=SubscriptionOut,
)
def retry_provision(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        sub = subscription_service.retry_provision(
            db, subscription_id, admin_id=admin.id
        )
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub


@router.post(
    "/admin/subscriptions/{subscription_id}/force-expire",
    response_model=SubscriptionOut,
)
def force_expire(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        sub = subscription_service.force_expire(db, subscription_id, admin_id=admin.id)
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub


@router.post(
    "/admin/subscriptions/{subscription_id}/enforce",
    response_model=EnforcementOut,
)
def enforce_now(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Evaluate quota and expiry for one subscription and apply any cutoff."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
        result = enforcement_service.enforce_subscription(
            db, sub, actor_type="admin", actor_id=admin.id
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return result.as_dict()


@router.post(
    "/admin/subscriptions/{subscription_id}/retry-revoke",
    response_model=EnforcementOut,
)
def retry_revoke(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Retry network revocation for a subscription already cut off in NetManager."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
        outcome = enforcement_service.retry_revoke(db, sub, admin_id=admin.id)
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return {
        "subscription_id": sub.id,
        "reasons": [],
        "changed": outcome.performed,
        "status": sub.status,
        "revoke": outcome.as_dict(),
        "detail": outcome.detail,
    }


@router.post(
    "/admin/subscriptions/{subscription_id}/restore",
    response_model=RestoreOut,
)
def restore(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Run the restoration gate: confirmed payment → provisioned → verified → active."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
        result = enforcement_service.restore_access(
            db, sub, actor_type="admin", actor_id=admin.id
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return result.as_dict()


@router.post(
    "/admin/subscriptions/{subscription_id}/activate",
    response_model=SubscriptionOut,
)
def activate(
    subscription_id: int,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    """Ops helper: start the NetManager clock. Rejected unless provisioning succeeded."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
        sub = subscription_service.activate_for_display(db, sub)
        db.commit()
        db.refresh(sub)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return sub

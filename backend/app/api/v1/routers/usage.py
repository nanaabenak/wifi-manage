"""Customer usage endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_customer, get_db
from app.core.errors import ServiceError, forbidden, raise_http
from app.models.customer import Customer
from app.schemas.v15 import UsageBreakdownOut, UsageSnapshotOut, UsageSummaryOut
from app.services import subscriptions as subscription_service
from app.services import usage as usage_service
from app.services import usage_sync as usage_sync_service

router = APIRouter(prefix="/usage", tags=["Usage"])


@router.get("/subscription/{subscription_id}/summary", response_model=UsageSummaryOut)
def summary(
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
    return usage_service.get_usage_summary(db, sub)


@router.get(
    "/subscription/{subscription_id}/breakdown",
    response_model=UsageBreakdownOut,
)
def breakdown(
    subscription_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Usage per device; the device totals sum to the subscription total."""
    try:
        sub = subscription_service.get_subscription(db, subscription_id)
    except ServiceError as err:
        raise_http(err)
    if sub.customer_id != customer.id:
        raise forbidden("Not your subscription")
    return usage_sync_service.usage_breakdown(db, sub)


@router.get(
    "/subscription/{subscription_id}/snapshots",
    response_model=list[UsageSnapshotOut],
)
def snapshots(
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
    return usage_service.list_snapshots(db, subscription_id)

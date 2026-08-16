"""Customer devices for active subscription."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_customer, get_db
from app.core.errors import ServiceError, forbidden, raise_http
from app.models.customer import Customer
from app.schemas.v15 import DeviceOut, DeviceReleaseOut, DeviceUpsertIn, MessageOut
from app.services import devices as device_service
from app.services import subscriptions as subscription_service

router = APIRouter(prefix="/devices", tags=["Devices"])


def _owned_sub(db: Session, customer: Customer, subscription_id: int):
    sub = subscription_service.get_subscription(db, subscription_id)
    if sub.customer_id != customer.id:
        raise forbidden("Not your subscription")
    return sub


@router.get("/subscription/{subscription_id}", response_model=list[DeviceOut])
def list_devices(
    subscription_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        _owned_sub(db, customer, subscription_id)
    except ServiceError as err:
        raise_http(err)
    return device_service.list_devices(db, subscription_id)


@router.post("/subscription/{subscription_id}", response_model=DeviceOut)
def upsert(
    subscription_id: int,
    body: DeviceUpsertIn,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        sub = _owned_sub(db, customer, subscription_id)
        device = device_service.upsert_device(
            db,
            subscription=sub,
            mac=body.mac,
            ip_address=body.ip_address,
            device_name=body.device_name,
            mark_online=body.mark_online,
        )
        db.commit()
        db.refresh(device)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return device


@router.post(
    "/subscription/{subscription_id}/{device_id}/release",
    response_model=DeviceReleaseOut,
)
def release(
    subscription_id: int,
    device_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    """Free a concurrent-device slot so another device can connect."""
    try:
        sub = _owned_sub(db, customer, subscription_id)
        result = device_service.release_device(
            db,
            subscription=sub,
            device_id=device_id,
            actor_type="customer",
            actor_id=customer.id,
        )
        db.commit()
        db.refresh(result["device"])
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return result


@router.post(
    "/subscription/{subscription_id}/{device_id}/disconnect",
    response_model=DeviceOut,
)
def disconnect(
    subscription_id: int,
    device_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        sub = _owned_sub(db, customer, subscription_id)
        device = device_service.request_disconnect(
            db,
            subscription=sub,
            device_id=device_id,
            actor_type="customer",
            actor_id=customer.id,
        )
        db.commit()
        db.refresh(device)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return device

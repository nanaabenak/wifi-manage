"""Customer notifications inbox."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_customer, get_db
from app.core.errors import ServiceError, raise_http
from app.models.customer import Customer
from app.schemas.v15 import MessageOut, NotificationOut
from app.services import notifications as notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationOut])
def list_mine(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return notification_service.list_for_customer(db, customer.id)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        note = notification_service.mark_read(
            db, customer_id=customer.id, notification_id=notification_id
        )
        db.commit()
        db.refresh(note)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return note

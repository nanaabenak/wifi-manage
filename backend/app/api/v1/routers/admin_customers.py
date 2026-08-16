"""Admin customer management."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.schemas.v15 import CustomerOut, CustomerStatusUpdate
from app.services import customers as customer_service

router = APIRouter(prefix="/admin/customers", tags=["Admin Customers"])


@router.get("", response_model=list[CustomerOut])
def list_customers(
    q: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return customer_service.list_customers(db, q=q, status=status)


@router.patch("/{customer_id}", response_model=CustomerOut)
def set_status(
    customer_id: int,
    body: CustomerStatusUpdate,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        customer = customer_service.set_customer_status(
            db, customer_id=customer_id, status=body.status, admin_id=admin.id
        )
        db.commit()
        db.refresh(customer)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return customer

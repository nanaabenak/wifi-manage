"""Plan catalog — public published list + admin CRUD."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.schemas.v15 import PlanCreate, PlanOut, PlanUpdate
from app.services import plans as plan_service

router = APIRouter(tags=["Plans"])


@router.get("/plans", response_model=list[PlanOut])
def public_plans(db: Session = Depends(get_db)):
    return plan_service.list_published_plans(db)


@router.get("/admin/plans", response_model=list[PlanOut])
def admin_list_plans(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return plan_service.list_all_plans(db)


@router.post("/admin/plans", response_model=PlanOut)
def admin_create_plan(
    body: PlanCreate,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        plan = plan_service.create_plan(
            db,
            body.model_dump(),
            admin_id=admin.id,
        )
        db.commit()
        db.refresh(plan)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return plan


@router.patch("/admin/plans/{plan_id}", response_model=PlanOut)
def admin_update_plan(
    plan_id: int,
    body: PlanUpdate,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    try:
        plan = plan_service.update_plan(
            db,
            plan_id,
            body.model_dump(exclude_unset=True),
            admin_id=admin.id,
        )
        db.commit()
        db.refresh(plan)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return plan

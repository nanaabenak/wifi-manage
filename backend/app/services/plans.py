"""Plan catalog service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models.plan import Plan, PlanRuijieBinding
from app.services.audit import record_audit


def list_published_plans(db: Session) -> list[Plan]:
    return (
        db.query(Plan)
        .filter(Plan.is_published.is_(True), Plan.is_active.is_(True))
        .order_by(Plan.sort_order.asc(), Plan.id.asc())
        .all()
    )


def list_all_plans(db: Session) -> list[Plan]:
    return db.query(Plan).order_by(Plan.sort_order.asc(), Plan.id.asc()).all()


def get_plan(db: Session, plan_id: int) -> Plan:
    plan = db.query(Plan).filter(Plan.id == plan_id).first()
    if not plan:
        raise ServiceError("Plan not found", code="not_found", status_code=404)
    return plan


def create_plan(db: Session, data: dict[str, Any], *, admin_id: int) -> Plan:
    if db.query(Plan).filter(Plan.code == data["code"]).first():
        raise ServiceError("Plan code already exists", code="code_taken", status_code=409)

    service_type = data["service_type"]
    quota_mb = data.get("quota_mb")
    if service_type == "voucher" and (quota_mb is None or quota_mb <= 0):
        raise ServiceError("Voucher plans require quota_mb > 0", code="invalid_quota")
    if service_type == "account" and quota_mb is not None:
        raise ServiceError("Account plans must have null quota_mb (unlimited)", code="invalid_quota")

    plan = Plan(
        code=data["code"],
        name=data["name"],
        description=data.get("description"),
        service_type=service_type,
        price_amount=Decimal(str(data["price_amount"])),
        currency=data.get("currency", "GHS"),
        quota_mb=quota_mb,
        validity_hours=data["validity_hours"],
        max_devices=data.get("max_devices", 2),
        allow_custom_voucher_code=bool(data.get("allow_custom_voucher_code", False)),
        is_published=bool(data.get("is_published", False)),
        is_active=bool(data.get("is_active", True)),
        sort_order=int(data.get("sort_order", 0)),
    )
    db.add(plan)
    db.flush()

    binding = data.get("ruijie_binding")
    if binding:
        db.add(
            PlanRuijieBinding(
                plan_id=plan.id,
                ruijie_group_id=binding.get("ruijie_group_id"),
                ruijie_user_group_id=binding.get("ruijie_user_group_id"),
                ruijie_profile_id=binding.get("ruijie_profile_id"),
                notes=binding.get("notes"),
            )
        )
        db.flush()

    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="plan.create",
        entity_type="plan",
        entity_id=plan.id,
        data={"code": plan.code},
    )
    return plan


def update_plan(db: Session, plan_id: int, data: dict[str, Any], *, admin_id: int) -> Plan:
    plan = get_plan(db, plan_id)
    for field in (
        "name",
        "description",
        "price_amount",
        "currency",
        "validity_hours",
        "max_devices",
        "allow_custom_voucher_code",
        "is_published",
        "is_active",
        "sort_order",
    ):
        if field in data and data[field] is not None:
            val = data[field]
            if field == "price_amount":
                val = Decimal(str(val))
            setattr(plan, field, val)

    if "quota_mb" in data:
        plan.quota_mb = data["quota_mb"]

    if plan.service_type == "voucher" and (plan.quota_mb is None or plan.quota_mb <= 0):
        raise ServiceError("Voucher plans require quota_mb > 0", code="invalid_quota")
    if plan.service_type == "account" and plan.quota_mb is not None:
        raise ServiceError("Account plans must have null quota_mb", code="invalid_quota")

    binding_data = data.get("ruijie_binding")
    if binding_data is not None:
        binding = plan.ruijie_binding
        if binding is None:
            binding = PlanRuijieBinding(plan_id=plan.id)
            db.add(binding)
        for f in (
            "ruijie_group_id",
            "ruijie_user_group_id",
            "ruijie_profile_id",
            "notes",
        ):
            if f in binding_data:
                setattr(binding, f, binding_data[f])

    db.flush()
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="plan.update",
        entity_type="plan",
        entity_id=plan.id,
    )
    return plan

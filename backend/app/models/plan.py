"""ISP plan catalog and Ruijie package bindings (config only)."""

from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Plan(Base, TimestampMixin):
    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    service_type: Mapped[str] = mapped_column(String(50), nullable=False)
    price_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="GHS")
    quota_mb: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    validity_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    max_devices: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    allow_custom_voucher_code: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    ruijie_binding: Mapped[Optional["PlanRuijieBinding"]] = relationship(
        "PlanRuijieBinding",
        back_populates="plan",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "service_type IN ('voucher', 'account')",
            name="ck_plans_service_type",
        ),
        CheckConstraint("price_amount >= 0", name="ck_plans_price_nonneg"),
        CheckConstraint("validity_hours > 0", name="ck_plans_validity_positive"),
        CheckConstraint("max_devices >= 1", name="ck_plans_max_devices"),
        CheckConstraint(
            "(service_type = 'account' AND quota_mb IS NULL) OR "
            "(service_type = 'voucher' AND quota_mb IS NOT NULL AND quota_mb > 0)",
            name="ck_plans_quota_by_service",
        ),
    )

    def __repr__(self) -> str:
        return f"<Plan(id={self.id}, code={self.code!r}, service_type={self.service_type!r})>"


class PlanRuijieBinding(Base, TimestampMixin):
    __tablename__ = "plan_ruijie_bindings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    ruijie_group_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ruijie_user_group_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ruijie_profile_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    plan: Mapped["Plan"] = relationship("Plan", back_populates="ruijie_binding")

    __table_args__ = (UniqueConstraint("plan_id", name="uq_plan_ruijie_bindings_plan"),)

    def __repr__(self) -> str:
        return f"<PlanRuijieBinding(plan_id={self.plan_id})>"

"""Provider outbox for deferred Ruijie commands (no live API calls)."""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ProviderOutbox(Base, TimestampMixin):
    __tablename__ = "provider_outbox"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    command: Mapped[str] = mapped_column(String(50), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "command IN ("
            "'PROVISION', 'REVOKE', 'SYNC_USAGE', 'KICK_DEVICE', 'SYNC_STA'"
            ")",
            name="ck_provider_outbox_command",
        ),
        CheckConstraint(
            "status IN ("
            "'pending', 'processing', 'succeeded', 'failed', 'skipped_unsupported'"
            ")",
            name="ck_provider_outbox_status",
        ),
        CheckConstraint("attempts >= 0", name="ck_provider_outbox_attempts"),
        UniqueConstraint("dedupe_key", name="uq_provider_outbox_dedupe_key"),
        Index("ix_provider_outbox_status_next", "status", "next_attempt_at"),
    )

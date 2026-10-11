"""In-app notification service (no email/SMS delivery in foundation)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.errors import ServiceError
from app.models.audit import Notification
from app.services.audit import record_audit


def create_notification(
    db: Session,
    *,
    customer_id: int,
    title: str,
    body: str,
    event_type: str,
    channel: str = "in_app",
) -> Notification:
    note = Notification(
        customer_id=customer_id,
        channel=channel,
        title=title,
        body=body,
        status="pending",
        event_type=event_type,
        created_at=datetime.now(timezone.utc),
    )
    db.add(note)
    db.flush()
    note.status = "sent"
    db.flush()
    return note


def list_for_customer(
    db: Session, customer_id: int, *, include_read: bool = True
) -> list[Notification]:
    q = db.query(Notification).filter(Notification.customer_id == customer_id)
    if not include_read:
        q = q.filter(Notification.status != "read")
    return q.order_by(Notification.created_at.desc()).all()


def mark_read(db: Session, *, customer_id: int, notification_id: int) -> Notification:
    note = (
        db.query(Notification)
        .filter(
            Notification.id == notification_id,
            Notification.customer_id == customer_id,
        )
        .first()
    )
    if not note:
        raise ServiceError("Notification not found", code="not_found", status_code=404)
    note.status = "read"
    db.flush()
    return note


def notify_and_audit(
    db: Session,
    *,
    customer_id: int,
    title: str,
    body: str,
    event_type: str,
    actor_type: str = "system",
    actor_id: Optional[str] = None,
    entity_type: str = "notification",
    entity_id: Optional[int | str] = None,
    data: Optional[dict] = None,
) -> Notification:
    note = create_notification(
        db,
        customer_id=customer_id,
        title=title,
        body=body,
        event_type=event_type,
    )
    payload = {"customer_id": customer_id, "title": title, "notification_id": note.id}
    if data:
        payload.update(data)
    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action=f"notification.{event_type}",
        entity_type=entity_type,
        entity_id=note.id if entity_id is None else entity_id,
        data=payload,
    )
    return note

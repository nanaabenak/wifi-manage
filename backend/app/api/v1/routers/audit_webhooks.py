"""Audit log read API (admin) + Paystack webhook stub."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_admin, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.models.audit import AuditEvent
from app.models.payment import PaymentWebhookEvent
from app.schemas.v15 import AuditEventOut
from app.services.audit import record_audit

router_audit = APIRouter(prefix="/admin/audit", tags=["Audit"])
router_webhooks = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router_audit.get("", response_model=list[AuditEventOut])
def list_audit(
    limit: int = Query(100, ge=1, le=500),
    entity_type: Optional[str] = None,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    q = db.query(AuditEvent)
    if entity_type:
        q = q.filter(AuditEvent.entity_type == entity_type)
    return q.order_by(AuditEvent.created_at.desc()).limit(limit).all()


@router_webhooks.post("/paystack")
async def paystack_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Stub endpoint — stores envelope when disabled/unimplemented.
    Does NOT confirm payments (Paystack not implemented in Agent 7).
    """
    body = await request.body()
    signature = request.headers.get("x-paystack-signature", "")
    event = PaymentWebhookEvent(
        provider="paystack",
        event_id=None,
        reference=None,
        signature_ok=False,
        payload={"raw_length": len(body), "signature_present": bool(signature)},
        processed_at=None,
        created_at=datetime.now(timezone.utc),
    )
    db.add(event)
    record_audit(
        db,
        actor_type="webhook",
        action="paystack.webhook_received",
        entity_type="payment_webhook_event",
        data={
            "paystack_enabled": settings.PAYSTACK_ENABLED,
            "note": "Not processed — Paystack provider not implemented",
        },
    )
    db.commit()

    if not settings.PAYSTACK_ENABLED:
        raise_http(
            ServiceError(
                "Paystack webhooks disabled",
                code="paystack_disabled",
                status_code=503,
            )
        )
    raise_http(
        ServiceError(
            "Paystack webhook processing not implemented",
            code="paystack_not_implemented",
            status_code=501,
        )
    )

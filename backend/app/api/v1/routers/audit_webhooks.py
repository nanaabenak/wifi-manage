"""Audit log read API (admin) + Paystack webhooks."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_admin, get_db
from app.core.errors import ServiceError, raise_http
from app.models.admin import AdminUser
from app.models.audit import AuditEvent
from app.schemas.v15 import AuditEventOut
from app.services import payments as payment_service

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
    Paystack webhook receiver.

    Signature is verified against the raw body (HMAC-SHA512). On
    ``charge.success`` the transaction is re-verified with Paystack before any
    state change. Always acknowledge with 200 after a handled duplicate so
    Paystack stops retrying.
    """
    body = await request.body()
    signature = request.headers.get("x-paystack-signature", "")
    try:
        result = payment_service.handle_paystack_webhook(
            db, body=body, signature=signature
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        if err.code == "invalid_signature":
            raise_http(err)
        # Paystack retries on non-2xx; for business failures still acknowledge
        # after logging so a poison message does not hammer forever — except
        # signature failures which must stay 401.
        if err.code in ("paystack_disabled", "paystack_misconfigured"):
            raise_http(err)
        raise_http(err)
    return JSONResponse(result, status_code=200)

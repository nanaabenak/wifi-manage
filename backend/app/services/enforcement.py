"""Quota and time enforcement, and the restoration path back out of it.

Two independent cutoff conditions, either sufficient on its own:

    usage >= quota            → QUOTA_EXHAUSTED
    now   >= ends_at          → EXPIRED

What NetManager can actually do about them differs by plan type, and this
module refuses to blur the difference (see `RUIJIE_CAPABILITY_MATRIX.md`):

| Plan    | Documented revoke mechanism        | Effect of enforcement                 |
| ------- | ---------------------------------- | ------------------------------------- |
| voucher | **none** (matrix blocker 7)        | NetManager cuts off; the voucher stays valid on the network until its package quota/period ends |
| account | `DELETE account/delete` §2.4.2     | attempted only when `RUIJIE_ACCOUNT_DELETE_REVOKE` and `RUIJIE_ALLOW_MUTATIONS` are on |

Disconnecting live clients has no documented REST API at all (matrix blocker 8),
so it is attempted only behind `RUIJIE_CLIENT_KICK` and otherwise reported as
unsupported rather than claimed.

NetManager-side state, audit, notification, and the renewal offer always
happen: those are ours to enforce and never depend on Ruijie succeeding.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ServiceError
from app.models.payment import Payment
from app.models.plan import Plan
from app.models.subscription import ProviderResource, Subscription
from app.models.subscription_device import ONLINE_DEVICE_STATUSES, SubscriptionDevice
from app.providers.network import CapabilityDisabled, ProviderError, get_network_provider
from app.services.audit import record_audit
from app.services.notifications import create_notification
from app.services.payment_state import money_is_verified
from app.services.provisioning import ProvisioningState, provisioning_state

logger = logging.getLogger("app.services.enforcement")


class EnforcementReason(str, Enum):
    QUOTA_EXHAUSTED = "quota_exhausted"
    EXPIRED = "expired"


#: Subscriptions that may still carry access and can therefore be cut off.
ENFORCEABLE_STATUSES = ("active", "quota_exhausted")

#: Statuses that mean access is already cut off in NetManager.
ENFORCED_STATUSES = ("quota_exhausted", "expired", "revoked")

#: `provider_status` values meaning nothing was ever created at Ruijie. Note
#: that `revoke_pending` is not one of them: a revoke that failed still has a
#: real resource on the other side and must stay retryable.
NEVER_PROVISIONED_STATUSES = ("unprovisioned", "provisioning", "failed")

VOUCHER_REVOKE_UNAVAILABLE = (
    "Ruijie Cloud API V2.0.3 documents no voucher disable or delete endpoint "
    "(capability matrix blocker 7). NetManager has cut off the subscription; "
    "the voucher itself remains valid on the network until its package quota "
    "or period ends."
)

KICK_UNAVAILABLE = (
    "Ruijie Cloud API V2.0.3 documents no client disconnect endpoint "
    "(capability matrix blocker 8). Existing sessions are not terminated by "
    "NetManager."
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite hands back naive datetimes; compare in UTC either way."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@dataclass
class RevokeOutcome:
    mechanism: str
    performed: bool
    detail: str
    error: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "mechanism": self.mechanism,
            "performed": self.performed,
            "detail": self.detail,
            "error": self.error,
        }


@dataclass
class DisconnectOutcome:
    supported: bool
    requested: int
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "supported": self.supported,
            "requested": self.requested,
            "detail": self.detail,
        }


@dataclass
class EnforcementResult:
    subscription_id: int
    reasons: list[str]
    changed: bool
    status: str
    revoke: Optional[RevokeOutcome] = None
    disconnect: Optional[DisconnectOutcome] = None
    detail: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "subscription_id": self.subscription_id,
            "reasons": self.reasons,
            "changed": self.changed,
            "status": self.status,
            "revoke": self.revoke.as_dict() if self.revoke else None,
            "disconnect": self.disconnect.as_dict() if self.disconnect else None,
            "detail": self.detail,
        }


@dataclass
class ScanStats:
    evaluated: int = 0
    enforced: int = 0
    quota_exhausted: int = 0
    expired: int = 0
    revoked: int = 0
    revoke_unavailable: int = 0
    revoke_failed: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "evaluated": self.evaluated,
            "enforced": self.enforced,
            "quota_exhausted": self.quota_exhausted,
            "expired": self.expired,
            "revoked": self.revoked,
            "revoke_unavailable": self.revoke_unavailable,
            "revoke_failed": self.revoke_failed,
        }


# --- evaluation -----------------------------------------------------------


def evaluate(
    subscription: Subscription, *, now: Optional[datetime] = None
) -> list[EnforcementReason]:
    """Which cutoff conditions currently hold. Either one is sufficient."""
    now = now or _utcnow()
    reasons: list[EnforcementReason] = []

    quota = subscription.quota_mb
    if quota is not None and Decimal(str(subscription.used_mb or 0)) >= Decimal(str(quota)):
        reasons.append(EnforcementReason.QUOTA_EXHAUSTED)

    ends_at = _aware(subscription.ends_at)
    if ends_at is not None and now >= ends_at:
        reasons.append(EnforcementReason.EXPIRED)

    return reasons


def _target_status(reasons: list[EnforcementReason]) -> str:
    """Expiry outranks quota: time cannot be topped up, data can."""
    if EnforcementReason.EXPIRED in reasons:
        return "expired"
    return "quota_exhausted"


# --- enforcement ----------------------------------------------------------


def enforce_subscription(
    db: Session,
    subscription: Subscription,
    *,
    reasons: Optional[list[EnforcementReason]] = None,
    now: Optional[datetime] = None,
    actor_type: str = "system",
    actor_id: Optional[int] = None,
    force_revoke: bool = False,
) -> EnforcementResult:
    """
    Apply cutoff once. Repeated calls are no-ops: no duplicate audit event, no
    duplicate notification, and no repeated Ruijie call.
    """
    now = now or _utcnow()
    reasons = reasons if reasons is not None else evaluate(subscription, now=now)

    if not reasons:
        return EnforcementResult(
            subscription_id=subscription.id,
            reasons=[],
            changed=False,
            status=subscription.status,
            detail="No cutoff condition met",
        )

    target = _target_status(reasons)
    if subscription.status == target and not force_revoke:
        return EnforcementResult(
            subscription_id=subscription.id,
            reasons=[r.value for r in reasons],
            changed=False,
            status=subscription.status,
            detail="Already enforced",
        )

    previous_status = subscription.status
    subscription.status = target
    subscription.sync_remaining()
    db.flush()

    revoke = _revoke_access(db, subscription, force=force_revoke)
    disconnect = _disconnect_clients(db, subscription)

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="subscription.enforced",
        entity_type="subscription",
        entity_id=subscription.id,
        data={
            "reasons": [r.value for r in reasons],
            "previous_status": previous_status,
            "status": target,
            "used_mb": float(subscription.used_mb or 0),
            "quota_mb": subscription.quota_mb,
            "ends_at": subscription.ends_at.isoformat() if subscription.ends_at else None,
            "revoke": revoke.as_dict(),
            "disconnect": disconnect.as_dict(),
        },
    )
    _notify_cutoff(db, subscription, reasons)

    logger.info(
        "enforcement.applied subscription_id=%s reasons=%s revoke=%s performed=%s",
        subscription.id,
        [r.value for r in reasons],
        revoke.mechanism,
        revoke.performed,
    )
    db.flush()
    return EnforcementResult(
        subscription_id=subscription.id,
        reasons=[r.value for r in reasons],
        changed=True,
        status=target,
        revoke=revoke,
        disconnect=disconnect,
    )


def _group_id_for(db: Session, subscription: Subscription) -> Optional[str]:
    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    binding = plan.ruijie_binding if plan else None
    return (binding.ruijie_group_id if binding else None) or settings.RUIJIE_GROUP_ID or None


def _revoke_access(
    db: Session, subscription: Subscription, *, force: bool = False
) -> RevokeOutcome:
    """Use the documented mechanism for this plan type, or say there is none."""
    if subscription.provider_status == "revoked" and not force:
        return RevokeOutcome("already_revoked", False, "Access already revoked at Ruijie")
    if subscription.provider_status == "revoke_pending" and not force:
        return RevokeOutcome(
            "already_recorded",
            False,
            "Revocation already recorded; not retried automatically",
        )

    credential = subscription.credentials
    if credential is None or subscription.provider_status in NEVER_PROVISIONED_STATUSES:
        # Nothing ever reached Ruijie, so there is nothing to revoke.
        return RevokeOutcome(
            "nothing_provisioned",
            False,
            "No provisioned credential to revoke",
        )

    if credential.auth_kind == "voucher":
        subscription.provider_status = "revoke_pending"
        subscription.last_error = VOUCHER_REVOKE_UNAVAILABLE
        db.flush()
        return RevokeOutcome("not_documented", False, VOUCHER_REVOKE_UNAVAILABLE)

    try:
        provider = get_network_provider(db)
        result = provider.delete_fixed_account(
            account_id=credential.provider_code,
            group_id=_group_id_for(db, subscription),
            subscription_id=subscription.id,
        )
    except CapabilityDisabled as exc:
        subscription.provider_status = "revoke_pending"
        subscription.last_error = str(exc)
        db.flush()
        return RevokeOutcome("capability_disabled", False, str(exc))
    except ProviderError as exc:
        # The customer is still cut off in NetManager; the network side failed
        # and is left visible for retry instead of being swallowed.
        message = str(exc)[:1000]
        subscription.provider_status = "revoke_pending"
        subscription.last_error = message
        db.flush()
        logger.error(
            "enforcement.revoke_failed subscription_id=%s error=%s",
            subscription.id,
            type(exc).__name__,
        )
        record_audit(
            db,
            actor_type="system",
            action="enforcement.revoke_failed",
            entity_type="subscription",
            entity_id=subscription.id,
            data={"error": type(exc).__name__, "detail": message},
        )
        return RevokeOutcome("account_delete", False, "Ruijie revoke failed", error=message)

    if result.skipped or not result.ok:
        subscription.provider_status = "revoke_pending"
        db.flush()
        return RevokeOutcome(
            "outbox_intent", False, result.detail or "Revoke intent recorded"
        )

    subscription.provider_status = "revoked"
    subscription.last_error = None
    resource = (
        db.query(ProviderResource)
        .filter(
            ProviderResource.subscription_id == subscription.id,
            ProviderResource.resource_kind == "account",
        )
        .first()
    )
    if resource is not None:
        resource.provision_status = "revoked"
        resource.last_synced_at = _utcnow()
    db.flush()
    return RevokeOutcome("account_delete", True, result.detail or "Account deleted")


def _disconnect_clients(db: Session, subscription: Subscription) -> DisconnectOutcome:
    online = (
        db.query(SubscriptionDevice)
        .filter(
            SubscriptionDevice.subscription_id == subscription.id,
            SubscriptionDevice.status.in_(ONLINE_DEVICE_STATUSES),
        )
        .all()
    )
    if not settings.RUIJIE_CLIENT_KICK:
        return DisconnectOutcome(False, 0, KICK_UNAVAILABLE)

    provider = get_network_provider(db)
    requested = 0
    for device in online:
        try:
            provider.kick_client(
                mac=device.mac_normalized,
                group_id=_group_id_for(db, subscription),
                subscription_id=subscription.id,
            )
        except (CapabilityDisabled, ProviderError) as exc:
            return DisconnectOutcome(False, requested, str(exc))
        device.status = "disconnect_requested"
        requested += 1
    db.flush()
    return DisconnectOutcome(True, requested, f"Disconnect requested for {requested} device(s)")


def _notify_cutoff(
    db: Session, subscription: Subscription, reasons: list[EnforcementReason]
) -> None:
    if EnforcementReason.EXPIRED in reasons:
        title = "Subscription expired"
        body = "Your subscription validity has ended. Renew to get back online."
        event = "subscription_expired"
    else:
        title = "Data finished"
        body = "You have used your full data allowance. Renew to get back online."
        event = "quota_exhausted"

    if set(reasons) == {EnforcementReason.EXPIRED, EnforcementReason.QUOTA_EXHAUSTED}:
        body = (
            "Your subscription has ended and your data allowance is used up. "
            "Renew to get back online."
        )

    create_notification(
        db,
        customer_id=subscription.customer_id,
        title=title,
        body=body,
        event_type=event,
    )


# --- background scan ------------------------------------------------------


def scan_and_enforce(
    db: Session,
    *,
    now: Optional[datetime] = None,
    only: Optional[EnforcementReason] = None,
) -> ScanStats:
    """
    Sweep every subscription that still carries access.

    Runs from the scheduler, so cutoff does not wait for a customer to open the
    app. `only` lets the expiry scanner and the quota enforcer run on separate
    schedules without duplicating the walk.
    """
    now = now or _utcnow()
    stats = ScanStats()

    candidates = (
        db.query(Subscription)
        .filter(Subscription.status.in_(ENFORCEABLE_STATUSES))
        .order_by(Subscription.id)
        .all()
    )
    for subscription in candidates:
        stats.evaluated += 1
        reasons = evaluate(subscription, now=now)
        if only is not None:
            reasons = [r for r in reasons if r is only]
        if not reasons:
            continue

        result = enforce_subscription(
            db, subscription, reasons=reasons, now=now, actor_type="system"
        )
        if not result.changed:
            continue

        stats.enforced += 1
        if EnforcementReason.EXPIRED.value in result.reasons:
            stats.expired += 1
        if EnforcementReason.QUOTA_EXHAUSTED.value in result.reasons:
            stats.quota_exhausted += 1
        if result.revoke and result.revoke.performed:
            stats.revoked += 1
        elif result.revoke and result.revoke.error:
            stats.revoke_failed += 1
        elif result.revoke and result.revoke.mechanism in (
            "not_documented",
            "capability_disabled",
            "outbox_intent",
        ):
            stats.revoke_unavailable += 1

    return stats


# --- restoration ----------------------------------------------------------


@dataclass
class RestoreResult:
    restored: bool
    verification: str
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "restored": self.restored,
            "verification": self.verification,
            "detail": self.detail,
        }


def restore_access(
    db: Session,
    subscription: Subscription,
    *,
    actor_type: str = "system",
    actor_id: Optional[int] = None,
) -> RestoreResult:
    """
    Gate between "a payment exists" and "the customer has access".

    Three things must hold, in order: the payment is confirmed, provisioning
    reported success, and the provider still shows the credential. A payment
    record alone never restores access, and a verification that says the
    credential is gone demotes the subscription instead of activating it.
    """
    payment = (
        db.query(Payment).filter(Payment.id == subscription.payment_id).first()
        if subscription.payment_id
        else None
    )
    if payment is None or not money_is_verified(payment):
        return RestoreResult(
            False,
            "payment_unconfirmed",
            "Access is not restored without a confirmed payment",
        )

    state = provisioning_state(subscription)
    if state != ProvisioningState.ACTIVE.value:
        return RestoreResult(
            False,
            "not_provisioned",
            f"Provisioning has not succeeded (state: {state})",
        )

    credential = subscription.credentials
    if credential is None:
        return RestoreResult(False, "not_provisioned", "No credential to verify")

    verification, detail = _verify_credential(db, subscription, credential)
    if verification == "failed":
        subscription.status = "pending_provision"
        subscription.provider_status = "failed"
        subscription.last_error = detail
        db.flush()
        record_audit(
            db,
            actor_type=actor_type,
            actor_id=actor_id,
            action="restore.verification_failed",
            entity_type="subscription",
            entity_id=subscription.id,
            data={"detail": detail},
        )
        create_notification(
            db,
            customer_id=subscription.customer_id,
            title="Activation pending",
            body=(
                "Your payment is safe, but we could not confirm your network "
                "access yet. Our team is on it."
            ),
            event_type="provision_failed",
        )
        return RestoreResult(False, verification, detail)

    _activate(db, subscription)
    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="subscription.restored",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"verification": verification, "detail": detail},
    )
    create_notification(
        db,
        customer_id=subscription.customer_id,
        title="You are back online",
        body="Your new subscription is active. Connect with your access details.",
        event_type="access_restored",
    )
    return RestoreResult(True, verification, detail)


def _verify_credential(db: Session, subscription: Subscription, credential) -> tuple[str, str]:
    try:
        provider = get_network_provider(db)
        result = provider.verify_credential(
            group_id=_group_id_for(db, subscription) or "",
            auth_kind=credential.auth_kind,
            code=credential.provider_code,
        )
    except CapabilityDisabled as exc:
        return "unsupported", str(exc)
    except ProviderError as exc:
        # A transport failure is not proof the credential is missing.
        return "unsupported", f"Verification unavailable: {exc}"

    if result.ok:
        return "verified", result.detail or "Provider confirmed the credential"
    if result.skipped:
        return "unsupported", result.detail or "Provider cannot verify credentials"
    return "failed", result.detail or "Provider could not find the credential"


def _activate(db: Session, subscription: Subscription) -> None:
    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    now = _utcnow()
    subscription.status = "active"
    subscription.starts_at = subscription.starts_at or now
    if plan and not subscription.ends_at:
        subscription.ends_at = now + timedelta(hours=plan.validity_hours)
    subscription.last_error = None
    subscription.sync_remaining()
    db.flush()


# --- customer-facing view -------------------------------------------------


def access_state(db: Session, subscription: Subscription) -> dict[str, Any]:
    """What the customer should see, including the renewal offer after cutoff."""
    reasons = [r.value for r in evaluate(subscription)]
    is_active = subscription.status == "active"
    devices = (
        db.query(SubscriptionDevice)
        .filter(SubscriptionDevice.subscription_id == subscription.id)
        .all()
    )
    online = [d for d in devices if d.status in ONLINE_DEVICE_STATUSES]

    if subscription.status == "quota_exhausted":
        message = "Your data allowance is used up. Renew to get back online."
    elif subscription.status == "expired":
        message = "Your subscription has ended. Renew to get back online."
    elif subscription.status == "revoked":
        message = "This subscription was revoked. Purchase a plan to get back online."
    elif is_active:
        message = None
    else:
        message = "Your access is being set up."

    return {
        "subscription_id": subscription.id,
        "status": subscription.status,
        "is_usable": is_active,
        "reasons": reasons,
        "quota_mb": subscription.quota_mb,
        "used_mb": float(subscription.used_mb or 0),
        "remaining_mb": float(subscription.remaining_mb)
        if subscription.remaining_mb is not None
        else None,
        "ends_at": subscription.ends_at,
        "can_renew": subscription.status in ENFORCED_STATUSES,
        "renew_plan_id": subscription.plan_id,
        "device_slots": subscription.max_devices,
        "devices_online": len(online),
        "network_revocation_supported": _revocation_supported(subscription),
        "client_disconnect_supported": bool(settings.RUIJIE_CLIENT_KICK),
        "message": message,
    }


def _revocation_supported(subscription: Subscription) -> bool:
    if subscription.service_type == "voucher":
        return False
    return bool(settings.RUIJIE_ACCOUNT_DELETE_REVOKE and settings.RUIJIE_ALLOW_MUTATIONS)


def retry_revoke(
    db: Session, subscription: Subscription, *, admin_id: int
) -> RevokeOutcome:
    """Admin retry for a revocation that failed or was only recorded."""
    if subscription.status not in ENFORCED_STATUSES:
        raise ServiceError(
            "Subscription is not in an enforced state",
            code="not_enforced",
            status_code=409,
        )
    outcome = _revoke_access(db, subscription, force=True)
    record_audit(
        db,
        actor_type="admin",
        actor_id=admin_id,
        action="enforcement.revoke_retried",
        entity_type="subscription",
        entity_id=subscription.id,
        data=outcome.as_dict(),
    )
    return outcome

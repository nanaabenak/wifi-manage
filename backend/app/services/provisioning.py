"""Subscription provisioning.

Turns a paid subscription into working network access through the
`NetworkAccessProvider`. NetManager owns the state machine; the provider owns
the vendor call.

Provisioning states (`provisioning_state()` maps them onto the DB column):

    PENDING       payment confirmed, nothing attempted yet
    PROVISIONING  an attempt is in flight (claim prevents a second one)
    ACTIVE        the provider confirmed the resource exists
    FAILED        the attempt failed; payment and subscription are preserved

A subscription is only marked `active` after the provider reports success. When
Ruijie is disabled the intent is recorded in `provider_outbox` and the state
stays PENDING — no fake activation.
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.errors import ServiceError
from app.models.plan import Plan
from app.models.subscription import (
    PROVISIONING_STATE_BY_COLUMN,
    ProviderResource,
    Subscription,
    SubscriptionCredential,
)
from app.providers.network import (
    CapabilityDisabled,
    CustomCodeRejected,
    ProviderError,
    ProviderResult,
    get_network_provider,
)
from app.providers.network.ruijie.voucher_code import (
    format_voucher_code,
    is_documented_format,
)
from app.services.audit import record_audit
from app.services.notifications import create_notification

logger = logging.getLogger("app.services.provisioning")

PASSWORD_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PASSWORD_LENGTH = 16


class ProvisioningState(str, Enum):
    PENDING = "PENDING"
    PROVISIONING = "PROVISIONING"
    ACTIVE = "ACTIVE"
    FAILED = "FAILED"


# `subscriptions.provider_status` predates these states; the model owns the map.
_STATE_TO_COLUMN = {
    ProvisioningState(state): column
    for column, state in PROVISIONING_STATE_BY_COLUMN.items()
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def provisioning_state(subscription: Subscription) -> str:
    """Canonical state name; revoke states pass through unchanged."""
    return subscription.provisioning_state


def _set_state(subscription: Subscription, state: ProvisioningState) -> None:
    subscription.provider_status = _STATE_TO_COLUMN[state]


def _generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))


def _lock_subscription(db: Session, subscription: Subscription) -> Subscription:
    """
    Re-read the row under a lock so two concurrent attempts cannot both claim it.
    SQLite has no row locks; there the claim relies on the state check alone.
    """
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        return subscription
    return (
        db.query(Subscription)
        .filter(Subscription.id == subscription.id)
        .with_for_update()
        .one()
    )


def ensure_placeholder_credentials(
    db: Session,
    subscription: Subscription,
    *,
    custom_code_requested: Optional[str] = None,
) -> SubscriptionCredential:
    """
    Create the credential row at payment time.

    These are placeholders: they are not usable network credentials and are
    replaced by provider values once provisioning succeeds.
    """
    existing = (
        db.query(SubscriptionCredential)
        .filter(SubscriptionCredential.subscription_id == subscription.id)
        .first()
    )
    if existing:
        return existing

    if subscription.service_type == "voucher":
        display = f"NM-{subscription.id:06d}"
        auth_kind = "voucher"
    else:
        display = f"nm{subscription.customer_id}s{subscription.id}"
        auth_kind = "account"

    cred = SubscriptionCredential(
        subscription=subscription,
        auth_kind=auth_kind,
        display_code=display,
        provider_code=display,
        custom_code_requested=custom_code_requested,
        custom_code_status="n/a",
    )
    db.add(cred)
    db.flush()

    _ensure_resource(db, subscription, auth_kind)
    return cred


def _ensure_resource(
    db: Session, subscription: Subscription, kind: str
) -> ProviderResource:
    resource = (
        db.query(ProviderResource)
        .filter(
            ProviderResource.subscription_id == subscription.id,
            ProviderResource.resource_kind == kind,
        )
        .first()
    )
    if resource is None:
        resource = ProviderResource(
            subscription_id=subscription.id,
            resource_kind=kind,
            provision_status="pending",
            sync_status="never",
        )
        db.add(resource)
        db.flush()
    return resource


def _plan_binding(db: Session, subscription: Subscription) -> tuple[Plan, str, str, str]:
    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    if not plan:
        raise ServiceError(
            "Plan missing for subscription", code="plan_missing", status_code=500
        )

    binding = plan.ruijie_binding
    group_id = (binding.ruijie_group_id if binding else None) or settings.RUIJIE_GROUP_ID
    package_id = binding.ruijie_user_group_id if binding else None
    profile_id = binding.ruijie_profile_id if binding else None

    missing = [
        label
        for label, value in (
            ("ruijie_group_id", group_id),
            ("ruijie_user_group_id", package_id),
            ("ruijie_profile_id", profile_id),
        )
        if not value
    ]
    if missing:
        raise ServiceError(
            "Plan is not bound to a Ruijie package; missing " + ", ".join(missing),
            code="plan_binding_missing",
            status_code=409,
        )
    return plan, group_id, package_id, profile_id


# --- main entry point -----------------------------------------------------


def provision_subscription(
    db: Session,
    subscription: Subscription,
    *,
    actor_type: str = "system",
    actor_id: Optional[int] = None,
) -> Subscription:
    """
    Attempt provisioning once. Safe to call repeatedly: an already-provisioned
    subscription returns untouched, and an in-flight one is refused.
    """
    subscription = _lock_subscription(db, subscription)
    state = provisioning_state(subscription)

    if state == ProvisioningState.ACTIVE.value:
        logger.info("provisioning.skip_already_active subscription_id=%s", subscription.id)
        return subscription
    if state == ProvisioningState.PROVISIONING.value:
        raise ServiceError(
            "Provisioning is already in progress for this subscription",
            code="provision_in_progress",
            status_code=409,
        )

    credential = ensure_placeholder_credentials(db, subscription)
    resource = _ensure_resource(db, subscription, credential.auth_kind)

    if not settings.RUIJIE_ENABLED:
        return _record_intent(db, subscription, credential, resource)

    _set_state(subscription, ProvisioningState.PROVISIONING)
    subscription.provider = "ruijie"
    resource.provision_status = "provisioning"
    db.flush()

    try:
        plan, group_id, package_id, profile_id = _plan_binding(db, subscription)
        provider = get_network_provider(db)
        if subscription.service_type == "voucher":
            result = _provision_voucher(
                provider,
                subscription,
                plan,
                credential,
                group_id=group_id,
                package_id=package_id,
                profile_id=profile_id,
            )
        else:
            result = _provision_account(
                provider,
                subscription,
                credential,
                group_id=group_id,
                package_id=package_id,
                profile_id=profile_id,
            )
    except (ProviderError, CapabilityDisabled, ServiceError) as exc:
        return _fail(db, subscription, resource, exc, actor_type=actor_type, actor_id=actor_id)

    if not result.ok:
        return _fail(
            db,
            subscription,
            resource,
            ServiceError(
                result.detail or "Provider did not confirm provisioning",
                code="provision_unconfirmed",
            ),
            actor_type=actor_type,
            actor_id=actor_id,
        )

    return _succeed(
        db, subscription, credential, resource, result, actor_type=actor_type, actor_id=actor_id
    )


def _record_intent(
    db: Session,
    subscription: Subscription,
    credential: SubscriptionCredential,
    resource: ProviderResource,
) -> Subscription:
    """Ruijie disabled: queue the intent and stay PENDING."""
    provider = get_network_provider(db)
    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    binding = plan.ruijie_binding if plan else None
    group_id = (binding.ruijie_group_id if binding else None) or settings.RUIJIE_GROUP_ID or "unset"

    detail = None
    refusal = None
    try:
        if subscription.service_type == "voucher":
            result = provider.create_voucher(
                group_id=group_id,
                custom_code=None,
                package_id=binding.ruijie_user_group_id if binding else None,
                profile_id=binding.ruijie_profile_id if binding else None,
                subscription_id=subscription.id,
            )
        else:
            # No secret is generated yet; the recording provider stores no password.
            result = provider.create_fixed_account(
                group_id=group_id,
                username=credential.provider_code,
                password="",
                package_id=binding.ruijie_user_group_id if binding else None,
                profile_id=binding.ruijie_profile_id if binding else None,
                subscription_id=subscription.id,
            )
        detail = result.detail
    except CapabilityDisabled as exc:
        refusal = str(exc)

    subscription.provider = "none"
    _set_state(subscription, ProvisioningState.PENDING)
    subscription.last_error = refusal
    resource.provision_status = "pending"
    db.flush()

    record_audit(
        db,
        actor_type="system",
        action="provision.intent_recorded",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"detail": refusal or detail, "ruijie_enabled": False},
    )
    return subscription


def _provision_voucher(
    provider,
    subscription: Subscription,
    plan: Plan,
    credential: SubscriptionCredential,
    *,
    group_id: str,
    package_id: str,
    profile_id: str,
) -> ProviderResult:
    """
    Custom codes are used only when the capability is verified *and* the plan
    allows them. Otherwise NetManager provisions a provider-generated code —
    the documented fallback — instead of pretending the request was honored.
    """
    requested = credential.custom_code_requested
    capability_on = settings.RUIJIE_CUSTOM_VOUCHER_CODES
    plan_allows = plan.allow_custom_voucher_code

    if requested and capability_on and plan_allows:
        code = requested if is_documented_format(requested) else format_voucher_code(requested)
        try:
            result = provider.create_voucher(
                group_id=group_id,
                custom_code=code,
                package_id=package_id,
                profile_id=profile_id,
                subscription_id=subscription.id,
            )
            credential.custom_code_status = "accepted"
            return result
        except (CustomCodeRejected, CapabilityDisabled) as exc:
            logger.warning(
                "provisioning.custom_code_rejected subscription_id=%s reason=%s",
                subscription.id,
                exc,
            )
            credential.custom_code_status = "rejected"

    elif requested:
        reason = (
            "capability_unverified" if not capability_on else "plan_disallows_custom_codes"
        )
        logger.info(
            "provisioning.custom_code_fallback subscription_id=%s reason=%s",
            subscription.id,
            reason,
        )
        credential.custom_code_status = "generated_fallback"

    result = provider.create_voucher(
        group_id=group_id,
        custom_code=None,
        package_id=package_id,
        profile_id=profile_id,
        subscription_id=subscription.id,
    )
    if requested and credential.custom_code_status == "n/a":
        credential.custom_code_status = "generated_fallback"
    return result


def _provision_account(
    provider,
    subscription: Subscription,
    credential: SubscriptionCredential,
    *,
    group_id: str,
    package_id: str,
    profile_id: str,
) -> ProviderResult:
    """
    The password is generated and stored before the call, so a retry re-sends
    the same secret and the stored value always matches what Ruijie received.
    """
    if credential.secret_encrypted:
        password = decrypt_secret(credential.secret_encrypted)
    else:
        password = _generate_password()
        credential.secret_encrypted = encrypt_secret(password)

    return provider.create_fixed_account(
        group_id=group_id,
        username=credential.provider_code,
        password=password,
        package_id=package_id,
        profile_id=profile_id,
        subscription_id=subscription.id,
    )


def _succeed(
    db: Session,
    subscription: Subscription,
    credential: SubscriptionCredential,
    resource: ProviderResource,
    result: ProviderResult,
    *,
    actor_type: str,
    actor_id: Optional[int],
) -> Subscription:
    if credential.auth_kind == "voucher" and result.code:
        credential.provider_code = result.code
        credential.display_code = result.code
    credential.provider_ref = result.provider_ref

    resource.provider_ref = result.provider_ref
    resource.provision_status = "active"
    resource.sync_status = "ok"
    resource.last_synced_at = _utcnow()
    resource.last_error = None
    resource.payload = {
        "detail": result.detail,
        "sync": (result.raw or {}).get("sync"),
    }

    subscription.provider = "ruijie"
    _set_state(subscription, ProvisioningState.ACTIVE)
    subscription.last_error = None
    _activate(db, subscription)

    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="provision.succeeded",
        entity_type="subscription",
        entity_id=subscription.id,
        data={
            "auth_kind": credential.auth_kind,
            "provider_ref": result.provider_ref,
            "custom_code_status": credential.custom_code_status,
            "detail": result.detail,
        },
    )
    create_notification(
        db,
        customer_id=subscription.customer_id,
        title="Your internet access is ready",
        body="Open your subscription to view your connection details.",
        event_type="provision_succeeded",
    )
    db.flush()
    return subscription


def _activate(db: Session, subscription: Subscription) -> None:
    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    now = _utcnow()
    subscription.status = "active"
    subscription.starts_at = subscription.starts_at or now
    if plan and not subscription.ends_at:
        subscription.ends_at = now + timedelta(hours=plan.validity_hours)
    subscription.sync_remaining()
    db.flush()


def _fail(
    db: Session,
    subscription: Subscription,
    resource: ProviderResource,
    exc: Exception,
    *,
    actor_type: str,
    actor_id: Optional[int],
) -> Subscription:
    """
    Record the failure without destroying anything: the payment stays
    confirmed, the subscription row survives, and a retry is allowed.
    """
    message = str(exc)[:1000]
    _set_state(subscription, ProvisioningState.FAILED)
    subscription.last_error = message
    # Subscription.status stays pending_provision — access was never granted.
    resource.provision_status = "failed"
    resource.last_error = message
    resource.sync_status = "error"
    db.flush()

    detail = exc.as_dict() if hasattr(exc, "as_dict") else {"detail": message}
    logger.error(
        "provisioning.failed subscription_id=%s error=%s",
        subscription.id,
        type(exc).__name__,
    )
    record_audit(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        action="provision.failed",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"error": type(exc).__name__, **detail},
    )
    create_notification(
        db,
        customer_id=subscription.customer_id,
        title="Payment received — activation pending",
        body=(
            "We could not finish setting up your access yet. Your payment is "
            "safe and our team is retrying."
        ),
        event_type="provision_failed",
    )
    return subscription

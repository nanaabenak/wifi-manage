"""Public read-only voucher usage lookup (legacy vouchers + V1.5 credentials)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.subscription import Subscription, SubscriptionCredential
from app.models.voucher import Voucher


def _normalize_code(code: str) -> str:
    return (code or "").strip()


def lookup_voucher_usage(db: Session, *, code: str) -> Optional[dict]:
    """
    Return quota/usage for an exact voucher code, or None if not found.

    Never includes customer identity, MACs, passwords, or secrets.
    Lookup is case-insensitive after trim; callers must use a generic 404.
    """
    wanted = _normalize_code(code)
    if not wanted:
        return None

    legacy = (
        db.query(Voucher)
        .filter(func.lower(Voucher.voucher_code) == wanted.lower())
        .first()
    )
    if legacy is not None:
        quota_mb = float(legacy.quota_gb or 0) * 1024.0
        used_mb = float(legacy.used_gb or 0) * 1024.0
        remaining_mb = float(legacy.remaining_gb or 0) * 1024.0
        return {
            "quota_mb": round(quota_mb, 3),
            "used_mb": round(used_mb, 3),
            "remaining_mb": round(remaining_mb, 3),
            "expires_at": None,
            "status": legacy.status or "unknown",
        }

    cred = (
        db.query(SubscriptionCredential)
        .filter(
            SubscriptionCredential.auth_kind == "voucher",
            (
                (func.lower(SubscriptionCredential.display_code) == wanted.lower())
                | (func.lower(SubscriptionCredential.provider_code) == wanted.lower())
            ),
        )
        .first()
    )
    if cred is None:
        return None

    sub = (
        db.query(Subscription)
        .filter(Subscription.id == cred.subscription_id)
        .first()
    )
    if sub is None:
        return None

    quota_mb = float(sub.quota_mb) if sub.quota_mb is not None else None
    used_mb = float(sub.used_mb or 0)
    if quota_mb is None:
        remaining_mb = None
    else:
        remaining_mb = float(sub.remaining_mb) if sub.remaining_mb is not None else (
            quota_mb - used_mb
        )

    return {
        "quota_mb": round(quota_mb, 3) if quota_mb is not None else None,
        "used_mb": round(used_mb, 3),
        "remaining_mb": round(remaining_mb, 3) if remaining_mb is not None else None,
        "expires_at": sub.ends_at,
        "status": sub.status or "unknown",
    }

"""Soft alerts for active subscriptions (quota thresholds + expiry approaching).

Hard cutoffs (exhausted / expired) stay in ``enforcement`` jobs. This module only
creates in-app notifications and never changes subscription status.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit import AuditEvent
from app.models.subscription import Subscription
from app.services.notifications import notify_and_audit


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass
class AlertStats:
    evaluated: int = 0
    quota_warnings: int = 0
    quota_critical: int = 0
    quota_danger: int = 0
    expiry_approaching: int = 0

    def as_dict(self) -> dict:
        return {
            "evaluated": self.evaluated,
            "quota_warnings": self.quota_warnings,
            "quota_critical": self.quota_critical,
            "quota_danger": self.quota_danger,
            "expiry_approaching": self.expiry_approaching,
        }


def _already_alerted(
    db: Session,
    *,
    subscription_id: int,
    event_type: str,
    since: Optional[datetime] = None,
) -> bool:
    """One soft alert per event type per subscription (within the current period)."""
    q = db.query(AuditEvent).filter(
        AuditEvent.action == f"notification.{event_type}",
        AuditEvent.entity_type == "subscription",
        AuditEvent.entity_id == str(subscription_id),
    )
    if since is not None:
        q = q.filter(AuditEvent.created_at >= since)
    return q.first() is not None


def quota_percent(subscription: Subscription) -> Optional[float]:
    if subscription.quota_mb is None or subscription.quota_mb <= 0:
        return None
    used = float(subscription.used_mb or 0)
    return (used / float(subscription.quota_mb)) * 100.0


def _quota_level(pct: float) -> Optional[str]:
    """Highest crossed threshold, using settings QUOTA_* values."""
    danger = float(settings.QUOTA_DANGER_THRESHOLD)
    critical = float(settings.QUOTA_CRITICAL_THRESHOLD)
    warning = float(settings.QUOTA_WARNING_THRESHOLD)
    if pct >= danger:
        return "danger"
    if pct >= critical:
        return "critical"
    if pct >= warning:
        return "warning"
    return None


_QUOTA_COPY = {
    "warning": (
        "quota_warning",
        "Data usage warning",
        "You have used {pct:.0f}% of your data allowance. Consider renewing before it runs out.",
    ),
    "critical": (
        "quota_critical",
        "Data usage critical",
        "You have used {pct:.0f}% of your data allowance. Access will stop when you hit 100%.",
    ),
    "danger": (
        "quota_danger",
        "Data almost finished",
        "You have used {pct:.0f}% of your data allowance. Renew soon to avoid an interruption.",
    ),
}


def maybe_notify_quota(db: Session, subscription: Subscription, stats: AlertStats) -> None:
    if subscription.status != "active":
        return
    pct = quota_percent(subscription)
    if pct is None:
        return
    level = _quota_level(pct)
    if level is None:
        return

    event_type, title, body_tmpl = _QUOTA_COPY[level]
    since = subscription.starts_at or subscription.created_at
    if _already_alerted(
        db, subscription_id=subscription.id, event_type=event_type, since=since
    ):
        return

    notify_and_audit(
        db,
        customer_id=subscription.customer_id,
        title=title,
        body=body_tmpl.format(pct=pct),
        event_type=event_type,
        actor_type="system",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"subscription_id": subscription.id, "pct": round(pct, 2), "level": level},
    )

    if level == "warning":
        stats.quota_warnings += 1
    elif level == "critical":
        stats.quota_critical += 1
    else:
        stats.quota_danger += 1


def maybe_notify_expiry_approaching(
    db: Session, subscription: Subscription, stats: AlertStats, *, now: datetime
) -> None:
    if subscription.status != "active" or not subscription.ends_at:
        return
    ends = _aware(subscription.ends_at)
    now = _aware(now)
    if ends <= now:
        return
    hours = float(getattr(settings, "EXPIRY_WARNING_HOURS", 24) or 24)
    window = timedelta(hours=hours)
    if ends - now > window:
        return

    event_type = "expiry_approaching"
    since = subscription.starts_at or subscription.created_at
    if _already_alerted(
        db, subscription_id=subscription.id, event_type=event_type, since=since
    ):
        return

    hours_left = max(1, int((ends - now).total_seconds() // 3600))
    notify_and_audit(
        db,
        customer_id=subscription.customer_id,
        title="Subscription ending soon",
        body=(
            f"Your access expires in about {hours_left} hour"
            f"{'' if hours_left == 1 else 's'}. Renew to stay online."
        ),
        event_type=event_type,
        actor_type="system",
        entity_type="subscription",
        entity_id=subscription.id,
        data={"subscription_id": subscription.id, "ends_at": ends.isoformat()},
    )
    stats.expiry_approaching += 1


def scan_and_alert(db: Session, *, now: Optional[datetime] = None) -> AlertStats:
    """Walk active subscriptions and emit soft alerts (idempotent)."""
    now = now or _utcnow()
    stats = AlertStats()
    subs = (
        db.query(Subscription)
        .filter(Subscription.status == "active")
        .order_by(Subscription.id)
        .all()
    )
    for sub in subs:
        stats.evaluated += 1
        maybe_notify_quota(db, sub, stats)
        maybe_notify_expiry_approaching(db, sub, stats, now=now)
    return stats

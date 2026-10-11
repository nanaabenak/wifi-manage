"""Soft subscription alerts: quota thresholds and expiry approaching.

Does not change subscription status — hard cutoffs stay in the enforcement jobs.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.jobs.base import JobResult
from app.services.subscription_alerts import scan_and_alert

ALERTS_JOB_NAME = "subscription_alerts"


def subscription_alerts_handler(db: Session) -> JobResult:
    stats = scan_and_alert(db)
    db.commit()
    return JobResult(
        rows_touched=(
            stats.quota_warnings
            + stats.quota_critical
            + stats.quota_danger
            + stats.expiry_approaching
        ),
        meta=stats.as_dict(),
    )

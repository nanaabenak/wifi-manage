"""Enforcement jobs: time expiry and quota exhaustion.

Split into two handlers because they answer different questions on different
clocks — expiry is a pure calendar sweep, quota depends on usage having been
updated — but both delegate to the same enforcement service so a subscription
cannot be cut off two different ways.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.jobs.base import JobResult
from app.services.enforcement import EnforcementReason, scan_and_enforce

EXPIRY_JOB_NAME = "subscription_expiry_scanner"
QUOTA_JOB_NAME = "quota_enforcer"


def expiry_scan_handler(db: Session) -> JobResult:
    stats = scan_and_enforce(db, only=EnforcementReason.EXPIRED)
    db.commit()
    return JobResult(rows_touched=stats.enforced, meta=stats.as_dict())


def quota_enforcer_handler(db: Session) -> JobResult:
    stats = scan_and_enforce(db, only=EnforcementReason.QUOTA_EXHAUSTED)
    db.commit()
    return JobResult(rows_touched=stats.enforced, meta=stats.as_dict())

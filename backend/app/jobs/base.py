"""Background job runner.

Every run is written to `job_runs` before and after execution, so operators can
answer "when did it last try, when did it last work, and what did it do" from
the database rather than from log scraping. Handlers never raise into the
scheduler: a failure is a recorded run, not a dead worker thread.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.models.job_run import JobRun

logger = logging.getLogger("app.jobs")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class JobResult:
    rows_touched: int = 0
    meta: dict[str, Any] = field(default_factory=dict)
    skipped_reason: Optional[str] = None


JobHandler = Callable[[Session], JobResult]


def run_job(
    db: Session,
    job_name: str,
    handler: JobHandler,
    *,
    raise_on_error: bool = False,
) -> JobRun:
    """Execute `handler` and record the attempt, its outcome, and its duration."""
    run = JobRun(job_name=job_name, status="running", started_at=_utcnow())
    db.add(run)
    db.commit()

    started = time.monotonic()
    try:
        result = handler(db)
    except Exception as exc:  # recorded, not swallowed
        db.rollback()
        run = db.query(JobRun).filter(JobRun.id == run.id).one()
        run.status = "failed"
        run.finished_at = _utcnow()
        run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
        run.meta = {"duration_ms": int((time.monotonic() - started) * 1000)}
        db.commit()
        logger.error(
            "jobs.failed job=%s error=%s", job_name, type(exc).__name__, exc_info=True
        )
        if raise_on_error:
            raise
        return run

    run.status = "succeeded"
    run.finished_at = _utcnow()
    run.rows_touched = result.rows_touched
    run.meta = {
        **result.meta,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "skipped_reason": result.skipped_reason,
    }
    db.commit()
    logger.info(
        "jobs.succeeded job=%s rows=%s skipped=%s",
        job_name,
        result.rows_touched,
        result.skipped_reason,
    )
    return run


def last_run(db: Session, job_name: str) -> Optional[JobRun]:
    return (
        db.query(JobRun)
        .filter(JobRun.job_name == job_name)
        .order_by(JobRun.started_at.desc(), JobRun.id.desc())
        .first()
    )


def last_success(db: Session, job_name: str) -> Optional[JobRun]:
    return (
        db.query(JobRun)
        .filter(JobRun.job_name == job_name, JobRun.status == "succeeded")
        .order_by(JobRun.started_at.desc(), JobRun.id.desc())
        .first()
    )


def recent_runs(db: Session, job_name: Optional[str] = None, limit: int = 20) -> list[JobRun]:
    query = db.query(JobRun)
    if job_name:
        query = query.filter(JobRun.job_name == job_name)
    return query.order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(limit).all()


def job_status(db: Session, job_name: str) -> dict[str, Any]:
    """Operational summary: last attempt, last success, counters, failures."""
    attempt = last_run(db, job_name)
    success = last_success(db, job_name)
    failures = (
        db.query(JobRun)
        .filter(JobRun.job_name == job_name, JobRun.status == "failed")
        .count()
    )
    meta = (success.meta if success else None) or {}
    return {
        "job_name": job_name,
        "last_attempt_at": attempt.started_at if attempt else None,
        "last_attempt_status": attempt.status if attempt else None,
        "last_success_at": success.started_at if success else None,
        "last_duration_ms": (attempt.meta or {}).get("duration_ms") if attempt else None,
        "last_error": attempt.error_message if attempt else None,
        "failure_count": failures,
        "records_processed": meta.get("records_processed", 0),
        "records_rejected": meta.get("records_rejected", 0),
        "skipped_reason": meta.get("skipped_reason"),
    }

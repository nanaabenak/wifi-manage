"""Background job architecture (DB-backed history, interval scheduler)."""

from app.jobs.base import (
    JobResult,
    job_status,
    last_run,
    last_success,
    recent_runs,
    run_job,
)
from app.jobs.handlers import HANDLERS, STA_SYNC_JOB
from app.jobs.scheduler import (
    IntervalScheduler,
    ScheduledJob,
    start_scheduler,
    stop_scheduler,
)

__all__ = [
    "HANDLERS",
    "STA_SYNC_JOB",
    "IntervalScheduler",
    "JobResult",
    "ScheduledJob",
    "job_status",
    "last_run",
    "last_success",
    "recent_runs",
    "run_job",
    "start_scheduler",
    "stop_scheduler",
]

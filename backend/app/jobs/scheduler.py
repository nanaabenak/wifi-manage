"""Interval scheduler for background jobs.

Deliberately boring: a daemon thread per process, DB-backed history, no Redis
and no Celery. `ARCHITECTURE.md` §4.6 calls for `job_runs` + `provider_outbox`
before introducing a broker.

The loop runs inside the API process but independently of any request, so
synchronization continues whether or not a customer has a browser open. It is
off unless `WORKER_ENABLED=true`.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Callable, Optional

from app.core.config import settings
from app.jobs.base import JobHandler, run_job
from app.jobs.handlers import (
    ALERTS_JOB_NAME,
    EXPIRY_JOB_NAME,
    QUOTA_JOB_NAME,
    STA_SYNC_JOB,
    expiry_scan_handler,
    quota_enforcer_handler,
    sta_sync_handler,
    subscription_alerts_handler,
)

logger = logging.getLogger("app.jobs.scheduler")


@dataclass
class ScheduledJob:
    name: str
    handler: JobHandler
    interval_seconds: Callable[[], int]


def default_jobs() -> list[ScheduledJob]:
    return [
        ScheduledJob(
            name=STA_SYNC_JOB,
            handler=sta_sync_handler,
            interval_seconds=lambda: max(10, settings.STA_SYNC_SECONDS),
        ),
        # Enforcement runs here, not in a request handler, so cutoff does not
        # wait for a customer to open the app.
        ScheduledJob(
            name=EXPIRY_JOB_NAME,
            handler=expiry_scan_handler,
            interval_seconds=lambda: max(10, settings.EXPIRY_SCAN_SECONDS),
        ),
        ScheduledJob(
            name=QUOTA_JOB_NAME,
            handler=quota_enforcer_handler,
            interval_seconds=lambda: max(10, settings.EXPIRY_SCAN_SECONDS),
        ),
        ScheduledJob(
            name=ALERTS_JOB_NAME,
            handler=subscription_alerts_handler,
            interval_seconds=lambda: max(10, settings.EXPIRY_SCAN_SECONDS),
        ),
    ]


class IntervalScheduler:
    def __init__(self, jobs: list[ScheduledJob], session_factory):
        self.jobs = jobs
        self.session_factory = session_factory
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def _loop(self, job: ScheduledJob) -> None:
        while not self._stop.is_set():
            # Interval is read every tick so it can be retuned without a restart.
            if self._stop.wait(job.interval_seconds()):
                return
            db = self.session_factory()
            try:
                run_job(db, job.name, job.handler)
            except Exception:  # never let a thread die on an unexpected error
                logger.exception("scheduler.tick_failed job=%s", job.name)
            finally:
                db.close()

    def start(self) -> None:
        if self._threads:
            return
        for job in self.jobs:
            thread = threading.Thread(
                target=self._loop, args=(job,), name=f"job-{job.name}", daemon=True
            )
            thread.start()
            self._threads.append(thread)
            logger.info(
                "scheduler.started job=%s interval=%ss",
                job.name,
                job.interval_seconds(),
            )

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=timeout)
        self._threads.clear()


_scheduler: Optional[IntervalScheduler] = None


def start_scheduler() -> Optional[IntervalScheduler]:
    """Called from the app lifespan; a no-op unless WORKER_ENABLED."""
    global _scheduler
    if not settings.WORKER_ENABLED:
        logger.info("scheduler.disabled WORKER_ENABLED=false")
        return None
    if _scheduler is not None:
        return _scheduler

    from app.db.session import SessionLocal

    _scheduler = IntervalScheduler(default_jobs(), SessionLocal)
    _scheduler.start()
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.stop()
        _scheduler = None

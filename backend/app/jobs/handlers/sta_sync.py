"""Ruijie client + traffic synchronization job."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.jobs.base import JobResult
from app.providers.network import CapabilityDisabled
from app.services.usage_sync import sync_clients_and_traffic

logger = logging.getLogger("app.jobs.sta_sync")

JOB_NAME = "ruijie_sta_sync"


def sta_sync_handler(db: Session) -> JobResult:
    """
    Pull online clients and their counters, map them to subscriptions, and
    refresh usage.

    A disabled capability is a recorded skip, not a failure: the run exists so
    operators can see the job is alive and see exactly why it did nothing.
    Provider and transport errors propagate so the run is recorded as failed.
    """
    if not settings.RUIJIE_ENABLED or not settings.RUIJIE_LIVE_STA_SYNC:
        return JobResult(
            skipped_reason=(
                "RUIJIE_ENABLED and RUIJIE_LIVE_STA_SYNC must both be true for "
                "live synchronization; manual import remains the usage source"
            ),
            meta={"ruijie_enabled": settings.RUIJIE_ENABLED},
        )

    try:
        stats = sync_clients_and_traffic(db)
    except CapabilityDisabled as exc:
        db.rollback()
        return JobResult(skipped_reason=str(exc))

    db.commit()
    return JobResult(rows_touched=stats.records_processed, meta=stats.as_dict())

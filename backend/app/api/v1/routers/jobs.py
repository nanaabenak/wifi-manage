"""Admin visibility and manual control for background jobs."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_admin, get_db
from app.core.errors import not_found
from app.jobs import base as job_base
from app.jobs.handlers import HANDLERS
from app.models.admin import AdminUser
from app.schemas.v15 import JobRunOut, JobStatusOut, TrafficRecordOut
from app.services import usage_sync as usage_sync_service

router = APIRouter(tags=["Jobs"])


@router.get("/admin/jobs", response_model=list[JobStatusOut])
def job_statuses(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return [job_base.job_status(db, name) for name in HANDLERS]


@router.get("/admin/jobs/runs", response_model=list[JobRunOut])
def job_runs(
    job_name: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    return job_base.recent_runs(db, job_name, limit)


@router.post("/admin/jobs/{job_name}/run", response_model=JobRunOut)
def run_job_now(
    job_name: str,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    """Trigger a job outside its schedule. The run is recorded like any other."""
    handler = HANDLERS.get(job_name)
    if handler is None:
        raise not_found("Job")
    return job_base.run_job(db, job_name, handler)


@router.get("/admin/traffic/unattributed", response_model=list[TrafficRecordOut])
def unattributed_traffic(
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    """Synced samples whose MAC matched no subscription."""
    return usage_sync_service.unattributed_traffic(db, limit=limit)


@router.get("/admin/jobs/config")
def job_config(_: AdminUser = Depends(get_current_admin)):
    return {
        "worker_enabled": settings.WORKER_ENABLED,
        "sta_sync_seconds": settings.STA_SYNC_SECONDS,
        "ruijie_enabled": settings.RUIJIE_ENABLED,
        "live_sta_sync": settings.RUIJIE_LIVE_STA_SYNC,
        "traffic_unit": settings.RUIJIE_TRAFFIC_UNIT,
        "traffic_unit_verified": usage_sync_service.traffic_unit_is_verified(),
    }

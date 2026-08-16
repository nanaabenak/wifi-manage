"""Job handlers. Each one is a plain function of a Session returning JobResult."""

from app.jobs.handlers.enforcement import (
    EXPIRY_JOB_NAME,
    QUOTA_JOB_NAME,
    expiry_scan_handler,
    quota_enforcer_handler,
)
from app.jobs.handlers.sta_sync import JOB_NAME as STA_SYNC_JOB
from app.jobs.handlers.sta_sync import sta_sync_handler

HANDLERS = {
    STA_SYNC_JOB: sta_sync_handler,
    EXPIRY_JOB_NAME: expiry_scan_handler,
    QUOTA_JOB_NAME: quota_enforcer_handler,
}

__all__ = [
    "HANDLERS",
    "EXPIRY_JOB_NAME",
    "QUOTA_JOB_NAME",
    "STA_SYNC_JOB",
    "expiry_scan_handler",
    "quota_enforcer_handler",
    "sta_sync_handler",
]

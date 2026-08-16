import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.db.init_db import init_db

from app.api.v1.routers.auth import router as auth_router
from app.api.v1.routers.clients import router as clients_router
from app.api.v1.routers.vouchers import router as vouchers_router
from app.api.v1.routers.traffic import router as traffic_router
from app.api.v1.routers.uploads import router as uploads_router
from app.api.v1.routers.customers import router as customers_router
from app.api.v1.routers.admin_customers import router as admin_customers_router
from app.api.v1.routers.plans import router as plans_router
from app.api.v1.routers.payments import router as payments_router
from app.api.v1.routers.subscriptions import router as subscriptions_router
from app.api.v1.routers.devices import router as devices_router
from app.api.v1.routers.usage import router as usage_router
from app.api.v1.routers.jobs import router as jobs_router
from app.api.v1.routers.accounting import router as accounting_router
from app.api.v1.routers.notifications import router as notifications_router
from app.api.v1.routers.audit_webhooks import (
    router_audit as audit_router,
    router_webhooks as webhooks_router,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan handler for app startup and shutdown."""
    logger.info("Starting Network Management Platform...")
    init_db()
    logger.info("Database initialized successfully.")

    from app.jobs.scheduler import start_scheduler, stop_scheduler

    start_scheduler()
    yield
    stop_scheduler()
    logger.info("Shutting down Network Management Platform...")


app = FastAPI(
    title="Network Management Platform",
    description="NetManager V1.00 + V1.5 API foundation",
    version="1.5.0-foundation",
    lifespan=lifespan,
)

_cors = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors
    or [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# V1.00
app.include_router(auth_router, prefix="/api/v1")
app.include_router(clients_router, prefix="/api/v1")
app.include_router(vouchers_router, prefix="/api/v1")
app.include_router(traffic_router, prefix="/api/v1")
app.include_router(uploads_router, prefix="/api/v1")

# V1.5
app.include_router(customers_router, prefix="/api/v1")
app.include_router(admin_customers_router, prefix="/api/v1")
app.include_router(plans_router, prefix="/api/v1")
app.include_router(payments_router, prefix="/api/v1")
app.include_router(subscriptions_router, prefix="/api/v1")
app.include_router(devices_router, prefix="/api/v1")
app.include_router(usage_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(accounting_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(webhooks_router, prefix="/api/v1")


@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "api_foundation": "1.5.0",
        "v100_compatible": True,
        "ruijie_enabled": settings.RUIJIE_ENABLED,
        "paystack_enabled": settings.PAYSTACK_ENABLED,
    }

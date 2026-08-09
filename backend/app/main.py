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
    yield
    logger.info("Shutting down Network Management Platform...")


app = FastAPI(
    title="Network Management Platform",
    description="Network voucher and traffic management system",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1")
app.include_router(clients_router, prefix="/api/v1")
app.include_router(vouchers_router, prefix="/api/v1")
app.include_router(traffic_router, prefix="/api/v1")
app.include_router(uploads_router, prefix="/api/v1")


@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "version": "1.0.0"}

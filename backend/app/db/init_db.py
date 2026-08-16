import logging

from sqlalchemy import inspect, text

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models.base import Base
from app.models.admin import AdminUser
# Ensure V1.5 metadata is registered for create_all / Alembic
import app.models  # noqa: F401

logger = logging.getLogger(__name__)


def _migrate_vouchers_schema() -> None:
    """Add voucher columns that create_all will not add to an existing SQLite table."""
    inspector = inspect(engine)
    if "vouchers" not in inspector.get_table_names():
        return

    existing = {col["name"] for col in inspector.get_columns("vouchers")}
    alterations = []
    if "client_name" not in existing:
        alterations.append(
            "ALTER TABLE vouchers ADD COLUMN client_name VARCHAR(255) NOT NULL DEFAULT ''"
        )
    if "amount" not in existing:
        alterations.append(
            "ALTER TABLE vouchers ADD COLUMN amount FLOAT NOT NULL DEFAULT 0.0"
        )
    if "mac_addresses" not in existing:
        alterations.append("ALTER TABLE vouchers ADD COLUMN mac_addresses TEXT")

    if not alterations:
        return

    with engine.begin() as conn:
        for sql in alterations:
            logger.info("Migrating vouchers schema: %s", sql)
            conn.execute(text(sql))


def init_db() -> None:
    """Initialize the database: create tables and seed admin."""
    logger.info("Initializing database...")

    Base.metadata.create_all(bind=engine)
    _migrate_vouchers_schema()
    logger.info("Database tables created.")

    db = SessionLocal()
    try:
        admin = db.query(AdminUser).filter(
            AdminUser.username == settings.DEFAULT_ADMIN_USERNAME
        ).first()

        if not admin:
            admin = AdminUser(
                username=settings.DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                role="admin",
                must_change_password=True,
            )
            db.add(admin)
            db.commit()
            logger.info(
                f"Default admin user created: {settings.DEFAULT_ADMIN_USERNAME}"
            )
        else:
            logger.info("Admin user already exists, skipping seed.")

    except Exception as e:
        db.rollback()
        logger.error(f"Error initializing database: {e}")
        raise
    finally:
        db.close()

    logger.info("Database initialization complete.")

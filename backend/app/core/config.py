from pydantic_settings import BaseSettings
from pathlib import Path
import os


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "sqlite:///./data/network_manager.db"

    # Security
    SECRET_KEY: str = "change-this-to-a-random-secret-key-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    ALGORITHM: str = "HS256"

    # OpenRouter AI
    OPENROUTER_API_KEY: str = ""
    DEFAULT_AI_MODEL: str = "deepseek/deepseek-chat"
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Paths
    BASE_DIR: str = str(Path(__file__).resolve().parent.parent.parent)
    DATA_DIR: str = ""
    UPLOAD_DIR: str = ""
    BACKUP_DIR: str = ""
    REPORTS_DIR: str = ""

    # Default Admin
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "admin123"

    # Quota Thresholds
    QUOTA_WARNING_THRESHOLD: float = 80.0
    QUOTA_CRITICAL_THRESHOLD: float = 90.0
    QUOTA_DANGER_THRESHOLD: float = 95.0

    # Import Settings
    IMPORT_CHUNK_SIZE: int = 5000

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": True,
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.DATA_DIR:
            self.DATA_DIR = os.path.join(self.BASE_DIR, "data")
        if not self.UPLOAD_DIR:
            self.UPLOAD_DIR = os.path.join(self.BASE_DIR, "uploads")
        if not self.BACKUP_DIR:
            self.BACKUP_DIR = os.path.join(self.DATA_DIR, "backups")
        if not self.REPORTS_DIR:
            self.REPORTS_DIR = os.path.join(self.DATA_DIR, "reports")

        # Create directories
        for d in [self.DATA_DIR, self.UPLOAD_DIR, self.BACKUP_DIR, self.REPORTS_DIR]:
            os.makedirs(d, exist_ok=True)


settings = Settings()

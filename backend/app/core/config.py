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

    # V1.5 feature flags (no network side effects at boot)
    APP_ENV: str = "development"
    RUIJIE_ENABLED: bool = False
    PAYSTACK_ENABLED: bool = False
    WORKER_ENABLED: bool = False
    OWNER_SHARE_PERCENT: float = 100.0
    DB_SSL_REQUIRE: bool = False
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Ruijie capability flags (lab-gated; defaults fail closed).
    # Custom codes stay off until RUIJIE_VERIFICATION.md test 3 passes: the
    # manual documents the format but not charset, length, or collisions.
    RUIJIE_CUSTOM_VOUCHER_CODES: bool = False
    RUIJIE_ACCOUNT_DELETE_REVOKE: bool = False
    RUIJIE_CLIENT_KICK: bool = False
    RUIJIE_LIVE_STA_SYNC: bool = False
    RUIJIE_TRUST_USED_QUOTA: bool = False
    RUIJIE_CLOUD_URL: str = "https://cloud-as.ruijienetworks.com"
    RUIJIE_APPID: str = ""
    RUIJIE_SECRET: str = ""
    RUIJIE_GROUP_ID: str = ""
    # Present in one manual example, absent from the parameter tables; sent
    # only when an operator sets it.
    RUIJIE_TENANT_ID: str = ""
    # Writes stay off until the lab checklist in RUIJIE_VERIFICATION.md passes.
    RUIJIE_ALLOW_MUTATIONS: bool = False
    # Background enforcement / sync intervals
    EXPIRY_SCAN_SECONDS: int = 60
    OUTBOX_POLL_SECONDS: int = 5

    # Client/traffic synchronization
    STA_SYNC_SECONDS: int = 120
    RUIJIE_SYNC_PAGE_SIZE: int = 100
    RUIJIE_SYNC_MAX_PAGES: int = 20
    # STA counter units are undocumented (RUIJIE_API_NOTES UNKNOWN #9). While
    # this is "unknown" samples are stored raw but contribute 0 MB — NetManager
    # will not guess a unit and bill customers on the guess.
    RUIJIE_TRAFFIC_UNIT: str = "unknown"

    RUIJIE_TIMEOUT_SECONDS: float = 15.0
    RUIJIE_CONNECT_TIMEOUT_SECONDS: float = 5.0
    RUIJIE_MAX_ATTEMPTS: int = 3
    RUIJIE_RETRY_BACKOFF_SECONDS: float = 0.5

    # Encrypts stored network credentials (Fernet key; required to provision)
    CREDENTIALS_FERNET_KEY: str = ""

    # Auth (V1.5)
    AUTH_RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60
    AUTH_LOGIN_ATTEMPTS: int = 20
    AUTH_REGISTER_ATTEMPTS: int = 20
    AUTH_PASSWORD_RESET_ATTEMPTS: int = 10
    PASSWORD_RESET_TOKEN_MINUTES: int = 30
    PASSWORD_MIN_LENGTH: int = 8

    # Paystack (secrets never exposed to frontend via this module)
    PAYSTACK_SECRET_KEY: str = ""
    PAYSTACK_PUBLIC_KEY: str = ""
    PAYSTACK_WEBHOOK_SECRET: str = ""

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

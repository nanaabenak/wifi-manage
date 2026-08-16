"""Network provider selection.

`RUIJIE_ENABLED` decides between the recording provider (outbox intents only)
and the live Ruijie Cloud provider. When the live provider is requested but not
configured, this raises instead of degrading to the recorder: silently falling
back from live synchronization to fake data is forbidden by `AGENT_RULES.md`.
"""

from __future__ import annotations

import logging
import threading
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.providers.network.base import NetworkAccessProvider
from app.providers.network.recording import RecordingNetworkProvider
from app.providers.network.ruijie.client import RuijieClientConfig
from app.providers.network.ruijie.errors import RuijieNotConfigured
from app.providers.network.ruijie.provider import RuijieCloudProvider

logger = logging.getLogger("app.providers.ruijie")

_lock = threading.Lock()
_live_provider: Optional[RuijieCloudProvider] = None


def ruijie_config_from_settings() -> RuijieClientConfig:
    """Build client config from environment-backed settings (never hardcoded)."""
    missing = [
        name
        for name, value in (
            ("RUIJIE_CLOUD_URL", settings.RUIJIE_CLOUD_URL),
            ("RUIJIE_APPID", settings.RUIJIE_APPID),
            ("RUIJIE_SECRET", settings.RUIJIE_SECRET),
        )
        if not value
    ]
    if missing:
        raise RuijieNotConfigured(
            "RUIJIE_ENABLED=true but missing: " + ", ".join(missing)
        )

    return RuijieClientConfig(
        base_url=settings.RUIJIE_CLOUD_URL,
        appid=settings.RUIJIE_APPID,
        secret=settings.RUIJIE_SECRET,
        group_id=settings.RUIJIE_GROUP_ID,
        tenant_id=settings.RUIJIE_TENANT_ID,
        timeout=settings.RUIJIE_TIMEOUT_SECONDS,
        connect_timeout=settings.RUIJIE_CONNECT_TIMEOUT_SECONDS,
        max_attempts=settings.RUIJIE_MAX_ATTEMPTS,
        backoff_base=settings.RUIJIE_RETRY_BACKOFF_SECONDS,
        allow_mutations=settings.RUIJIE_ALLOW_MUTATIONS,
        allow_account_delete=settings.RUIJIE_ACCOUNT_DELETE_REVOKE,
    )


def get_ruijie_provider() -> RuijieCloudProvider:
    """Process-wide live provider (one pooled HTTP client and token)."""
    global _live_provider
    with _lock:
        if _live_provider is None:
            _live_provider = RuijieCloudProvider.from_config(ruijie_config_from_settings())
            logger.info(
                "ruijie.provider_initialized mutations=%s account_delete=%s",
                settings.RUIJIE_ALLOW_MUTATIONS,
                settings.RUIJIE_ACCOUNT_DELETE_REVOKE,
            )
        return _live_provider


def reset_ruijie_provider() -> None:
    """Drop the cached provider (settings changes, tests, shutdown)."""
    global _live_provider
    with _lock:
        if _live_provider is not None:
            _live_provider.close()
        _live_provider = None


def get_network_provider(db: Session) -> NetworkAccessProvider:
    if not settings.RUIJIE_ENABLED:
        return RecordingNetworkProvider(db)
    return get_ruijie_provider()

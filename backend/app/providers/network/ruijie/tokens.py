"""Access token lifecycle (API Manual §2.1.1–§2.1.2).

The manual gives two expiry statements that it never reconciles: a 30-day
default lifetime and a 30-minute idle timeout counted from last access or
update (§1.4). Both are honored here by expiring on whichever comes first, and
the authoritative signal remains business `code == 4`, which callers surface as
`RuijieTokenExpiredError` so the token is refreshed and the call retried once.

Tokens and secrets are never logged.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from app.providers.network.ruijie import endpoints
from app.providers.network.ruijie.errors import (
    RuijieAuthError,
    RuijieError,
    RuijieNotConfigured,
    RuijieProtocolError,
)
from app.providers.network.ruijie.transport import RuijieTransport

logger = logging.getLogger("app.providers.ruijie")

IDLE_EXPIRY_SECONDS = 30 * 60
ABSOLUTE_EXPIRY_SECONDS = 30 * 24 * 60 * 60
# Renew slightly early so a call is not issued with a token about to lapse.
RENEW_MARGIN_SECONDS = 60


class TokenManager:
    def __init__(
        self,
        transport: RuijieTransport,
        *,
        appid: str,
        secret: str,
        idle_seconds: int = IDLE_EXPIRY_SECONDS,
        absolute_seconds: int = ABSOLUTE_EXPIRY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not appid or not secret:
            raise RuijieNotConfigured(
                "RUIJIE_APPID and RUIJIE_SECRET must be set (environment only)"
            )
        self._transport = transport
        self._appid = appid
        self._secret = secret
        self._idle = idle_seconds
        self._absolute = absolute_seconds
        self._clock = clock
        self._lock = threading.RLock()
        self._token: Optional[str] = None
        self._acquired_at: float = 0.0
        self._last_used_at: float = 0.0

    @property
    def has_token(self) -> bool:
        return self._token is not None

    def _is_stale(self) -> bool:
        if self._token is None:
            return True
        now = self._clock()
        idle_for = now - self._last_used_at
        age = now - self._acquired_at
        return (
            idle_for >= max(self._idle - RENEW_MARGIN_SECONDS, 0)
            or age >= max(self._absolute - RENEW_MARGIN_SECONDS, 0)
        )

    def _store(self, token: str) -> None:
        now = self._clock()
        self._token = token
        self._acquired_at = now
        self._last_used_at = now

    @staticmethod
    def _extract(body: dict) -> str:
        token = body.get("accessToken") or body.get("access_token")
        if not isinstance(token, str) or not token:
            raise RuijieProtocolError(
                "Ruijie token response did not contain `accessToken`"
            )
        return token

    def get(self) -> str:
        """Return a usable token, acquiring or refreshing when stale."""
        with self._lock:
            if self._token is not None and not self._is_stale():
                self._last_used_at = self._clock()
                return self._token
            if self._token is not None:
                try:
                    return self.refresh()
                except RuijieError:
                    logger.warning("ruijie.token_refresh_failed falling_back=acquire")
            return self.acquire()

    def acquire(self) -> str:
        """§2.1.1 — exchange AppID/Secret for a fresh access token."""
        with self._lock:
            response = self._transport.request(
                "POST",
                endpoints.ACCESS_TOKEN,
                endpoint_name="oauth.access_token",
                params={"token": endpoints.OAUTH_FIXED_TOKEN},
                json_body={"appid": self._appid, "secret": self._secret},
                idempotent=True,
            )
            token = self._extract(response.body)
            self._store(token)
            logger.info(
                "ruijie.token_acquired request_id=%s", response.meta.request_id
            )
            return token

    def refresh(self) -> str:
        """§2.1.2 — refresh in place; falls back to a full acquire on failure."""
        with self._lock:
            if self._token is None:
                return self.acquire()
            try:
                response = self._transport.request(
                    "GET",
                    endpoints.TOKEN_REFRESH,
                    endpoint_name="oauth.token_refresh",
                    params={
                        "appid": self._appid,
                        "secret": self._secret,
                        "access_token": self._token,
                    },
                    idempotent=True,
                )
            except RuijieAuthError:
                logger.warning("ruijie.token_refresh_rejected falling_back=acquire")
                self._token = None
                return self.acquire()

            token = self._extract(response.body)
            self._store(token)
            logger.info(
                "ruijie.token_refreshed request_id=%s", response.meta.request_id
            )
            return token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None
            self._acquired_at = 0.0
            self._last_used_at = 0.0

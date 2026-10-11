"""In-process fixed-window rate limiting for auth endpoints.

Single-instance protection only. Multi-instance deployments should add
an edge/proxy limiter or a shared store (documented in INFRASTRUCTURE.md).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from fastapi import Depends, Request

from app.core.config import settings
from app.core.errors import ServiceError, raise_http

_lock = threading.Lock()
_hits: dict[str, list[float]] = defaultdict(list)


def reset_rate_limits() -> None:
    """Clear all counters (used by tests and app startup)."""
    with _lock:
        _hits.clear()


def _client_key(request: Request, bucket: str) -> str:
    client = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client = forwarded.split(",")[0].strip()
    return f"{bucket}:{client}"


def check_rate_limit(
    key: str, *, limit: int, window_seconds: int, enabled: bool | None = None
) -> None:
    if enabled is None:
        enabled = settings.AUTH_RATE_LIMIT_ENABLED
    if not enabled or limit <= 0:
        return
    now = time.monotonic()
    cutoff = now - window_seconds
    with _lock:
        recent = [t for t in _hits[key] if t > cutoff]
        if len(recent) >= limit:
            recent.append(now)
            _hits[key] = recent
            raise ServiceError(
                "Too many attempts. Please wait and try again.",
                code="rate_limited",
                status_code=429,
            )
        recent.append(now)
        _hits[key] = recent


def rate_limit(
    bucket: str,
    *,
    limit_attr: str,
    window_attr: str,
    enabled_attr: str = "AUTH_RATE_LIMIT_ENABLED",
):
    """Dependency factory reading limits from settings at call time."""

    def _dep(request: Request) -> None:
        enabled = bool(getattr(settings, enabled_attr, True))
        limit = getattr(settings, limit_attr)
        window = getattr(settings, window_attr)
        try:
            check_rate_limit(
                _client_key(request, bucket),
                limit=limit,
                window_seconds=window,
                enabled=enabled,
            )
        except ServiceError as err:
            raise_http(err)

    return _dep


login_rate_limit = rate_limit(
    "auth_login",
    limit_attr="AUTH_LOGIN_ATTEMPTS",
    window_attr="AUTH_RATE_LIMIT_WINDOW_SECONDS",
)

register_rate_limit = rate_limit(
    "auth_register",
    limit_attr="AUTH_REGISTER_ATTEMPTS",
    window_attr="AUTH_RATE_LIMIT_WINDOW_SECONDS",
)

password_reset_rate_limit = rate_limit(
    "auth_password_reset",
    limit_attr="AUTH_PASSWORD_RESET_ATTEMPTS",
    window_attr="AUTH_RATE_LIMIT_WINDOW_SECONDS",
)

voucher_lookup_rate_limit = rate_limit(
    "voucher_lookup",
    limit_attr="VOUCHER_LOOKUP_ATTEMPTS",
    window_attr="VOUCHER_LOOKUP_WINDOW_SECONDS",
)

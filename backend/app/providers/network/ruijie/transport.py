"""HTTP transport for Ruijie Cloud: timeouts, safe retries, structured logging.

Retry policy is deliberately asymmetric:

* Idempotent (read) calls retry on transport failures, HTTP 5xx, and the
  documented transient business codes 7 (`API execute timeout`) and
  25 (`running`).
* Mutating calls are retried only when the request provably never reached the
  server (connect failure). Any other ambiguity raises
  `RuijieAmbiguousWriteError` so the caller reconciles instead of risking a
  duplicate — Ruijie documents no uniqueness or collision semantics for
  voucher/account creation.
"""

from __future__ import annotations

import logging
import random
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx

from app.providers.network.ruijie.errors import (
    RuijieAmbiguousWriteError,
    RuijieAuthError,
    RuijieError,
    RuijieProtocolError,
    RuijieTimeoutError,
    RuijieTransportError,
    error_for_code,
)
from app.providers.network.ruijie.models import RuijieResponse, SyncMeta
from app.providers.network.ruijie.sanitize import redact_url, sanitize

logger = logging.getLogger("app.providers.ruijie")


@dataclass
class TransportConfig:
    base_url: str
    timeout: float = 15.0
    connect_timeout: float = 5.0
    max_attempts: int = 3
    backoff_base: float = 0.5
    backoff_max: float = 8.0


class RuijieTransport:
    def __init__(
        self,
        config: TransportConfig,
        *,
        client: Optional[httpx.Client] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.config = config
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(config.timeout, connect=config.connect_timeout),
            follow_redirects=True,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "RuijieTransport":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def _url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return f"{self.config.base_url.rstrip('/')}{path}"

    def _backoff(self, attempt: int) -> float:
        delay = min(self.config.backoff_base * (2 ** (attempt - 1)), self.config.backoff_max)
        return delay * (0.5 + random.random() / 2)

    def _log(self, level: int, event: str, fields: dict[str, Any]) -> None:
        rendered = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
        logger.log(level, "%s %s", event, rendered, extra={"ruijie": fields})

    def request(
        self,
        method: str,
        path: str,
        *,
        endpoint_name: str,
        params: Optional[dict[str, Any]] = None,
        json_body: Any = None,
        access_token: Optional[str] = None,
        idempotent: bool,
    ) -> RuijieResponse:
        request_id = uuid.uuid4().hex[:12]
        url = self._url(path)
        query = dict(params or {})
        if access_token:
            query["access_token"] = access_token

        last_error: Optional[RuijieError] = None

        for attempt in range(1, self.config.max_attempts + 1):
            started = time.monotonic()
            base_fields = {
                "request_id": request_id,
                "endpoint": endpoint_name,
                "method": method.upper(),
                "url": redact_url(url),
                "attempt": attempt,
                "idempotent": idempotent,
            }
            try:
                response = self._client.request(
                    method,
                    url,
                    params=query,
                    json=json_body,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )
            except httpx.ConnectError as exc:
                # Never reached the server: safe to retry even for writes.
                duration = int((time.monotonic() - started) * 1000)
                last_error = RuijieTransportError(
                    f"Connection to Ruijie Cloud failed: {type(exc).__name__}",
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )
                self._log(
                    logging.WARNING,
                    "ruijie.connect_error",
                    {**base_fields, "duration_ms": duration, "error": type(exc).__name__},
                )
                if attempt < self.config.max_attempts:
                    self._sleep(self._backoff(attempt))
                    continue
                raise last_error
            except httpx.TimeoutException as exc:
                duration = int((time.monotonic() - started) * 1000)
                self._log(
                    logging.WARNING,
                    "ruijie.timeout",
                    {**base_fields, "duration_ms": duration, "error": type(exc).__name__},
                )
                if idempotent and attempt < self.config.max_attempts:
                    self._sleep(self._backoff(attempt))
                    continue
                if idempotent:
                    raise RuijieTimeoutError(
                        f"Ruijie Cloud timed out after {attempt} attempt(s)",
                        endpoint=endpoint_name,
                        request_id=request_id,
                        attempts=attempt,
                    )
                raise RuijieAmbiguousWriteError(
                    "Ruijie Cloud timed out during a mutating call; the change may "
                    "have been applied. Reconcile before retrying.",
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )
            except httpx.HTTPError as exc:
                duration = int((time.monotonic() - started) * 1000)
                self._log(
                    logging.WARNING,
                    "ruijie.transport_error",
                    {**base_fields, "duration_ms": duration, "error": type(exc).__name__},
                )
                if not idempotent:
                    raise RuijieAmbiguousWriteError(
                        f"Transport failure during a mutating call: {type(exc).__name__}",
                        endpoint=endpoint_name,
                        request_id=request_id,
                        attempts=attempt,
                    )
                last_error = RuijieTransportError(
                    f"Ruijie transport failure: {type(exc).__name__}",
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )
                if attempt < self.config.max_attempts:
                    self._sleep(self._backoff(attempt))
                    continue
                raise last_error

            duration = int((time.monotonic() - started) * 1000)
            status = response.status_code
            fields = {**base_fields, "http_status": status, "duration_ms": duration}

            if status >= 500:
                self._log(logging.WARNING, "ruijie.http_5xx", fields)
                if not idempotent:
                    raise RuijieAmbiguousWriteError(
                        f"Ruijie Cloud returned HTTP {status} on a mutating call",
                        http_status=status,
                        endpoint=endpoint_name,
                        request_id=request_id,
                        attempts=attempt,
                    )
                last_error = RuijieTransportError(
                    f"Ruijie Cloud returned HTTP {status}",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )
                if attempt < self.config.max_attempts:
                    self._sleep(self._backoff(attempt))
                    continue
                raise last_error

            if status in (401, 403):
                self._log(logging.ERROR, "ruijie.http_auth", fields)
                raise RuijieAuthError(
                    f"Ruijie Cloud rejected the request with HTTP {status}",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )

            if status != 200:
                self._log(logging.ERROR, "ruijie.http_unexpected", fields)
                raise RuijieProtocolError(
                    f"Unexpected HTTP {status} from Ruijie Cloud",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                )

            try:
                body = response.json()
            except ValueError:
                preview = (response.text or "")[:200]
                self._log(
                    logging.ERROR,
                    "ruijie.malformed_body",
                    {**fields, "preview": sanitize(preview)},
                )
                raise RuijieProtocolError(
                    "Ruijie Cloud returned a non-JSON body",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                    detail=preview,
                )

            if not isinstance(body, dict) or "code" not in body:
                self._log(logging.ERROR, "ruijie.malformed_envelope", fields)
                raise RuijieProtocolError(
                    "Ruijie Cloud response is missing the documented `code` field",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                    detail=sanitize(body) if isinstance(body, dict) else None,
                )

            try:
                code = int(body.get("code"))
            except (TypeError, ValueError):
                raise RuijieProtocolError(
                    "Ruijie Cloud returned a non-numeric `code`",
                    http_status=status,
                    endpoint=endpoint_name,
                    request_id=request_id,
                    attempts=attempt,
                    detail=sanitize(body),
                )

            msg = str(body.get("msg") or "")
            meta = SyncMeta(
                endpoint=endpoint_name,
                request_id=request_id,
                fetched_at=datetime.now(timezone.utc),
                attempts=attempt,
                duration_ms=duration,
                http_status=status,
                code=code,
            )

            if code == 0:
                self._log(logging.INFO, "ruijie.ok", {**fields, "code": code})
                return RuijieResponse(code=code, msg=msg, body=body, meta=meta)

            err = error_for_code(
                code,
                msg,
                endpoint=endpoint_name,
                request_id=request_id,
                http_status=status,
                attempts=attempt,
                detail=sanitize(body),
            )
            self._log(
                logging.WARNING if err.retryable else logging.ERROR,
                "ruijie.business_error",
                {**fields, "code": code, "msg": msg, "error": type(err).__name__},
            )
            if err.retryable and idempotent and attempt < self.config.max_attempts:
                last_error = err
                self._sleep(self._backoff(attempt))
                continue
            raise err

        raise last_error or RuijieTransportError(
            "Ruijie request failed with no recorded error",
            endpoint=endpoint_name,
            request_id=request_id,
        )

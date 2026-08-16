"""Normalized Ruijie error taxonomy.

Business outcomes arrive as JSON `code` values on HTTP 200 (API Manual §1.3,
Appendix). Transport problems and malformed payloads are normalized into the
same hierarchy so callers never inspect httpx or raw dicts.
"""

from __future__ import annotations

from typing import Any, Optional

from app.providers.network.base import ProviderError

# Appendix — Ruijie Cloud API Reference Manual V2.0.3
CODE_OK = 0
CODE_INVALID_APPID = 1
CODE_INVALID_PARAM = 2
CODE_INVALID_TOKEN = 3
CODE_TOKEN_EXPIRED = 4
CODE_UNAUTHORIZED = 5
CODE_EXECUTE_TIMEOUT = 7
CODE_RUNNING = 25
CODE_INTERNAL = -1002
CODE_LOGIN_FAILED = 1009

CODE_MESSAGES = {
    CODE_OK: "Success",
    CODE_INVALID_APPID: "Appid is invalid.",
    CODE_INVALID_PARAM: "Parameter value is invalid.",
    CODE_INVALID_TOKEN: "Token is invalid.",
    CODE_TOKEN_EXPIRED: "Token is overdued.",
    CODE_UNAUTHORIZED: "Unauthorized API access.",
    CODE_EXECUTE_TIMEOUT: "API execute timeout.",
    CODE_RUNNING: "running",
    CODE_INTERNAL: "service internal error",
    CODE_LOGIN_FAILED: "Login failed.",
}


class RuijieError(ProviderError):
    """Base class for every Ruijie provider failure."""

    retryable = False
    #: True when a mutating request may or may not have been applied upstream.
    ambiguous = False

    def __init__(
        self,
        message: str,
        *,
        code: Optional[int] = None,
        http_status: Optional[int] = None,
        endpoint: Optional[str] = None,
        request_id: Optional[str] = None,
        attempts: int = 1,
        detail: Any = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.endpoint = endpoint
        self.request_id = request_id
        self.attempts = attempts
        self.detail = detail

    def as_dict(self) -> dict[str, Any]:
        return {
            "error": type(self).__name__,
            "message": self.message,
            "code": self.code,
            "http_status": self.http_status,
            "endpoint": self.endpoint,
            "request_id": self.request_id,
            "attempts": self.attempts,
            "retryable": self.retryable,
            "ambiguous": self.ambiguous,
        }


class RuijieNotConfigured(RuijieError):
    """AppID/Secret/base URL missing, or the integration is flag-disabled."""


class RuijieMutationsDisabled(RuijieNotConfigured):
    """
    A write was attempted while `RUIJIE_ALLOW_MUTATIONS` is false.

    Defaults to false because no Ruijie operation is marked VERIFIED in
    `docs/v1.5/RUIJIE_CAPABILITY_MATRIX.md`; writes stay off until lab sign-off.
    """


class RuijieTransportError(RuijieError):
    """Connection reset, DNS failure, TLS error, or 5xx from the edge."""

    retryable = True


class RuijieTimeoutError(RuijieTransportError):
    """Connect/read timeout, or business code 7 (API execute timeout)."""


class RuijieProtocolError(RuijieError):
    """Non-JSON body, non-object body, or a response with no `code` field."""


class RuijieAuthError(RuijieError):
    """Bad AppID/secret, invalid token, or login failure (codes 1, 3, 1009)."""


class RuijieTokenExpiredError(RuijieAuthError):
    """Code 4 — the caller should refresh the token and retry once."""


class RuijiePermissionError(RuijieAuthError):
    """Code 5 — token valid but this API is not granted to the AppID."""


class RuijieParameterError(RuijieError):
    """Code 2 — deterministic caller error; retrying cannot help."""


class RuijieBusyError(RuijieError):
    """Code 25 — request accepted and still running upstream."""

    retryable = True


class RuijieServiceError(RuijieError):
    """Codes below -50 (e.g. -1002): Ruijie-internal failure."""

    retryable = True


class RuijieAmbiguousWriteError(RuijieError):
    """
    A mutating call failed without a definitive answer (timeout after send,
    or 5xx). The write may have been applied.

    Never auto-retried: no documented uniqueness/collision behavior exists for
    voucher `customerCreate` (RUIJIE_API_NOTES UNKNOWN #1), so a blind retry
    could duplicate. Callers must reconcile with a list/find query.
    """

    ambiguous = True


class RuijieCapabilityNotDocumented(RuijieError):
    """
    The requested capability has no endpoint in API Reference Manual V2.0.3.

    Raised without performing any HTTP call. See
    `docs/v1.5/RUIJIE_CAPABILITY_MATRIX.md` BLOCKERS.
    """

    def __init__(self, capability: str, blocker: str):
        super().__init__(
            f"Ruijie capability not documented: {capability}. {blocker}",
            endpoint=None,
        )
        self.capability = capability
        self.blocker = blocker


def error_for_code(
    code: int,
    msg: str,
    *,
    endpoint: str,
    request_id: str,
    http_status: Optional[int],
    attempts: int,
    detail: Any = None,
) -> RuijieError:
    """Map a documented business code onto the error hierarchy."""
    kwargs = {
        "code": code,
        "http_status": http_status,
        "endpoint": endpoint,
        "request_id": request_id,
        "attempts": attempts,
        "detail": detail,
    }
    text = msg or CODE_MESSAGES.get(code, "Unknown Ruijie response code")

    if code == CODE_TOKEN_EXPIRED:
        return RuijieTokenExpiredError(text, **kwargs)
    if code in (CODE_INVALID_APPID, CODE_INVALID_TOKEN, CODE_LOGIN_FAILED):
        return RuijieAuthError(text, **kwargs)
    if code == CODE_UNAUTHORIZED:
        return RuijiePermissionError(text, **kwargs)
    if code == CODE_INVALID_PARAM:
        return RuijieParameterError(text, **kwargs)
    if code == CODE_EXECUTE_TIMEOUT:
        return RuijieTimeoutError(text, **kwargs)
    if code == CODE_RUNNING:
        return RuijieBusyError(text, **kwargs)
    if code < -50:
        return RuijieServiceError(text, **kwargs)
    # code > 0 band: service logic problem the caller must handle.
    return RuijieError(text, **kwargs)

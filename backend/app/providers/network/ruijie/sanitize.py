"""Redaction helpers — Ruijie credentials must never reach logs or artifacts.

Mirrors `scripts/ruijie-tests/lib/sanitize.py`; kept separate because the lab
harness is intentionally not importable from the application.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_SECRET_KEY_RE = re.compile(
    r"(appid|secret|password|access_?token|token|authorization)", re.I
)
_BEARER_RE = re.compile(r"(Bearer\s+)\S+", re.I)
_QS_SECRET_RE = re.compile(
    r"([?&](?:access_token|token|secret|appid|password)=)[^&]+", re.I
)

REDACTED = "***REDACTED***"


def redact_url(url: str) -> str:
    """Ruijie sends tokens as query params (§1.5.2) — strip before logging."""
    return _QS_SECRET_RE.sub(rf"\1{REDACTED}", url)


def redact_value(key: str, value: Any) -> Any:
    if isinstance(value, str) and _SECRET_KEY_RE.search(key):
        return "" if not value else f"***REDACTED len={len(value)}***"
    return value


def sanitize(obj: Any, parent_key: str = "") -> Any:
    """Deep-copy `obj` with secret-looking keys and values redacted."""
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                out[k] = redact_value(str(k), v if isinstance(v, str) else str(type(v)))
            else:
                out[k] = sanitize(v, str(k))
        return out
    if isinstance(obj, list):
        return [sanitize(x, parent_key) for x in obj]
    if isinstance(obj, str):
        s = _BEARER_RE.sub(rf"\1{REDACTED}", obj)
        s = redact_url(s)
        if parent_key and _SECRET_KEY_RE.search(parent_key):
            return redact_value(parent_key, s)
        return s
    return copy.deepcopy(obj)

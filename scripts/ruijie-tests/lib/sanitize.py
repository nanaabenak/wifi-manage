"""Redact secrets before logging or writing verification artifacts."""

from __future__ import annotations

import copy
import re
from typing import Any

_SECRET_KEY_RE = re.compile(
    r"(appid|secret|password|access_?token|token|authorization)",
    re.I,
)
_BEARER_RE = re.compile(r"(Bearer\s+)\S+", re.I)
_QS_SECRET_RE = re.compile(
    r"([?&](?:access_token|token|secret|appid|password)=)[^&]+",
    re.I,
)


def redact_url(url: str) -> str:
    return _QS_SECRET_RE.sub(r"\1***REDACTED***", url)


def redact_value(key: str, value: Any) -> Any:
    if isinstance(value, str) and _SECRET_KEY_RE.search(key):
        if not value:
            return ""
        return f"***REDACTED len={len(value)}***"
    return value


def sanitize(obj: Any, parent_key: str = "") -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                out[k] = redact_value(str(k), v if isinstance(v, str) else str(type(v)))
            else:
                out[k] = sanitize(v, str(k))
        return out
    if isinstance(obj, list):
        return [sanitize(x, parent_key) for x in obj]
    if isinstance(obj, str):
        s = _BEARER_RE.sub(r"\1***REDACTED***", obj)
        s = redact_url(s)
        if parent_key and _SECRET_KEY_RE.search(parent_key):
            return redact_value(parent_key, s)
        return s
    return copy.deepcopy(obj)


def truncate(obj: Any, max_chars: int = 4000) -> Any:
    text = obj if isinstance(obj, str) else repr(obj)
    if len(text) <= max_chars:
        return obj
    if isinstance(obj, (dict, list)):
        return {"_truncated": True, "_preview": text[:max_chars] + "…"}
    return text[:max_chars] + "…"

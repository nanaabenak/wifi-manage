"""Voucher code formatting for §2.3.2 `customerCreate`.

The manual documents exactly one rule for the PathParam `code`: the format
`xxxx-xxxx` or `xxxx-xxxx-xxxx`. Charset, length limits, and collision
behavior are explicitly NOT DOCUMENTED (RUIJIE_API_NOTES UNKNOWN #1), so this
module stays conservative: lowercase alphanumerics only, in 4-character groups.

Derivation is deterministic — the same NetManager code always maps to the same
Ruijie code, which is what makes provisioning retries idempotent.
"""

from __future__ import annotations

import hashlib
import re

# Excludes visually ambiguous characters (0/o, 1/l) for codes customers retype.
ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"

DOCUMENTED_FORMAT = re.compile(r"^[A-Za-z0-9]{4}(-[A-Za-z0-9]{4}){1,2}$")


def is_documented_format(code: str) -> bool:
    """True when `code` matches the only format the manual documents."""
    return bool(DOCUMENTED_FORMAT.match(code or ""))


def format_voucher_code(source: str, *, groups: int = 2) -> str:
    """
    Map an arbitrary NetManager code onto `xxxx-xxxx` (or `xxxx-xxxx-xxxx`).

    A source that already consists of enough alphanumerics is regrouped as-is;
    otherwise the remainder is filled deterministically from a digest of the
    source so the mapping is stable across retries.
    """
    if groups not in (2, 3):
        raise ValueError("Ruijie documents only 2- or 3-group voucher codes")

    needed = groups * 4
    cleaned = re.sub(r"[^A-Za-z0-9]", "", source or "").lower()
    cleaned = "".join(c for c in cleaned if c in ALPHABET)

    if len(cleaned) < needed:
        digest = hashlib.sha256((source or "").encode("utf-8")).digest()
        filler = "".join(ALPHABET[b % len(ALPHABET)] for b in digest)
        cleaned = (cleaned + filler)[:needed]
    else:
        cleaned = cleaned[:needed]

    return "-".join(cleaned[i : i + 4] for i in range(0, needed, 4))

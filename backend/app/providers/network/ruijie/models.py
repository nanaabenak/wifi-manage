"""Normalized Ruijie payloads plus the synchronization metadata carried with them.

Field names follow the manual's response examples. Where the manual is
ambiguous (notably quota units and traffic counter units) the value is passed
through unconverted and flagged, so no caller can silently assume MB or bytes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

# §2.3 voucher status enum / §2.4.3 account status filter values
VOUCHER_STATUS = {1: "unused", 2: "in_use", 3: "expired"}
ACCOUNT_STATUS = {1: "not_activated", 2: "activated", 3: "expired"}


@dataclass(frozen=True)
class SyncMeta:
    """Provenance for anything read from or written to Ruijie."""

    endpoint: str
    request_id: str
    fetched_at: datetime
    attempts: int
    duration_ms: int
    http_status: Optional[int] = None
    code: Optional[int] = None
    page_index: Optional[int] = None
    page_size: Optional[int] = None
    total: Optional[int] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "endpoint": self.endpoint,
            "request_id": self.request_id,
            "fetched_at": self.fetched_at.isoformat(),
            "attempts": self.attempts,
            "duration_ms": self.duration_ms,
            "http_status": self.http_status,
            "code": self.code,
            "page_index": self.page_index,
            "page_size": self.page_size,
            "total": self.total,
        }


@dataclass(frozen=True)
class RuijieResponse:
    """A successful (`code == 0`) envelope."""

    code: int
    msg: str
    body: dict[str, Any]
    meta: SyncMeta


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first(row: dict[str, Any], *names: str) -> Any:
    """Manual tables and examples disagree on casing/aliases; accept both."""
    for name in names:
        if name in row and row[name] not in (None, ""):
            return row[name]
    return None


@dataclass
class VoucherRecord:
    uuid: Optional[str]
    code: Optional[str]
    status: Optional[int]
    status_label: Optional[str]
    profile_id: Optional[str]
    expiry_time: Optional[int]
    limit_clients: Optional[int]
    current_clients: Optional[int]
    max_clients: Optional[int]
    # Units are NOT verified: package quota is MB (§2.7.1) but voucher list
    # examples show bare integers. Blocker 11 — do not convert.
    quota_raw: Optional[float]
    used_quota_raw: Optional[float]
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "VoucherRecord":
        status = _as_int(_first(row, "status"))
        return cls(
            uuid=_first(row, "uuid"),
            code=_first(row, "codeNo", "voucherCode", "code"),
            status=status,
            status_label=VOUCHER_STATUS.get(status) if status is not None else None,
            profile_id=_first(row, "profileId"),
            expiry_time=_as_int(_first(row, "expiryTime")),
            limit_clients=_as_int(_first(row, "limitClients")),
            current_clients=_as_int(_first(row, "currentClients")),
            max_clients=_as_int(_first(row, "maxClients")),
            quota_raw=_as_float(_first(row, "quota")),
            used_quota_raw=_as_float(_first(row, "usedQuota")),
            raw=row,
        )


@dataclass
class AccountRecord:
    uuid: Optional[str]
    username: Optional[str]
    status: Optional[int]
    status_label: Optional[str]
    profile_id: Optional[str]
    expiry_time: Optional[int]
    current_clients: Optional[int]
    max_clients: Optional[int]
    quota_raw: Optional[float]
    used_quota_raw: Optional[float]
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "AccountRecord":
        status = _as_int(_first(row, "status"))
        # §2.4.3 examples return cleartext passwords; never keep them.
        safe = {k: v for k, v in row.items() if k.lower() != "password"}
        return cls(
            uuid=_first(row, "uuid"),
            username=_first(row, "username", "name"),
            status=status,
            status_label=ACCOUNT_STATUS.get(status) if status is not None else None,
            profile_id=_first(row, "profileId"),
            expiry_time=_as_int(_first(row, "expiryTime")),
            current_clients=_as_int(_first(row, "currentClients")),
            max_clients=_as_int(_first(row, "maxClients")),
            quota_raw=_as_float(_first(row, "quotalimit", "quota")),
            used_quota_raw=_as_float(_first(row, "usedQuota")),
            raw=safe,
        )


@dataclass
class ClientRecord:
    mac: Optional[str]
    ip: Optional[str]
    username: Optional[str]
    ssid: Optional[str]
    device_sn: Optional[str]
    online_time: Optional[int]
    # Counter units are undocumented (blocker 11) — reported as returned.
    up_raw: Optional[float]
    down_raw: Optional[float]
    total_raw: Optional[float]
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "ClientRecord":
        return cls(
            mac=_first(row, "mac"),
            ip=_first(row, "userIp", "ip"),
            username=_first(row, "userName", "username"),
            ssid=_first(row, "ssid"),
            device_sn=_first(row, "sn", "linkedDevice"),
            online_time=_as_int(_first(row, "onlineTime")),
            up_raw=_as_float(_first(row, "wifiUp", "flowUp")),
            down_raw=_as_float(_first(row, "wifiDown", "flowDown")),
            total_raw=_as_float(_first(row, "wifiUpDown", "flowUpDown")),
            raw=row,
        )


@dataclass
class Page:
    """A single page of records plus its provenance."""

    items: list[Any]
    meta: SyncMeta
    total: Optional[int] = None
    fetched_at: datetime = field(default_factory=_utcnow)

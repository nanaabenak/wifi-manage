from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.traffic import TrafficLog


def normalize_mac_address(value: str | None) -> str | None:
    if not value:
        return None
    return value.lower().replace(":", "").replace(".", "").replace("-", "").strip()


def _mac_equals_filter(column, normalized: str):
    """Same MAC normalization used by Traffic Log analytics."""
    return (
        func.replace(
            func.replace(func.replace(func.lower(column), ":", ""), ".", ""),
            "-",
            "",
        )
        == normalized
    )


def calculate_mac_usage_mb(
    db: Session,
    mac_address: str | None,
    client_id: int | None = None,
    start_date: date | None = None,
) -> float:
    """Sum traffic_mb for a MAC (and optionally a client), matching Traffic Log analytics."""
    if not mac_address and client_id is None:
        return 0.0

    normalized_mac = normalize_mac_address(mac_address)
    query = db.query(func.coalesce(func.sum(TrafficLog.traffic_mb), 0.0))

    if normalized_mac and client_id is not None:
        # Prefer exact MAC match when both are provided (voucher path uses MAC only)
        query = query.filter(_mac_equals_filter(TrafficLog.mac_address, normalized_mac))
    elif normalized_mac:
        query = query.filter(_mac_equals_filter(TrafficLog.mac_address, normalized_mac))
    elif client_id is not None:
        query = query.filter(TrafficLog.client_id == client_id)

    if start_date is not None:
        query = query.filter(
            TrafficLog.online_time >= datetime.combine(start_date, datetime.min.time())
        )

    result = query.scalar()
    return float(result or 0.0)


def calculate_voucher_usage_mb(
    db: Session,
    voucher_start_date: date | None,
    mac_addresses: list[str] | None,
    client_id: int | None = None,
) -> float:
    """Sum usage across unique MAC addresses from voucher start_date onward."""
    if not mac_addresses and client_id is None:
        return 0.0

    total_mb = 0.0
    seen_macs: set[str] = set()
    for mac_address in mac_addresses or []:
        normalized_mac = normalize_mac_address(mac_address)
        if not normalized_mac or normalized_mac in seen_macs:
            continue
        seen_macs.add(normalized_mac)
        total_mb += calculate_mac_usage_mb(
            db, mac_address, client_id=None, start_date=voucher_start_date
        )

    if client_id is not None and not mac_addresses:
        return calculate_mac_usage_mb(
            db, None, client_id=client_id, start_date=voucher_start_date
        )

    return total_mb

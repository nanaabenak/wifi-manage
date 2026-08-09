from typing import List, Optional, Tuple
from datetime import datetime, timedelta

from sqlalchemy import func, or_, and_
from sqlalchemy.orm import Session

from app.models.traffic import TrafficLog
from app.models.client import Client


def get_traffic_log(db: Session, log_id: int) -> Optional[TrafficLog]:
    return db.query(TrafficLog).filter(TrafficLog.id == log_id).first()


def get_traffic_logs(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    client_id: Optional[int] = None,
    username: Optional[str] = None,
    mac_address: Optional[str] = None,
    ssid: Optional[str] = None,
    access_point: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    unmatched_only: bool = False,
    search: Optional[str] = None,
) -> Tuple[List[TrafficLog], int]:
    query = db.query(TrafficLog)

    if client_id:
        query = query.filter(TrafficLog.client_id == client_id)
    if username:
        query = query.filter(TrafficLog.username.ilike(f"%{username}%"))
    if mac_address:
        query = query.filter(TrafficLog.mac_address.ilike(f"%{mac_address}%"))
    if ssid:
        query = query.filter(TrafficLog.ssid == ssid)
    if access_point:
        query = query.filter(TrafficLog.access_point == access_point)
    if start_date:
        query = query.filter(TrafficLog.online_time >= start_date)
    if end_date:
        query = query.filter(TrafficLog.online_time <= end_date)
    if unmatched_only:
        query = query.filter(TrafficLog.client_id.is_(None))
    if search:
        search_filter = f"%{search}%"
        query = query.filter(
            or_(
                TrafficLog.username.ilike(search_filter),
                TrafficLog.mac_address.ilike(search_filter),
                TrafficLog.ip_address.ilike(search_filter),
                TrafficLog.ssid.ilike(search_filter),
                TrafficLog.access_point.ilike(search_filter),
            )
        )

    total = query.count()
    logs = query.order_by(TrafficLog.online_time.desc()).offset(skip).limit(limit).all()
    return logs, total


def get_traffic_analytics(
    db: Session,
    group_by: str = "daily",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    client_id: Optional[int] = None,
    mac_address: Optional[str] = None,
) -> List[dict]:
    """Get aggregated traffic data."""

    def _normalize_mac(value: str) -> str:
        return value.lower().replace(':', '').replace('.', '').replace('-', '').strip()

    def _mac_filter(column, value: str):
        normalized = _normalize_mac(value)
        return func.replace(
            func.replace(
                func.replace(func.lower(column), ':', ''),
                '.', ''
            ),
            '-', ''
        ) == normalized

    # Special case: return just the total
    if group_by == "total":
        q = db.query(
            func.coalesce(func.sum(TrafficLog.traffic_mb), 0.0).label("total_mb"),
            func.count(TrafficLog.id).label("record_count"),
        )
        if client_id:
            q = q.filter(TrafficLog.client_id == client_id)
        if mac_address:
            q = q.filter(_mac_filter(TrafficLog.mac_address, mac_address))
        if start_date:
            q = q.filter(TrafficLog.online_time >= start_date)
        if end_date:
            q = q.filter(TrafficLog.online_time <= end_date)
        r = q.one()
        return {"total_mb": round(float(r.total_mb), 2), "record_count": int(r.record_count)}

    query = db.query(
        func.date(TrafficLog.online_time).label("date"),
        func.sum(TrafficLog.traffic_mb).label("total_mb"),
        func.count(TrafficLog.id).label("record_count"),
    )

    if client_id:
        query = query.filter(TrafficLog.client_id == client_id)
    if mac_address:
        query = query.filter(_mac_filter(TrafficLog.mac_address, mac_address))
    if start_date:
        query = query.filter(TrafficLog.online_time >= start_date)
    if end_date:
        query = query.filter(TrafficLog.online_time <= end_date)

    query = query.group_by(func.date(TrafficLog.online_time))
    query = query.order_by(func.date(TrafficLog.online_time))

    results = query.all()
    return [
        {
            "label": str(r.date) if r.date else "Unknown",
            "value": round(float(r.total_mb or 0), 2),
            "extra": str(r.record_count),
        }
        for r in results
    ]


def get_top_consumers(
    db: Session,
    limit: int = 10,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> List[dict]:
    """Get top bandwidth consumers."""
    query = db.query(
        TrafficLog.client_id,
        TrafficLog.username,
        func.sum(TrafficLog.traffic_mb).label("total_mb"),
        func.count(TrafficLog.id).label("session_count"),
    ).filter(TrafficLog.client_id.isnot(None))

    if start_date:
        query = query.filter(TrafficLog.online_time >= start_date)
    if end_date:
        query = query.filter(TrafficLog.online_time <= end_date)

    query = query.group_by(TrafficLog.client_id, TrafficLog.username)
    query = query.order_by(func.sum(TrafficLog.traffic_mb).desc())
    query = query.limit(limit)

    results = query.all()
    return [
        {
            "label": r.username or f"Client #{r.client_id}",
            "value": round(float(r.total_mb or 0), 2),
            "extra": str(r.session_count),
        }
        for r in results
    ]


def get_usage_by_ap(db: Session) -> List[dict]:
    """Get usage grouped by access point."""
    results = db.query(
        TrafficLog.access_point,
        func.sum(TrafficLog.traffic_mb).label("total_mb"),
        func.count(TrafficLog.id).label("count"),
    ).filter(
        TrafficLog.access_point.isnot(None)
    ).group_by(
        TrafficLog.access_point
    ).order_by(
        func.sum(TrafficLog.traffic_mb).desc()
    ).all()

    return [
        {"label": r.access_point or "Unknown", "value": round(float(r.total_mb or 0), 2), "extra": str(r.count)}
        for r in results
    ]


def get_usage_by_ssid(db: Session) -> List[dict]:
    """Get usage grouped by SSID."""
    results = db.query(
        TrafficLog.ssid,
        func.sum(TrafficLog.traffic_mb).label("total_mb"),
        func.count(TrafficLog.id).label("count"),
    ).filter(
        TrafficLog.ssid.isnot(None)
    ).group_by(
        TrafficLog.ssid
    ).order_by(
        func.sum(TrafficLog.traffic_mb).desc()
    ).all()

    return [
        {"label": r.ssid or "Unknown", "value": round(float(r.total_mb or 0), 2), "extra": str(r.count)}
        for r in results
    ]


def match_traffic_to_client(db: Session, traffic_id: int, client_id: int) -> Optional[TrafficLog]:
    """Manually match an unmatched traffic record to a client."""
    log = get_traffic_log(db, traffic_id)
    if not log:
        return None
    log.client_id = client_id
    db.commit()
    db.refresh(log)
    return log


def get_bandwidth_for_period(
    db: Session,
    start: datetime,
    end: datetime,
) -> float:
    """Get total bandwidth for a time period in MB."""
    result = db.query(
        func.coalesce(func.sum(TrafficLog.traffic_mb), 0.0)
    ).filter(
        and_(
            TrafficLog.online_time >= start,
            TrafficLog.online_time <= end,
        )
    ).scalar()
    return float(result)

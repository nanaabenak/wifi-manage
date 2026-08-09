import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.crud.traffic import (
    get_traffic_logs, get_traffic_analytics, get_top_consumers,
    get_usage_by_ap, get_usage_by_ssid, match_traffic_to_client,
)
from app.schemas.schemas import TrafficMatchRequest, MessageResponse

router = APIRouter(prefix="/traffic", tags=["Traffic"])


@router.get("")
def list_traffic(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    client_id: Optional[int] = None,
    username: Optional[str] = None,
    mac_address: Optional[str] = None,
    ssid: Optional[str] = None,
    access_point: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    skip = (page - 1) * page_size
    logs, total = get_traffic_logs(
        db, skip, page_size, client_id, username, mac_address,
        ssid, access_point, start_date, end_date, False, search,
    )
    return {
        "items": [
            {
                "id": l.id, "client_id": l.client_id, "device_id": l.device_id,
                "username": l.username, "mac_address": l.mac_address,
                "ip_address": l.ip_address, "ssid": l.ssid,
                "access_point": l.access_point,
                "online_time": l.online_time, "offline_time": l.offline_time,
                "duration": l.duration, "traffic_mb": l.traffic_mb,
                "created_at": l.created_at,
            }
            for l in logs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.get("/unmatched")
def list_unmatched(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    skip = (page - 1) * page_size
    logs, total = get_traffic_logs(
        db, skip, page_size, unmatched_only=True, search=search,
    )
    return {
        "items": [
            {
                "id": l.id, "username": l.username, "mac_address": l.mac_address,
                "ip_address": l.ip_address, "ssid": l.ssid,
                "access_point": l.access_point,
                "online_time": l.online_time, "offline_time": l.offline_time,
                "duration": l.duration, "traffic_mb": l.traffic_mb,
            }
            for l in logs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.post("/unmatched/{traffic_id}/match", response_model=MessageResponse)
def manual_match(
    traffic_id: int,
    request: TrafficMatchRequest,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    result = match_traffic_to_client(db, traffic_id, request.client_id)
    if not result:
        raise HTTPException(status_code=404, detail="Traffic record not found")
    return {"message": "Traffic record matched", "success": True}


@router.get("/analytics")
def analytics(
    group_by: str = "daily",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    client_id: Optional[int] = None,
    mac_address: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    return get_traffic_analytics(db, group_by, start_date, end_date, client_id, mac_address)


@router.get("/top-consumers")
def top_consumers(
    limit: int = Query(10, ge=1, le=100),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    return get_top_consumers(db, limit, start_date, end_date)


@router.get("/by-ap")
def by_access_point(
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    return get_usage_by_ap(db)


@router.get("/by-ssid")
def by_ssid(
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    return get_usage_by_ssid(db)

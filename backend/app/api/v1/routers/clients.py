import math
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.crud.clients import (
    create_client,
    delete_client,
    get_client,
    get_clients_with_stats,
    update_client,
    bulk_edit_clients,
)
from app.schemas.schemas import (
    ClientCreate,
    ClientUpdate,
    ClientResponse,
    BulkEditRequest,
    AddIPsRequest,
    PaginatedResponse,
    MessageResponse,
)

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.get("")
def list_clients(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    auth_method: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "username",
    sort_order: str = "asc",
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """List clients with pagination, search, and filters."""
    skip = (page - 1) * page_size
    clients, total = get_clients_with_stats(
        db, skip, page_size, search, auth_method, status, sort_by, sort_order
    )
    return {
        "items": clients,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.get("/account-users")
def list_account_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "username",
    sort_order: str = "asc",
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """List only account-authenticated users."""
    skip = (page - 1) * page_size
    clients, total = get_clients_with_stats(
        db, skip, page_size, search, "account", status, sort_by, sort_order
    )
    return {
        "items": clients,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.get("/voucher-users")
def list_voucher_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "username",
    sort_order: str = "asc",
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """List only voucher-authenticated users."""
    skip = (page - 1) * page_size
    clients, total = get_clients_with_stats(
        db, skip, page_size, search, "voucher", status, sort_by, sort_order
    )
    return {
        "items": clients,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.get("/{client_id}")
def get_client_detail(
    client_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Get client details with devices."""
    client = get_client(db, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    from app.crud.clients import get_client_usage, get_client_device_count
    return {
        "id": client.id,
        "username": client.username,
        "full_name": client.full_name,
        "auth_method": client.auth_method,
        "status": client.status,
        "mac_address": client.mac_address,
        "ip_address": client.ip_address,
        "device_serial_number": client.device_serial_number,
        "phone_number": client.phone_number,
        "notes": client.notes,
        "created_at": client.created_at,
        "updated_at": client.updated_at,
        "device_count": get_client_device_count(db, client.id),
        "total_usage_mb": get_client_usage(db, client.id),
        "devices": [
            {
                "id": d.id, "mac_address": d.mac_address,
                "ip_address": d.ip_address, "device_name": d.device_name,
                "first_seen": d.first_seen, "last_seen": d.last_seen,
            }
            for d in client.devices
        ],
    }


@router.post("")
def create_new_client(
    client_data: ClientCreate,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Create a new client. If auth_method='voucher' and quota_gb is set, auto-creates a voucher."""
    from app.crud.clients import get_client_by_username
    if get_client_by_username(db, client_data.username):
        raise HTTPException(status_code=400, detail="Username already exists")
    client = create_client(db, client_data)

    # Add additional IP addresses as devices
    if client_data.additional_ips:
        from app.models.device import Device
        for ip in client_data.additional_ips:
            ip = ip.strip()
            if ip:
                device = Device(
                    client_id=client.id,
                    ip_address=ip,
                    mac_address="",
                    first_seen=datetime.utcnow(),
                    last_seen=datetime.utcnow(),
                )
                db.add(device)
        db.commit()

    # Auto-create voucher for voucher-type clients
    if client_data.auth_method and client_data.auth_method.lower() == "voucher" and client_data.quota_gb:
        from app.models.voucher import Voucher
        voucher = Voucher(
            voucher_code=f"V-{client.username}",
            assigned_client_id=client.id,
            quota_gb=client_data.quota_gb,
            remaining_gb=client_data.quota_gb,
            status="active",
        )
        voucher.recalculate()
        db.add(voucher)
        db.commit()

    return {
        "id": client.id,
        "username": client.username,
        "full_name": client.full_name,
        "auth_method": client.auth_method,
        "status": client.status,
        "mac_address": client.mac_address,
        "ip_address": client.ip_address,
        "device_serial_number": client.device_serial_number,
        "phone_number": client.phone_number,
        "notes": client.notes,
        "created_at": client.created_at,
        "updated_at": client.updated_at,
        "device_count": 0,
        "total_usage_mb": 0.0,
    }


@router.put("/{client_id}", response_model=ClientResponse)
def update_existing_client(
    client_id: int,
    client_data: ClientUpdate,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Update an existing client."""
    client = update_client(db, client_id, client_data)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


@router.patch("/{client_id}/add-ips")
def add_ips_to_client(
    client_id: int,
    request: AddIPsRequest,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Add additional IP addresses to an existing client via the devices table."""
    client = get_client(db, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    from app.models.device import Device
    added = 0
    for ip in request.ip_addresses:
        ip = ip.strip()
        if not ip:
            continue
        existing = db.query(Device).filter(
            Device.client_id == client_id,
            Device.ip_address == ip,
        ).first()
        if not existing:
            device = Device(
                client_id=client_id,
                ip_address=ip,
                mac_address="",
                first_seen=datetime.utcnow(),
                last_seen=datetime.utcnow(),
            )
            db.add(device)
            added += 1

    db.commit()
    return {"message": f"{added} IP address(es) added", "success": True}


@router.get("/{client_id}/devices")
def get_client_devices(
    client_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Get all devices/IPs linked to a client."""
    client = get_client(db, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    from app.models.device import Device
    devices = db.query(Device).filter(Device.client_id == client_id).all()
    return [
        {
            "id": d.id,
            "mac_address": d.mac_address,
            "ip_address": d.ip_address,
            "device_name": d.device_name,
            "first_seen": d.first_seen,
            "last_seen": d.last_seen,
        }
        for d in devices
    ]


@router.delete("/{client_id}", response_model=MessageResponse)
def delete_existing_client(
    client_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Delete a client."""
    if not delete_client(db, client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return {"message": "Client deleted successfully", "success": True}


@router.post("/bulk-edit", response_model=MessageResponse)
def bulk_edit(
    request: BulkEditRequest,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Bulk edit clients."""
    count = bulk_edit_clients(db, request.client_ids, request.status, request.auth_method)
    return {"message": f"{count} clients updated", "success": True}

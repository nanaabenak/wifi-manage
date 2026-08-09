from typing import List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.device import Device
from app.models.traffic import TrafficLog
from app.schemas.schemas import ClientCreate, ClientUpdate
# pyrefly: ignore [missing-import]
from fastapi import HTTPException

def get_client(db: Session, client_id: int) -> Optional[Client]:
    """Get a single client by ID."""
    return db.query(Client).filter(Client.id == client_id).first()


def get_client_by_username(db: Session, username: str) -> Optional[Client]:
    """Get a client by username."""
    return db.query(Client).filter(Client.username == username).first()


def get_client_by_mac(db: Session, mac_address: str) -> Optional[Client]:
    """Get a client by MAC address."""
    return db.query(Client).filter(Client.mac_address == mac_address).first()


def get_clients(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    auth_method: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "username",
    sort_order: str = "asc",
) -> Tuple[List[Client], int]:
    """Get paginated list of clients with search and filters."""
    query = db.query(Client)

    # Search across multiple fields
    if search:
        search_filter = f"%{search}%"
        query = query.filter(
            or_(
                Client.username.ilike(search_filter),
                Client.full_name.ilike(search_filter),
                Client.mac_address.ilike(search_filter),
                Client.ip_address.ilike(search_filter),
                Client.phone_number.ilike(search_filter),
            )
        )

    # Filters
    if auth_method:
        query = query.filter(Client.auth_method == auth_method)
    if status:
        query = query.filter(Client.status == status)

    # Total count before pagination
    total = query.count()

    # Sorting
    sort_column = getattr(Client, sort_by, Client.username)
    if sort_order == "desc":
        query = query.order_by(sort_column.desc())
    else:
        query = query.order_by(sort_column.asc())

    # Pagination
    clients = query.offset(skip).limit(limit).all()

    return clients, total


# def create_client(db: Session, client_data: ClientCreate) -> Client:
#     """Create a new client."""
#     client = Client(**client_data.model_dump())
#     db.add(client)
#     db.commit()
#     db.refresh(client)
#     return client


def create_client(db: Session, client_data: ClientCreate) -> Client:
    existing = (
        db.query(Client)
        .filter(Client.username == client_data.username)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Client '{client_data.username}' already exists"
        )

    client = Client(**client_data.model_dump())
    db.add(client)
    db.commit()
    db.refresh(client)

    return client

def update_client(
    db: Session, client_id: int, client_data: ClientUpdate
) -> Optional[Client]:
    """Update an existing client."""
    client = get_client(db, client_id)
    if not client:
        return None

    update_data = client_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(client, field, value)

    db.commit()
    db.refresh(client)
    return client


def delete_client(db: Session, client_id: int) -> bool:
    """Delete a client."""
    client = get_client(db, client_id)
    if not client:
        return False

    db.delete(client)
    db.commit()
    return True


def bulk_edit_clients(
    db: Session,
    client_ids: List[int],
    status: Optional[str] = None,
    auth_method: Optional[str] = None,
) -> int:
    """Bulk edit clients' status or auth method."""
    query = db.query(Client).filter(Client.id.in_(client_ids))
    update_data = {}
    if status is not None:
        update_data["status"] = status
    if auth_method is not None:
        update_data["auth_method"] = auth_method

    if not update_data:
        return 0

    count = query.update(update_data, synchronize_session="fetch")
    db.commit()
    return count


def _normalize_mac_address(value: str) -> str:
    return value.lower().replace(':', '').replace('.', '').replace('-', '').strip()


def _normalized_mac_expression(column):
    return func.replace(
        func.replace(
            func.replace(func.lower(column), ':', ''),
            '.', ''
        ),
        '-', ''
    )


def get_client_usage(db: Session, client_id: int) -> float:
    """Get total traffic usage for a client in MB, including all known MACs."""
    client = get_client(db, client_id)
    if not client:
        return 0.0

    normalized_macs = []
    if client.mac_address:
        normalized_macs.append(_normalize_mac_address(client.mac_address))

    device_macs = (
        db.query(Device.mac_address)
        .filter(Device.client_id == client_id, Device.mac_address.isnot(None))
        .all()
    )
    for (mac_address,) in device_macs:
        if mac_address:
            normalized_macs.append(_normalize_mac_address(mac_address))

    query = db.query(func.coalesce(func.sum(TrafficLog.traffic_mb), 0.0))
    if normalized_macs:
        query = query.filter(
            or_(
                TrafficLog.client_id == client_id,
                _normalized_mac_expression(TrafficLog.mac_address).in_(normalized_macs),
            )
        )
    else:
        query = query.filter(TrafficLog.client_id == client_id)

    result = query.scalar()
    return float(result)


def get_client_device_count(db: Session, client_id: int) -> int:
    """Get device count for a client."""
    return db.query(Device).filter(Device.client_id == client_id).count()


def get_clients_with_stats(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    auth_method: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "username",
    sort_order: str = "asc",
) -> Tuple[List[dict], int]:
    """Get clients with device count and total usage."""
    clients, total = get_clients(
        db, skip, limit, search, auth_method, status, sort_by, sort_order
    )

    result = []
    for client in clients:
        client_dict = {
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
        }
        result.append(client_dict)

    return result, total

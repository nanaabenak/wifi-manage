from typing import List, Optional, Tuple
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.device import Device
from app.schemas.schemas import DeviceCreate


def get_device(db: Session, device_id: int) -> Optional[Device]:
    return db.query(Device).filter(Device.id == device_id).first()


def get_devices_by_client(db: Session, client_id: int) -> List[Device]:
    return db.query(Device).filter(Device.client_id == client_id).all()


def get_device_by_mac(db: Session, mac_address: str) -> Optional[Device]:
    return db.query(Device).filter(Device.mac_address == mac_address).first()


def get_devices(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    client_id: Optional[int] = None,
    search: Optional[str] = None,
) -> Tuple[List[Device], int]:
    query = db.query(Device)
    if client_id:
        query = query.filter(Device.client_id == client_id)
    if search:
        search_filter = f"%{search}%"
        query = query.filter(
            Device.mac_address.ilike(search_filter)
            | Device.ip_address.ilike(search_filter)
            | Device.device_name.ilike(search_filter)
        )

    total = query.count()
    devices = query.offset(skip).limit(limit).all()
    return devices, total


def create_device(db: Session, device_data: DeviceCreate) -> Device:
    device = Device(
        client_id=device_data.client_id,
        mac_address=device_data.mac_address,
        ip_address=device_data.ip_address,
        device_name=device_data.device_name,
        first_seen=datetime.utcnow(),
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def find_or_create_device(
    db: Session, client_id: int, mac_address: str, ip_address: Optional[str] = None
) -> Device:
    """Find existing device or create a new one."""
    device = db.query(Device).filter(
        Device.client_id == client_id,
        Device.mac_address == mac_address,
    ).first()

    if device:
        device.last_seen = datetime.utcnow()
        if ip_address:
            device.ip_address = ip_address
        db.commit()
        return device

    device = Device(
        client_id=client_id,
        mac_address=mac_address,
        ip_address=ip_address,
        first_seen=datetime.utcnow(),
        last_seen=datetime.utcnow(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def delete_device(db: Session, device_id: int) -> bool:
    device = get_device(db, device_id)
    if not device:
        return False
    db.delete(device)
    db.commit()
    return True

import hashlib
import logging
from typing import Dict, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.traffic import TrafficLog
from app.crud.devices import find_or_create_device

logger = logging.getLogger(__name__)


def generate_fingerprint(
    mac_address: Optional[str],
    ip_address: Optional[str],
    online_time: Optional[str],
    offline_time: Optional[str],
    duration: Optional[str],
) -> str:
    """Generate a unique fingerprint for a traffic record to detect duplicates."""
    raw = f"{mac_address or ''}|{ip_address or ''}|{online_time or ''}|{offline_time or ''}|{duration or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()


def build_lookup_indexes(db: Session) -> Tuple[Dict, Dict, Dict]:
    """Build lookup indexes from the clients table for fast matching."""
    mac_index: Dict[str, int] = {}
    ip_index: Dict[str, int] = {}
    username_index: Dict[str, int] = {}

    clients = db.query(Client).all()
    for client in clients:
        if client.mac_address:
            mac_index[client.mac_address.lower().strip()] = client.id
        if client.ip_address:
            ip_index[client.ip_address.strip()] = client.id
        if client.username:
            username_index[client.username.lower().strip()] = client.id

    # Also index IPs and MACs from the devices table
    from app.models.device import Device
    devices = db.query(Device).all()
    for device in devices:
        if device.mac_address and device.client_id:
            mac_key = device.mac_address.lower().strip()
            if mac_key not in mac_index:
                mac_index[mac_key] = device.client_id
        if device.ip_address and device.client_id:
            ip_key = device.ip_address.strip()
            if ip_key not in ip_index:
                ip_index[ip_key] = device.client_id

    return mac_index, ip_index, username_index


def match_traffic_record(
    mac_address: Optional[str],
    ip_address: Optional[str],
    username: Optional[str],
    mac_index: Dict[str, int],
    ip_index: Dict[str, int],
    username_index: Dict[str, int],
) -> Optional[int]:
    """
    Match a traffic record to a client using priority-based matching.
    Priority 1: MAC Address
    Priority 2: IP Address
    Priority 3: Username
    Returns client_id or None if no match.
    """
    # Priority 1: MAC Address
    if mac_address:
        mac_clean = mac_address.lower().strip()
        if mac_clean in mac_index:
            return mac_index[mac_clean]

    # Priority 2: IP Address
    if ip_address:
        ip_clean = ip_address.strip()
        if ip_clean in ip_index:
            return ip_index[ip_clean]

    # Priority 3: Username
    if username:
        username_clean = username.lower().strip()
        if username_clean in username_index:
            return username_index[username_clean]

    return None


def process_traffic_matching(
    db: Session,
    traffic_records: list,
    upload_batch_id: int,
) -> Dict[str, int]:
    """
    Process a batch of traffic records, matching them to clients.
    Returns stats: {imported, duplicates, unmatched}
    """
    # Build lookup indexes
    mac_index, ip_index, username_index = build_lookup_indexes(db)

    stats = {
        "imported": 0,
        "duplicates": 0,
        "unmatched": 0,
        "total": len(traffic_records),
    }

    # Track fingerprints seen in this batch to catch in-batch duplicates
    seen_fingerprints: set = set()

    for i, record in enumerate(traffic_records):
        mac = record.get("mac_address")
        ip = record.get("ip_address")
        uname = record.get("username")
        online = record.get("online_time")
        offline = record.get("offline_time")
        duration = record.get("duration")
        traffic_mb = record.get("traffic_mb", 0.0)

        # Generate fingerprint for dedup
        fingerprint = generate_fingerprint(mac, ip, str(online), str(offline), duration)

        # Check for duplicate (in-batch or in-DB)
        if fingerprint in seen_fingerprints:
            stats["duplicates"] += 1
            continue

        existing = db.query(TrafficLog).filter(
            TrafficLog.fingerprint == fingerprint
        ).first()

        if existing:
            stats["duplicates"] += 1
            seen_fingerprints.add(fingerprint)
            continue

        seen_fingerprints.add(fingerprint)

        # Match to client
        client_id = match_traffic_record(
            mac, ip, uname,
            mac_index, ip_index, username_index,
        )

        # Find or create device if matched
        device_id = None
        if client_id and mac:
            device = find_or_create_device(db, client_id, mac, ip)
            device_id = device.id

        if not client_id:
            stats["unmatched"] += 1

        # Create traffic log
        traffic_log = TrafficLog(
            client_id=client_id,
            device_id=device_id,
            username=uname,
            mac_address=mac,
            ip_address=ip,
            ssid=record.get("ssid"),
            access_point=record.get("access_point"),
            online_time=online,
            offline_time=offline,
            duration=duration,
            traffic_mb=float(traffic_mb) if traffic_mb else 0.0,
            fingerprint=fingerprint,
            upload_batch_id=upload_batch_id,
        )
        db.add(traffic_log)
        stats["imported"] += 1

        # Flush periodically to prevent large in-memory buildup
        if i > 0 and i % 200 == 0:
            db.flush()

    db.commit()
    return stats

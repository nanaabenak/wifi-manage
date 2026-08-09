import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.upload import UploadHistory
from app.models.voucher import Voucher
from app.services.traffic_matcher import process_traffic_matching
from app.crud.vouchers import recalculate_all_vouchers

logger = logging.getLogger(__name__)

# Task store for tracking import progress
import_task_store: Dict[str, dict] = {}

# Column name mappings (case-insensitive)
CLIENT_COLUMN_MAP = {
    "username": ["username", "user_name", "user", "account", "accounts"],
    "full_name": ["full_name", "fullname", "full name", "display_name", "name"],
    "auth_method": ["auth_method", "authentication", "auth", "auth_type", "authentication method", "auth method", "auth meth"],
    "status": ["status", "state"],
    "mac_address": ["mac_address", "mac", "mac address", "macaddress"],
    "ip_address": ["ip_address", "ip", "ip address", "ipaddress"],
    "device_serial_number": ["device_serial_number", "serial", "serial_number", "device serial number", "device sn"],
    "phone_number": ["phone_number", "phone", "mobile", "phone number", "phone num"],
    "notes": ["notes", "note", "comment", "comments", "remark"],
}

TRAFFIC_COLUMN_MAP = {
    "username": ["username", "user_name", "user", "name", "account"],
    "mac_address": ["mac_address", "mac", "mac address", "macaddress", "terminal mac", "client mac"],
    "ip_address": ["ip_address", "ip", "ip address", "ipaddress", "terminal ip"],
    "ssid": ["ssid", "network", "network name"],
    "access_point": ["access_point", "ap_name", "ap name", "ap", "access point", "ap alias"],
    "online_time": ["online_time", "online time", "start_time", "start time", "login_time", "login time"],
    "offline_time": ["offline_time", "offline time", "end_time", "end time", "logout_time", "logout time"],
    "duration": ["duration", "online_duration", "online duration", "session_time", "session time"],
    "traffic_mb": ["traffic_mb", "traffic", "total_traffic", "total traffic", "bandwidth", "usage", "data_usage", "total(mb)"],
}

VOUCHER_COLUMN_MAP = {
    "voucher_code": ["voucher_code", "code", "voucher", "voucher code"],
    "client_name": ["client_name", "client", "client name", "name", "customer"],
    "amount": ["amount", "price", "cost", "revenue"],
    "quota_gb": ["quota_gb", "quota", "data_limit", "limit"],
    "start_date": ["start_date", "start", "start date", "activation_date"],
    "mac_addresses": ["mac_addresses", "mac", "mac address", "macs", "devices"],
    "notes": ["notes", "note", "comment"],
}


def normalize_columns(df: pd.DataFrame, column_map: dict) -> pd.DataFrame:
    """Normalize column names using the mapping.
    
    When multiple source columns map to the same target, the column with
    the most non-null values wins and the others are dropped.
    """
    # Create a reverse mapping: lowercase variation → standard name
    reverse_map = {}
    for standard_name, variations in column_map.items():
        for variation in variations:
            reverse_map[variation.lower().strip()] = standard_name

    # Find which source columns map to which target names
    target_to_sources: dict[str, list[str]] = {}
    for col in df.columns:
        col_lower = col.lower().strip()
        if col_lower in reverse_map:
            target = reverse_map[col_lower]
            target_to_sources.setdefault(target, []).append(col)

    # For each target, pick the best source column (most non-null values)
    rename_map = {}
    drop_cols = []
    for target, sources in target_to_sources.items():
        if len(sources) == 1:
            rename_map[sources[0]] = target
        else:
            # Pick column with most non-null values
            best = max(sources, key=lambda c: df[c].notna().sum())
            rename_map[best] = target
            drop_cols.extend([c for c in sources if c != best])

    if drop_cols:
        df = df.drop(columns=drop_cols)
    df = df.rename(columns=rename_map)
    return df


def detect_file_type(df: pd.DataFrame) -> str:
    """Detect whether the file contains clients, vouchers, or traffic data."""
    columns_lower = [c.lower().strip() for c in df.columns]

    # Check for traffic-specific columns — require BOTH time columns AND duration/traffic
    traffic_time_cols = ["online time", "offline time", "online_time", "offline_time"]
    traffic_data_cols = ["duration", "traffic", "total(mb)", "traffic_mb", "total_traffic"]
    has_traffic_time = any(ind in col for col in columns_lower for ind in traffic_time_cols)
    has_traffic_data = any(ind in col for col in columns_lower for ind in traffic_data_cols)
    if has_traffic_time and has_traffic_data:
        return "traffic"

    # Check for voucher-specific columns
    voucher_indicators = ["voucher_code", "voucher code", "voucher", "quota"]
    if any(ind in col for col in columns_lower for ind in voucher_indicators):
        return "vouchers"

    # Default to clients
    return "clients"


def parse_traffic_value(value) -> float:
    """Parse traffic value, handling various formats (MB, GB, KB, etc.)."""
    if pd.isna(value) or value is None:
        return 0.0

    value_str = str(value).strip().lower()

    # Remove common suffixes and convert
    if "gb" in value_str:
        try:
            return float(value_str.replace("gb", "").strip()) * 1024
        except ValueError:
            return 0.0
    elif "kb" in value_str:
        try:
            return float(value_str.replace("kb", "").strip()) / 1024
        except ValueError:
            return 0.0
    elif "mb" in value_str:
        try:
            return float(value_str.replace("mb", "").strip())
        except ValueError:
            return 0.0
    elif "bytes" in value_str or "b" in value_str:
        try:
            num = float(value_str.replace("bytes", "").replace("b", "").strip())
            return num / (1024 * 1024)
        except ValueError:
            return 0.0
    else:
        try:
            return float(value_str)
        except ValueError:
            return 0.0


def parse_datetime(value) -> Optional[datetime]:
    """Parse datetime from various formats."""
    if pd.isna(value) or value is None:
        return None

    if isinstance(value, datetime):
        return value

    value_str = str(value).strip()
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value_str, fmt)
        except ValueError:
            continue

    return None


def import_file(
    task_id: str,
    file_path: str,
    filename: str,
    file_type_hint: Optional[str],
    db_session_factory,
) -> None:
    """Background task to import a file."""
    db = db_session_factory()
    try:
        import_task_store[task_id] = {
            "status": "processing",
            "progress": 0,
            "message": "Reading file...",
            "upload_id": None,
        }

        # Read the file
        if file_path.endswith(".csv"):
            df = pd.read_csv(file_path, encoding="utf-8", on_bad_lines="skip")
        else:
            df = pd.read_excel(file_path, engine="openpyxl")

        if df.empty:
            import_task_store[task_id] = {
                "status": "failed",
                "progress": 0,
                "message": "File is empty",
                "upload_id": None,
            }
            return

        # Detect file type
        actual_type = file_type_hint or detect_file_type(df)

        import_task_store[task_id]["message"] = f"Detected file type: {actual_type}"
        import_task_store[task_id]["progress"] = 10

        # Create upload history record
        upload = UploadHistory(
            filename=filename,
            file_type=actual_type,
            total_rows=len(df),
            status="processing",
        )
        db.add(upload)
        db.commit()
        db.refresh(upload)

        import_task_store[task_id]["upload_id"] = upload.id

        # Process based on type
        if actual_type == "traffic":
            _import_traffic(db, df, upload, task_id)
        elif actual_type == "clients":
            _import_clients(db, df, upload, task_id)
        elif actual_type == "vouchers":
            _import_vouchers(db, df, upload, task_id)

        upload.status = "completed"
        db.commit()

        import_task_store[task_id] = {
            "status": "completed",
            "progress": 100,
            "message": f"Import complete. Imported: {upload.imported_rows}, Duplicates: {upload.duplicate_rows}, Unmatched: {upload.unmatched_rows}",
            "upload_id": upload.id,
        }

    except Exception as e:
        logger.error(f"Import error: {e}", exc_info=True)
        import_task_store[task_id] = {
            "status": "failed",
            "progress": 0,
            "message": str(e),
            "upload_id": None,
        }
        db.rollback()
    finally:
        # Clean up the temp file
        if os.path.exists(file_path):
            os.remove(file_path)
        db.close()


def _import_traffic(
    db: Session, df: pd.DataFrame, upload: UploadHistory, task_id: str
) -> None:
    """Import traffic logs from DataFrame."""
    df = normalize_columns(df, TRAFFIC_COLUMN_MAP)

    import_task_store[task_id]["message"] = "Processing traffic records..."
    import_task_store[task_id]["progress"] = 20

    # Convert to records
    records = []
    total = len(df)
    for idx, row in df.iterrows():
        traffic_mb = parse_traffic_value(row.get("traffic_mb", 0))
        online_time = parse_datetime(row.get("online_time"))
        offline_time = parse_datetime(row.get("offline_time"))

        record = {
            "username": str(row.get("username", "")).strip() if pd.notna(row.get("username")) else None,
            "mac_address": str(row.get("mac_address", "")).strip() if pd.notna(row.get("mac_address")) else None,
            "ip_address": str(row.get("ip_address", "")).strip() if pd.notna(row.get("ip_address")) else None,
            "ssid": str(row.get("ssid", "")).strip() if pd.notna(row.get("ssid")) else None,
            "access_point": str(row.get("access_point", "")).strip() if pd.notna(row.get("access_point")) else None,
            "online_time": online_time,
            "offline_time": offline_time,
            "duration": str(row.get("duration", "")).strip() if pd.notna(row.get("duration")) else None,
            "traffic_mb": traffic_mb,
        }
        records.append(record)

        # Update progress periodically
        if idx % 1000 == 0:
            progress = 20 + int((idx / total) * 50)
            import_task_store[task_id]["progress"] = min(progress, 70)
            import_task_store[task_id]["message"] = f"Processing record {idx + 1}/{total}..."

    import_task_store[task_id]["progress"] = 75
    import_task_store[task_id]["message"] = "Matching traffic to clients..."

    # Process matching
    stats = process_traffic_matching(db, records, upload.id)

    upload.imported_rows = stats["imported"]
    upload.duplicate_rows = stats["duplicates"]
    upload.unmatched_rows = stats["unmatched"]
    upload.skipped_rows = stats["duplicates"]

    import_task_store[task_id]["progress"] = 90
    import_task_store[task_id]["message"] = "Recalculating voucher quotas..."

    # Recalculate all voucher usages
    recalculate_all_vouchers(db)

    db.commit()


def _import_clients(
    db: Session, df: pd.DataFrame, upload: UploadHistory, task_id: str
) -> None:
    """Import clients from DataFrame."""
    df = normalize_columns(df, CLIENT_COLUMN_MAP)

    imported = 0
    skipped = 0
    updated = 0
    total = len(df)

    # Track usernames already seen in this import file
    seen_usernames = set()

    for idx, row in df.iterrows():
        try:
            username = str(row.get("username", "")).strip().lower()

            if not username:
                skipped += 1
                continue

            # Duplicate username within the same file
            if username in seen_usernames:
                skipped += 1
                continue

            seen_usernames.add(username)

            existing = (
                db.query(Client)
                .filter(func.lower(Client.username) == username)
                .first()
            )

            if existing:
                # Update existing record instead of failing
                existing.full_name = (
                    str(row.get("full_name", "")).strip()
                    if pd.notna(row.get("full_name"))
                    else existing.full_name
                )

                existing.auth_method = (
                    str(row.get("auth_method", "account")).strip().lower()
                    if pd.notna(row.get("auth_method"))
                    else existing.auth_method
                )

                existing.status = (
                    str(row.get("status", "offline")).strip().lower()
                    if pd.notna(row.get("status"))
                    else existing.status
                )

                existing.mac_address = (
                    str(row.get("mac_address", "")).strip()
                    if pd.notna(row.get("mac_address"))
                    else existing.mac_address
                )

                existing.ip_address = (
                    str(row.get("ip_address", "")).strip()
                    if pd.notna(row.get("ip_address"))
                    else existing.ip_address
                )

                existing.device_serial_number = (
                    str(row.get("device_serial_number", "")).strip()
                    if pd.notna(row.get("device_serial_number"))
                    else existing.device_serial_number
                )

                existing.phone_number = (
                    str(row.get("phone_number", "")).strip()
                    if pd.notna(row.get("phone_number"))
                    else existing.phone_number
                )

                existing.notes = (
                    str(row.get("notes", "")).strip()
                    if pd.notna(row.get("notes"))
                    else existing.notes
                )

                updated += 1

            else:
                client = Client(
                    username=username,
                    full_name=(
                        str(row.get("full_name", "")).strip()
                        if pd.notna(row.get("full_name"))
                        else None
                    ),
                    auth_method=(
                        str(row.get("auth_method", "account")).strip().lower()
                        if pd.notna(row.get("auth_method"))
                        else "account"
                    ),
                    status=(
                        str(row.get("status", "offline")).strip().lower()
                        if pd.notna(row.get("status"))
                        else "offline"
                    ),
                    mac_address=(
                        str(row.get("mac_address", "")).strip()
                        if pd.notna(row.get("mac_address"))
                        else None
                    ),
                    ip_address=(
                        str(row.get("ip_address", "")).strip()
                        if pd.notna(row.get("ip_address"))
                        else None
                    ),
                    device_serial_number=(
                        str(row.get("device_serial_number", "")).strip()
                        if pd.notna(row.get("device_serial_number"))
                        else None
                    ),
                    phone_number=(
                        str(row.get("phone_number", "")).strip()
                        if pd.notna(row.get("phone_number"))
                        else None
                    ),
                    notes=(
                        str(row.get("notes", "")).strip()
                        if pd.notna(row.get("notes"))
                        else None
                    ),
                )

                db.add(client)
                imported += 1

            # Flush periodically so duplicates are detected early
            if idx % 100 == 0:
                db.flush()

            # Progress updates
            if idx % 500 == 0:
                progress = 20 + int((idx / total) * 70)
                import_task_store[task_id]["progress"] = min(progress, 90)
                import_task_store[task_id]["message"] = (
                    f"Importing client {idx + 1}/{total}..."
                )

        except Exception as row_error:
            logger.warning(
                f"Skipping client row {idx}: {row_error}",
                exc_info=True
            )
            skipped += 1

    db.commit()

    upload.imported_rows = imported
    upload.duplicate_rows = updated
    upload.skipped_rows = skipped

    db.commit()

def _import_vouchers(
    db: Session, df: pd.DataFrame, upload: UploadHistory, task_id: str
) -> None:
    """Import vouchers from DataFrame."""
    import json
    from datetime import date

    df = normalize_columns(df, VOUCHER_COLUMN_MAP)

    imported = 0
    skipped = 0
    total = len(df)

    for idx, row in df.iterrows():
        code = str(row.get("voucher_code", "")).strip()
        if not code:
            skipped += 1
            continue

        existing = db.query(Voucher).filter(Voucher.voucher_code == code).first()
        if existing:
            skipped += 1
            continue

        start_date = None
        if pd.notna(row.get("start_date")):
            try:
                start_date = date.fromisoformat(str(row["start_date"]).strip()[:10])
            except ValueError:
                pass

        quota = 0.0
        if pd.notna(row.get("quota_gb")):
            try:
                quota = float(row["quota_gb"])
            except (ValueError, TypeError):
                pass

        amount = 0.0
        if pd.notna(row.get("amount")):
            try:
                amount = float(row["amount"])
            except (ValueError, TypeError):
                pass

        client_name = ""
        if pd.notna(row.get("client_name")):
            client_name = str(row["client_name"]).strip()
        if not client_name:
            client_name = code

        macs: list[str] = []
        if pd.notna(row.get("mac_addresses")):
            raw = str(row["mac_addresses"]).strip()
            if raw:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        macs = [str(m).strip().upper() for m in parsed if str(m).strip()]
                    else:
                        macs = [p.strip().upper() for p in raw.replace(";", ",").split(",") if p.strip()]
                except json.JSONDecodeError:
                    macs = [p.strip().upper() for p in raw.replace(";", ",").split(",") if p.strip()]

        voucher = Voucher(
            voucher_code=code,
            client_name=client_name,
            amount=amount,
            quota_gb=quota,
            remaining_gb=quota,
            start_date=start_date,
            notes=str(row.get("notes", "")).strip() if pd.notna(row.get("notes")) else None,
        )
        voucher.set_mac_addresses(macs)
        voucher.recalculate()
        db.add(voucher)
        imported += 1

        if idx % 500 == 0:
            progress = 20 + int((idx / total) * 70)
            import_task_store[task_id]["progress"] = min(progress, 90)
            db.flush()

    db.commit()
    upload.imported_rows = imported
    upload.skipped_rows = skipped
    db.commit()

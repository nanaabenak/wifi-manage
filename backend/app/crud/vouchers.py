from typing import List, Optional, Tuple
from datetime import date, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.voucher import Voucher
from app.schemas.schemas import (
    VoucherCreate,
    VoucherUpdate,
    VoucherResponse,
    VoucherDetailResponse,
    VoucherMACUsage,
)
from app.services.usage_calculation_service import (
    calculate_voucher_usage_mb,
    calculate_mac_usage_mb,
)


def get_voucher(db: Session, voucher_id: int) -> Optional[Voucher]:
    return db.query(Voucher).filter(Voucher.id == voucher_id).first()


def get_voucher_by_code(db: Session, voucher_code: str) -> Optional[Voucher]:
    return db.query(Voucher).filter(Voucher.voucher_code == voucher_code).first()


def get_vouchers(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "voucher_code",
    sort_order: str = "asc",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    recalculate: bool = True,
) -> Tuple[List[VoucherResponse], int]:
    """Get paginated list of vouchers with optional filtering and sorting."""
    query = db.query(Voucher)

    if search:
        search_filter = f"%{search}%"
        query = query.filter(
            or_(
                Voucher.voucher_code.ilike(search_filter),
                Voucher.client_name.ilike(search_filter),
                Voucher.mac_addresses.ilike(search_filter),
            )
        )

    if status:
        query = query.filter(Voucher.status == status)

    if date_from:
        try:
            query = query.filter(Voucher.start_date >= date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Voucher.start_date <= date.fromisoformat(date_to))
        except ValueError:
            pass

    total = query.count()

    allowed_sort = {
        "voucher_code",
        "client_name",
        "start_date",
        "created_at",
        "updated_at",
        "quota_gb",
        "used_gb",
        "remaining_gb",
        "usage_percentage",
        "amount",
    }
    sort_column = getattr(Voucher, sort_by if sort_by in allowed_sort else "voucher_code")
    if sort_order == "desc":
        query = query.order_by(sort_column.desc())
    else:
        query = query.order_by(sort_column.asc())

    vouchers = query.offset(skip).limit(limit).all()

    result = []
    for v in vouchers:
        if recalculate:
            recalculate_voucher_usage(db, v.id)
            db.refresh(v)
        result.append(_to_response(v))

    return result, total


def create_voucher(db: Session, voucher_data: VoucherCreate) -> Voucher:
    """Create a new voucher."""
    data = voucher_data.model_dump()

    if data.get("start_date") and isinstance(data["start_date"], str):
        data["start_date"] = date.fromisoformat(data["start_date"])

    mac_addresses = data.pop("mac_addresses", [])

    voucher = Voucher(**data)
    voucher.set_mac_addresses(mac_addresses)
    voucher.used_gb = voucher.used_gb or 0.0
    voucher.remaining_gb = voucher.quota_gb
    voucher.recalculate()

    db.add(voucher)
    db.commit()
    db.refresh(voucher)

    recalculate_voucher_usage(db, voucher.id)

    return voucher


def update_voucher(
    db: Session, voucher_id: int, voucher_data: VoucherUpdate
) -> Optional[Voucher]:
    """Update an existing voucher."""
    voucher = get_voucher(db, voucher_id)
    if not voucher:
        return None

    update_data = voucher_data.model_dump(exclude_unset=True)

    if "start_date" in update_data and update_data["start_date"] and isinstance(
        update_data["start_date"], str
    ):
        update_data["start_date"] = date.fromisoformat(update_data["start_date"])

    if "mac_addresses" in update_data:
        mac_addresses = update_data.pop("mac_addresses")
        voucher.set_mac_addresses(mac_addresses)

    for field, value in update_data.items():
        setattr(voucher, field, value)

    db.commit()
    db.refresh(voucher)

    recalculate_voucher_usage(db, voucher.id)

    return voucher


def delete_voucher(db: Session, voucher_id: int) -> bool:
    """Delete a voucher."""
    voucher = get_voucher(db, voucher_id)
    if not voucher:
        return False
    db.delete(voucher)
    db.commit()
    return True


def get_voucher_detail(db: Session, voucher_id: int) -> Optional[VoucherDetailResponse]:
    """Get detailed voucher info with MAC usage breakdown."""
    voucher = get_voucher(db, voucher_id)
    if not voucher:
        return None

    recalculate_voucher_usage(db, voucher_id)
    db.refresh(voucher)

    mac_addresses = voucher.get_mac_addresses()
    mac_usage: List[VoucherMACUsage] = []

    for mac in mac_addresses:
        usage_mb = calculate_mac_usage_mb(db, mac, start_date=voucher.start_date)
        mac_usage.append(
            VoucherMACUsage(
                mac_address=mac,
                total_mb=usage_mb,
                upload_mb=0.0,
                download_mb=0.0,
            )
        )

    return VoucherDetailResponse(
        id=voucher.id,
        voucher_code=voucher.voucher_code,
        client_name=voucher.client_name,
        amount=voucher.amount,
        quota_gb=voucher.quota_gb,
        used_gb=voucher.used_gb,
        remaining_gb=voucher.remaining_gb,
        usage_percentage=voucher.usage_percentage,
        status=voucher.status,
        start_date=str(voucher.start_date) if voucher.start_date else None,
        mac_addresses=mac_addresses,
        mac_usage=mac_usage,
        notes=voucher.notes,
        created_at=voucher.created_at,
        updated_at=voucher.updated_at,
    )


def recalculate_voucher_usage(db: Session, voucher_id: int) -> None:
    """Recalculate voucher usage based on its MAC addresses and start date."""
    voucher = get_voucher(db, voucher_id)
    if not voucher:
        return

    mac_addresses = voucher.get_mac_addresses()
    usage_mb = calculate_voucher_usage_mb(
        db,
        voucher.start_date,
        mac_addresses if mac_addresses else None,
    )

    voucher.used_gb = round(usage_mb / 1024, 2)
    voucher.recalculate()
    db.commit()


def get_voucher_stats(db: Session) -> dict:
    """Get dashboard statistics for vouchers."""
    query = db.query(Voucher)

    total_vouchers = query.count()
    active_vouchers = query.filter(Voucher.status == "active").count()
    nearly_full = query.filter(Voucher.status == "nearly_full").count()
    exceeded = query.filter(Voucher.status == "exceeded").count()
    full = query.filter(Voucher.status == "full").count()

    total_quota_gb = (
        db.query(func.coalesce(func.sum(Voucher.quota_gb), 0.0)).scalar() or 0.0
    )
    total_used_gb = (
        db.query(func.coalesce(func.sum(Voucher.used_gb), 0.0)).scalar() or 0.0
    )
    total_remaining_gb = (
        db.query(func.coalesce(func.sum(Voucher.remaining_gb), 0.0)).scalar() or 0.0
    )
    total_revenue = (
        db.query(func.coalesce(func.sum(Voucher.amount), 0.0)).scalar() or 0.0
    )

    return {
        "total_vouchers": total_vouchers,
        "active_vouchers": active_vouchers,
        "nearly_full_vouchers": nearly_full,
        "full_vouchers": full,
        "exceeded_vouchers": exceeded,
        "total_quota_gb": round(total_quota_gb, 2),
        "total_used_gb": round(total_used_gb, 2),
        "total_remaining_gb": round(total_remaining_gb, 2),
        "total_revenue": round(total_revenue, 2),
    }


def recalculate_all_vouchers(db: Session) -> int:
    """Recalculate all voucher usages."""
    vouchers = db.query(Voucher).all()
    count = 0
    for voucher in vouchers:
        recalculate_voucher_usage(db, voucher.id)
        count += 1
    return count


def resolve_date_preset(preset: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Convert UI date presets into ISO date bounds."""
    if not preset or preset == "all":
        return None, None
    today = date.today()
    if preset == "today":
        return today.isoformat(), today.isoformat()
    if preset == "7d":
        return (today - timedelta(days=6)).isoformat(), today.isoformat()
    if preset == "30d":
        return (today - timedelta(days=29)).isoformat(), today.isoformat()
    return None, None


def _to_response(voucher: Voucher) -> VoucherResponse:
    """Convert Voucher model to response schema."""
    mac_addresses = voucher.get_mac_addresses()
    return VoucherResponse(
        id=voucher.id,
        voucher_code=voucher.voucher_code,
        client_name=voucher.client_name,
        amount=voucher.amount,
        quota_gb=voucher.quota_gb,
        used_gb=voucher.used_gb,
        remaining_gb=voucher.remaining_gb,
        usage_percentage=voucher.usage_percentage,
        status=voucher.status,
        start_date=str(voucher.start_date) if voucher.start_date else None,
        mac_count=len(mac_addresses),
        notes=voucher.notes,
        created_at=voucher.created_at,
        updated_at=voucher.updated_at,
    )

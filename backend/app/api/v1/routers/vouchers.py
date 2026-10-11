import csv
import io
import math
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.core.errors import ServiceError, raise_http
from app.core.rate_limit import voucher_lookup_rate_limit
from app.crud.vouchers import (
    create_voucher,
    delete_voucher,
    get_voucher,
    get_voucher_by_code,
    get_voucher_detail,
    get_vouchers,
    get_voucher_stats,
    recalculate_all_vouchers,
    resolve_date_preset,
    update_voucher,
)
from app.schemas.schemas import VoucherCreate, VoucherUpdate
from app.schemas.v15 import VoucherLookupOut
from app.services import voucher_lookup as voucher_lookup_service

router = APIRouter(prefix="/vouchers", tags=["Vouchers"])

_LOOKUP_NOT_FOUND = ServiceError(
    "Voucher not found",
    code="not_found",
    status_code=404,
)


@router.get(
    "/lookup",
    response_model=VoucherLookupOut,
    dependencies=[Depends(voucher_lookup_rate_limit)],
)
def lookup_voucher_usage(
    code: str = Query(..., min_length=1, max_length=100),
    db: Session = Depends(get_db),
):
    """
    Public, read-only usage for a voucher code.

    No auth. Does not return credentials, customer identity, or MACs.
    Invalid / missing codes share one generic 404 (no format hints).
    """
    result = voucher_lookup_service.lookup_voucher_usage(db, code=code)
    if result is None:
        raise_http(_LOOKUP_NOT_FOUND)
    return result


@router.get("/stats")
def voucher_stats(
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Get voucher dashboard statistics."""
    return get_voucher_stats(db)


@router.get("/export")
def export_vouchers(
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    search: Optional[str] = None,
    status: Optional[str] = None,
    date_preset: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Export vouchers as CSV (Excel-compatible)."""
    preset_from, preset_to = resolve_date_preset(date_preset)
    vouchers, _ = get_vouchers(
        db,
        skip=0,
        limit=10000,
        search=search,
        status=status,
        sort_by="client_name",
        sort_order="asc",
        date_from=date_from or preset_from,
        date_to=date_to or preset_to,
        recalculate=False,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Voucher Code",
            "Client Name",
            "Amount",
            "Quota GB",
            "Used GB",
            "Remaining GB",
            "Usage %",
            "Status",
            "Start Date",
            "MAC Count",
            "MAC Addresses",
            "Notes",
            "Created At",
            "Updated At",
        ]
    )

    for v in vouchers:
        detail = get_voucher(db, v.id)
        macs = detail.get_mac_addresses() if detail else []
        writer.writerow(
            [
                v.voucher_code,
                v.client_name,
                v.amount,
                v.quota_gb,
                v.used_gb,
                v.remaining_gb,
                v.usage_percentage,
                v.status,
                v.start_date or "",
                v.mac_count,
                "; ".join(macs),
                v.notes or "",
                v.created_at.isoformat() if v.created_at else "",
                v.updated_at.isoformat() if v.updated_at else "",
            ]
        )

    output.seek(0)
    filename = "vouchers.xlsx" if format == "xlsx" else "vouchers.csv"
    media = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if format == "xlsx"
        else "text/csv"
    )
    # CSV content is Excel-compatible; openpyxl optional for true xlsx
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type=media if format == "csv" else "text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("")
def list_vouchers(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "voucher_code",
    sort_order: str = "asc",
    date_preset: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Get paginated list of vouchers."""
    skip = (page - 1) * page_size
    preset_from, preset_to = resolve_date_preset(date_preset)
    vouchers, total = get_vouchers(
        db,
        skip,
        page_size,
        search,
        status,
        sort_by,
        sort_order,
        date_from=date_from or preset_from,
        date_to=date_to or preset_to,
        recalculate=False,
    )
    return {
        "items": vouchers,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }


@router.post("/recalculate-all")
def recalculate_all(
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Recalculate all voucher usages."""
    count = recalculate_all_vouchers(db)
    return {"message": f"{count} vouchers recalculated successfully", "count": count}


@router.get("/{voucher_id}")
def get_voucher_info(
    voucher_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Get detailed voucher information including MAC usage."""
    detail = get_voucher_detail(db, voucher_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Voucher not found")
    return detail


@router.post("")
def create_new_voucher(
    voucher_data: VoucherCreate,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Create a new voucher."""
    if get_voucher_by_code(db, voucher_data.voucher_code):
        raise HTTPException(status_code=400, detail="Voucher code already exists")
    if voucher_data.quota_gb <= 0:
        raise HTTPException(status_code=400, detail="Quota must be greater than 0")
    if voucher_data.amount < 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")
    if not voucher_data.mac_addresses:
        raise HTTPException(status_code=400, detail="At least one MAC address is required")
    voucher = create_voucher(db, voucher_data)
    return {"id": voucher.id, "message": "Voucher created successfully"}


@router.put("/{voucher_id}")
def update_existing_voucher(
    voucher_id: int,
    voucher_data: VoucherUpdate,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Update an existing voucher."""
    if voucher_data.quota_gb is not None and voucher_data.quota_gb <= 0:
        raise HTTPException(status_code=400, detail="Quota must be greater than 0")
    if voucher_data.amount is not None and voucher_data.amount < 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")
    if voucher_data.mac_addresses is not None and len(voucher_data.mac_addresses) == 0:
        raise HTTPException(status_code=400, detail="At least one MAC address is required")
    voucher = update_voucher(db, voucher_id, voucher_data)
    if not voucher:
        raise HTTPException(status_code=404, detail="Voucher not found")
    return {"message": "Voucher updated successfully"}


@router.delete("/{voucher_id}")
def delete_existing_voucher(
    voucher_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Delete a voucher."""
    if not delete_voucher(db, voucher_id):
        raise HTTPException(status_code=404, detail="Voucher not found")
    return {"message": "Voucher deleted successfully"}

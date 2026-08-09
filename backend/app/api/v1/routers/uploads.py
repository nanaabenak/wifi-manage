import os
import shutil
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, get_current_user
from app.db.session import SessionLocal
from app.models.upload import UploadHistory
from app.services.import_service import import_file, import_task_store

router = APIRouter(prefix="/uploads", tags=["Uploads"])


@router.post("")
async def upload_file_endpoint(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    file_type: str = Query(None, description="clients, vouchers, or traffic"),
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """Upload a CSV or XLSX file for import."""
    # Validate file type
    filename = file.filename or "upload"
    if not filename.lower().endswith((".csv", ".xlsx", ".xls")):
        return {"error": "Unsupported file format. Use CSV or XLSX."}

    # Save file to disk
    task_id = str(uuid.uuid4())
    file_path = os.path.join(settings.UPLOAD_DIR, f"temp_{task_id}_{filename}")
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # Start background processing
    import_task_store[task_id] = {
        "status": "queued",
        "progress": 0,
        "message": "File uploaded, processing will start shortly...",
        "upload_id": None,
    }

    background_tasks.add_task(
        import_file, task_id, file_path, filename, file_type, SessionLocal
    )

    return {"task_id": task_id, "status": "queued", "message": "File upload started"}


@router.get("/status/{task_id}")
def get_upload_status(
    task_id: str,
    _: None = Depends(get_current_user),
):
    """Check upload processing status."""
    status = import_task_store.get(task_id)
    if not status:
        return {"status": "not_found", "message": "Task not found"}
    return {
        "task_id": task_id,
        **status,
    }


@router.get("/history")
def list_upload_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: None = Depends(get_current_user),
):
    """List upload history."""
    import math
    query = db.query(UploadHistory).order_by(UploadHistory.upload_date.desc())
    total = query.count()
    uploads = query.offset((page - 1) * page_size).limit(page_size).all()

    return {
        "items": [
            {
                "id": u.id,
                "filename": u.filename,
                "file_type": u.file_type,
                "upload_date": u.upload_date,
                "total_rows": u.total_rows,
                "imported_rows": u.imported_rows,
                "skipped_rows": u.skipped_rows,
                "duplicate_rows": u.duplicate_rows,
                "unmatched_rows": u.unmatched_rows,
                "status": u.status,
                "error_message": u.error_message,
            }
            for u in uploads
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 0,
    }

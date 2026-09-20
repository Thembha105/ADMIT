"""
app/routers/audit.py

Audit log endpoints: view system changes and user actions.
Read-only endpoint (no writes) — audit logs are created by other services.

Used for compliance, debugging, and understanding decision history.

Requires: audit_service with query functions.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole, AuditActionType
from app.services import audit_service

# ADDED: matches the pattern already in imports.py — see the except blocks
# below for why raw exception text no longer reaches the client.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/audit", tags=["audit"])

# ════════════════════════════════════════════════════════════════════════════
# READ - Get audit log entries (with filtering)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/")
def list_audit_logs(
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_audit_log")),
    table_name: str | None = Query(None),
    record_id: int | None = Query(None),
    user_id: int | None = Query(None),
    action_type: AuditActionType | None = Query(None),  # CHANGED: typed, so a bad value is a 422 not a 500
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    """
    Query audit log entries with optional filtering.
    
    Query params:
    - table_name: Filter by table (e.g., "Mark", "AdmissionDecision", "Criteria")
    - record_id: Filter by specific record ID (e.g., which mark changed)
    - user_id: Filter by who made the change
    - action_type: Filter by action (create/update/delete)
    - start_date, end_date: Filter by timestamp range
    - skip/limit: Pagination
    
    Returns:
    [
      {
        "id": 1001,
        "user_id": 5,
        "user_name": "Alice Admin",
        "table_name": "Mark",
        "record_id": 123,
        "field_changed": "verified",
        "old_value": "false",
        "new_value": "true",
        "action_type": "update",
        "timestamp": "2025-08-15T14:30:00Z"
      },
      ...
    ]
    
    Useful for:
    - Compliance: trace all decisions and who made them
    - Debugging: see what changed and when
    - Audit trail: prove fair process (e.g., "mark was never modified after import")
    """
    try:
        logs = audit_service.search_audit_logs(
            db=db,
            table_name=table_name,
            record_id=record_id,
            user_id=user_id,
            action_type=action_type,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        return logs
    except Exception:
        logger.exception("Audit log query failed (table_name=%s, record_id=%s)", table_name, record_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load audit logs. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# READ - Get high-level statistics (audit summary)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/statistics/summary")
def get_audit_statistics(
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_audit_log")),
):
    """
    Get high-level audit statistics (for dashboard/monitoring).
    
    Returns:
    {
      "total_log_entries": 5234,
      "entries_today": 127,
      "entries_this_week": 892,
      "tables_modified": ["Mark", "AdmissionDecision", "Criteria", "Applicant"],
      "users_active": 8,
      "last_entry": "2025-08-20T16:45:00Z"
    }
    
    Useful for:
    - Dashboard widgets
    - Monitoring system activity
    - Detecting anomalies (e.g., unusual spike in changes)
    """
    try:
        stats = audit_service.get_audit_statistics(db)
        return stats
    except Exception:
        logger.exception("Audit statistics query failed")
        raise HTTPException(
            status_code=500,
            detail="Could not load audit statistics. Please try again.",
        )




# ════════════════════════════════════════════════════════════════════════════
# READ - Get audit trail for a specific record
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{table_name}/{record_id}")
def get_record_history(
    table_name: str,
    record_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_audit_log")),
):
    """
    Fetch complete audit history for a single record.
    
    Example: GET /audit/Mark/123
    Returns all changes to Mark #123 (creation, updates, verification, etc.)
    
    Returns:
    [
      {
        "timestamp": "2025-08-01T10:00:00Z",
        "user_name": "Alice Admin",
        "action_type": "create",
        "field_changed": null,
        "old_value": null,
        "new_value": "78"
      },
      {
        "timestamp": "2025-08-15T14:30:00Z",
        "user_name": "Carol Convenor",
        "action_type": "update",
        "field_changed": "verified",
        "old_value": "false",
        "new_value": "true"
      },
    ]
    
    Sorted by timestamp (oldest first) — shows full lifecycle of the record.
    """
    try:
        history = audit_service.get_record_history(db, table_name, record_id)
        return history
    except Exception:
        logger.exception("Record history query failed (table_name=%s, record_id=%s)", table_name, record_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load the record history. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# READ - Get user activity summary (what user changed)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/user/{user_id}/activity")
def get_user_activity(
    user_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_audit_log")),  # Admin-only for privacy
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
):
    """
    Fetch activity summary for a specific user (admin view only).
    
    Returns:
    {
      "user_id": 5,
      "user_name": "Alice Admin",
      "total_changes": 245,
      "changes_by_table": {
        "Mark": 150,
        "AdmissionDecision": 50,
        "Criteria": 10,
        "Applicant": 35
      },
      "changes_by_action": {
        "create": 100,
        "update": 140,
        "delete": 5
      },
      "period": {
        "start": "2025-08-01T00:00:00Z",
        "end": "2025-08-31T23:59:59Z"
      }
    }
    
    Useful for:
    - Admin oversight: who's doing what
    - Load analysis: are convenors keeping up
    - Debugging: trace what a specific admin did
    """
    try:
        activity = audit_service.get_user_activity_summary(
            db=db,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
        )
        return activity
    except Exception:
        logger.exception("User activity summary query failed (user_id=%s)", user_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load user activity. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# READ - Export audit log (for compliance reports)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/export")
def export_audit_log(
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_audit_log")),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
):
    """
    Export audit logs to CSV (for compliance, data governance, etc.)
    
    Requires: Admin role.
    
    Query params:
    - start_date, end_date: Filter exported date range
    
    Returns: the CSV file itself, as a download (audit-log-YYYY-MM-DD.csv).
    
    CSV format:
    timestamp,user_id,user_name,table_name,record_id,field_changed,old_value,new_value,action_type
    2025-08-01T10:00:00Z,5,Alice Admin,Mark,123,,78,,create
    2025-08-15T14:30:00Z,3,Carol Convenor,Mark,123,verified,false,true,update
    """
    try:
        export_result = audit_service.export_audit_log(
            db=db,
            start_date=start_date,
            end_date=end_date,
        )
        # CHANGED: sends the CSV back as a download. It used to return only
        # the file's path on the server, which a browser can't open.
        import os
        from fastapi.responses import FileResponse
        return FileResponse(
            export_result["file_path"],
            media_type="text/csv",
            filename=os.path.basename(export_result["file_path"]),
        )
    except Exception:
        logger.exception("Audit log export failed")
        raise HTTPException(
            status_code=500,
            detail="Could not export the audit log. Please try again.",
        )
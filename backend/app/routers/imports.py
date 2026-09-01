"""
app/routers/imports.py

Import endpoints: upload and process ASR files (batch imports of applicants + marks).
Only admin can trigger imports.

Flow:
1. Admin uploads one or more files (ASR_*.xlsx, UCT_Marks_*.xlsx, etc)
2. import_service parses and detects sheets
3. Applies business logic (deduplication, validation)
4. Creates/updates Applicant, Application, Mark records
5. Returns ImportBatch summary (counts created/updated/errors)

Requires: import_service with import_snapshot() and related functions.
"""

from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole
from app.services import import_service, audit_service
from app.schemas.import_Batch import ImportBatchResponse

router = APIRouter(prefix="/api/imports", tags=["imports"])

# ════════════════════════════════════════════════════════════════════════════
# READ - List past imports (import history)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/history/{program_id}", response_model=list[ImportBatchResponse])
def list_import_history(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_data")),
    skip: int = 0,
    limit: int = 50,
):
    """
    Fetch import history for a program (past import runs).
    
    Returns:
    [
      {
        "id": 1,
        "program_id": 1,
        "imported_by_id": 5,
        "filenames": ["ASR_October_2025.xlsx", "UCT_Marks_Oct.csv"],
        "sheets_detected": ["ASR (asr)", "UCT_Marks (uct_marks)"],
        "applicants_created": 42,
        "applicants_updated": 18,
        "applications_created": 50,
        "marks_created": 180,
        "marks_updated": 45,
        "rows_skipped": 3,
        "flagged_count": 2,
        "imported_at": "2025-10-15T14:30:00Z"
      },
      ...
    ]
    
    Useful for:
    - Tracking data freshness (when was the last import)
    - Audit trail (who imported what files)
    - Regression checking (comparison between imports)
    """
    try:
        history = import_service.get_import_history(
            db=db,
            program_id=program_id,
            skip=skip,
            limit=limit,
        )
        return history
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Query failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Upload and process import files
# ════════════════════════════════════════════════════════════════════════════

@router.post("/batch/{program_id}", response_model=ImportBatchResponse, status_code=status.HTTP_201_CREATED)
def import_batch(
    program_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_data")),
):
    """
    Upload and process batch files (ASR, marks, etc.) for a program.
    
    Requires: Admin role.
    
    Expected files:
    1. ASR_<date>.xlsx — Core applicant data (ASR sheet)
    2. UCT_Marks_<date>.xlsx or .csv — UCT course marks (optional)
    3. Other sheets as needed
    
    Flow (handled by import_service):
    1. Detect sheet types (ASR, UCT_Marks, etc)
    2. Parse each sheet
    3. Apply business logic:
       a. Deduplication (flag if student applied twice)
       b. Validation (check required fields)
       c. Mapping (student_number → Applicant, marks → Mark)
    4. Create/update records atomically
    5. Return summary (ImportBatchResponse)
    
    Returns:
    {
      "id": 5,
      "program_id": 1,
      "imported_by_id": 5,
      "filenames": ["ASR_Oct_2025.xlsx", "UCT_Marks_Oct.csv"],
      "sheets_detected": ["ASR (asr)", "UCTMarks (uct_marks)"],
      "unrecognized_sheets": [],
      "applicants_created": 42,
      "applicants_updated": 18,
      "applications_created": 50,
      "marks_created": 180,
      "marks_updated": 45,
      "rows_skipped": 3,
      "flagged_count": 2,
      "imported_at": "2025-10-15T14:30:00Z"
    }
    
    Side effects:
    - Creates/updates records in Applicant, Application, Mark tables
    - Logs all changes to AuditLog (one entry per field changed)
    - Creates ImportBatch record (for history/audit)
    - Triggers criteria_engine to recalculate decisions (if configured)
    
    Error handling:
    - If parse fails: returns HTTP 400 with details
    - If validation fails: returns HTTP 400 with problematic rows
    - If DB commit fails: rolls back and returns HTTP 500
    
    Note: Some rows may succeed while others fail. Check `rows_skipped`
    and `flagged_count` to identify issues.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    from io import BytesIO
    from openpyxl import load_workbook

    try:
        # Convert each upload into (filename, Workbook) — the shape
        # import_snapshot() actually expects. UploadFile.file is a
        # SpooledTemporaryFile; .read() gives the raw bytes.
        workbooks = [
            (f.filename, load_workbook(BytesIO(f.file.read()), data_only=True))
            for f in files
        ]

        import_result = import_service.import_snapshot(
            db=db,
            files=workbooks,
            program_id=program_id,
            imported_by=current_user.id,
        )

        # Persist the run as an ImportBatch row (for history/audit) — separate
        # step from import_snapshot itself, matching decision_service's
        # record-then-mark-exported pattern.
        batch = import_service.create_import_batch(
            db=db,
            program_id=program_id,
            imported_by=current_user.id,
            import_result=import_result,
            filenames=[f.filename for f in files],
        )

        # log_change() itself already infers CREATE from old_value=None —
        # no action_type kwarg, and the actor param is changed_by, not user_id.
        audit_service.log_change(
            db, "ImportBatch", batch.id, "create", None,
            f"{import_result.applicants_created} applicants created", current_user.id,
        )

        db.commit()
        return batch
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Parse error: {str(e)}")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# READ - Get details of a specific import batch
# ════════════════════════════════════════════════════════════════════════════

@router.get("/batch/{batch_id}", response_model=ImportBatchResponse)
def get_import_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_data")),
):
    """
    Fetch details of a specific import run.
    
    Example: GET /imports/batch/5
    
    Returns the ImportBatchResponse for batch #5, showing what was processed
    and summary counts.
    
    Useful for:
    - Reviewing what an admin imported
    - Checking if records were created as expected
    - Regression testing (compare import results over time)
    """
    batch = import_service.get_import_batch(db, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Import batch not found")
    return batch


# ════════════════════════════════════════════════════════════════════════════
# READ - Preview import (detect sheets without committing)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/preview/{program_id}")
def preview_import(
    program_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_data")),
):
    """
    Preview import without committing changes (dry-run).
    
    Useful before final import to:
    1. Verify files are correct format
    2. Check sheet detection works
    3. Spot errors before they hit the database
    
    Returns:
    {
      "files_submitted": 2,
      "sheets_detected": [
        {
          "filename": "ASR_Oct_2025.xlsx",
          "sheet_name": "asr",
          "type": "ASR",
          "row_count": 147,
          "sample_rows": [
            { "student_number": "SMTALI001", "first_name": "Alice", ... }
          ]
        }
      ],
      "unrecognized_sheets": [],
      "errors": [],
      "warnings": [
        "WARNING: 2 rows have missing email addresses"
      ]
    }
    
    No changes are made to the database.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    from io import BytesIO
    from openpyxl import load_workbook

    try:
        workbooks = [
            (f.filename, load_workbook(BytesIO(f.file.read()), data_only=True))
            for f in files
        ]
        preview = import_service.preview_import(
            db=db,
            program_id=program_id,
            files=workbooks,
        )
        return preview
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Parse error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preview failed: {str(e)}")

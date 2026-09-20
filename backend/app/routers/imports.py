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

import logging
from io import BytesIO, StringIO
import csv as csv_module

from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, status
from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole
from app.services import import_service, audit_service, criteria_service
from app.schemas.import_Batch import ImportBatchResponse

# ADDED: module-level logger. Unexpected exceptions are now logged here with
# a full traceback rather than being returned to the client as raw text —
# see the except blocks below for why.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/imports", tags=["imports"])


# ════════════════════════════════════════════════════════════════════════════
# ADDED: accepts CSV as well as real .xlsx/.xls — module level, not nested
# in either endpoint below, since BOTH import_batch and preview_import call it.
# ════════════════════════════════════════════════════════════════════════════

def _load_as_workbook(filename: str, file_bytes: bytes):
    """
    Loads an uploaded file as an openpyxl Workbook, accepting either a real
    .xlsx/.xls file OR a CSV — mirrors mark_service._read_marks_file's
    approach for the standalone marks endpoints (tries real Excel first
    regardless of what the filename claims, since a client's extension is
    not proof of content — see test_upload_file_types.py's "lying_extension"
    case — falls back to CSV only if that fails).

    A CSV has no concept of multiple sheets, so it's wrapped as a
    single-sheet Workbook. import_snapshot()/preview_import() don't need to
    know or care that a file started life as CSV — sheet-type detection
    reads headers, not sheet names or file extensions (see
    test_detects_asr_data_regardless_of_sheet_name), so the wrapped sheet is
    detected exactly like any other single-sheet upload.

    Unlike a real .xlsx (which can legitimately contain a MIX of recognized
    and unrecognized sheets — e.g. a bundled workbook with an extra "Notes"
    tab), a CSV can only ever be ONE sheet. If that one sheet doesn't match
    any recognized shape (ASR/UCTMarks/ITProcessing/Motivations), there is
    nothing else it could be, so it's rejected here rather than silently
    accepted as a no-op success — same reasoning as mark_service's
    required_header check: a silent no-op success is a worse failure mode
    than a clear rejection.
    """
    try:
        return load_workbook(BytesIO(file_bytes), data_only=True)
    except Exception:
        pass  # not a valid Excel file — try CSV next, don't give up yet

    try:
        # utf-8-sig strips a BOM if present — common in CSVs exported from
        # Excel on Windows (same reasoning as mark_service._read_marks_file).
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"Could not read '{filename}' as a valid Excel or CSV file.")

    rows = list(csv_module.reader(StringIO(text)))
    if not rows:
        raise ValueError(f"'{filename}' is empty.")

    if import_service._detect_sheet_type(set(rows[0]), filename) is None:
        raise ValueError(
            f"Could not recognize '{filename}' as an ASR, UCT marks, IT "
            f"processing, or motivations file — check its header row."
        )

    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    return wb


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
    except Exception:
        # CHANGED: no longer returns str(e) to the client — see import_batch below.
        logger.exception("Import history query failed for program_id=%s", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load import history. Please try again.",
        )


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

    Requires: "import_data" permission (admin).

    Expected files:
    1. ASR_<date>.xlsx — Core applicant data (ASR sheet)
    2. UCT_Marks_<date>.xlsx — UCT course marks (optional)
    3. A bundled HonoursApplicationProcessing workbook containing several
       of the above as separate sheets

    CSV is also accepted per-file (see _load_as_workbook above) — but since
    a CSV can only ever represent one sheet, a single combined CSV can't
    replace a bundled multi-sheet workbook. Upload one CSV per sheet type
    instead (e.g. an ASR CSV and a UCTMarks CSV as two separate files in
    the same request) if not using a real .xlsx.

    Flow (handled by import_service):
    1. Detect sheet types (ASR, UCTMarks, ITApplicationProcessing, Motivations)
    2. Parse each sheet
    3. Apply business logic (deduplication, validation, mapping)
    4. Create/update records
    5. Return summary (ImportBatchResponse)

    Side effects:
    - Creates/updates records in Applicant, Application, Mark tables
    - Logs all changes to AuditLog
    - Creates an ImportBatch record (for history/audit)

    Note: some rows may succeed while others fail. Check `rows_skipped` and
    `flagged_count` to identify issues — an individual bad row is skipped and
    reported rather than failing the whole batch.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    try:
        # Convert each upload into (filename, Workbook) — the shape
        # import_snapshot() actually expects. UploadFile.file is a
        # SpooledTemporaryFile; .read() gives the raw bytes.
        workbooks = [
            (f.filename, _load_as_workbook(f.filename, f.file.read()))
            for f in files
        ]

        import_result = import_service.import_snapshot(
            db=db,
            files=workbooks,
            program_id=program_id,
            imported_by=current_user.id,
        )

        # ADDED: new or changed marks (and new applicants) are classified
        # against the current thresholds straight away.
        criteria_service.recalculate_program(db, program_id, current_user.id)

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
        # ValueError messages originate in our own service code and are
        # written to be read by a user (e.g. "Criteria already exists for
        # program 1"), so they are safe to surface directly.
        raise HTTPException(status_code=400, detail=f"Parse error: {str(e)}")

    except Exception:
        db.rollback()
        # CHANGED: previously returned f"Import failed: {str(e)}" — the raw
        # Python exception text. That leaked internal implementation detail
        # straight to the browser: during development a NameError surfaced to
        # the user as "Import failed: name '_resolve_applicant' is not
        # defined", which is meaningless to an admin and exposes internal
        # structure to anyone else.
        #
        # The real exception (with full traceback, via logger.exception) is
        # recorded server-side, so developers lose no diagnostic detail —
        # while the user gets a message they can actually act on.
        logger.exception("Import failed for program_id=%s", program_id)
        raise HTTPException(
            status_code=500,
            detail="Import failed due to an unexpected error. Please check the "
                   "file format and try again, or contact an administrator.",
        )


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

    Useful for reviewing what an admin imported, checking records were created
    as expected, and comparing import results over time.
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
    Preview an import without committing changes (dry-run).

    Useful before a real import to verify file format, check sheet detection,
    and spot errors before they reach the database.

    No changes are made to the database — import_service.preview_import()
    never calls db.add() or db.flush(), so nothing here CAN write.

    Note: this endpoint works but is currently unused by the frontend.
    ASRImport.tsx's final version has a single "Upload and Import" button;
    the preview step was deliberately dropped to reduce surface area, not
    because anything here is broken.
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    try:
        workbooks = [
            (f.filename, _load_as_workbook(f.filename, f.file.read()))
            for f in files
        ]
        preview = import_service.preview_import(
            db=db,
            program_id=program_id,
            files=workbooks,
        )
        return preview

    except ValueError as e:
        # Same reasoning as import_batch — our own messages are user-facing.
        raise HTTPException(status_code=400, detail=f"Parse error: {str(e)}")

    except Exception:
        # CHANGED: same fix as import_batch — no raw exception text to the client.
        logger.exception("Preview failed for program_id=%s", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not preview this file. Please check it is a valid Excel file.",
        )
"""
app/routers/marks.py

Mark endpoints: import UCT marks, create external marks, verify marks.
UCT marks are batch-imported (admin) from spreadsheets.
External marks are manually entered (convenor/committee) from transcripts.

Requires: mark_service with import/create/verify functions.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole, MarkSource
from app.services import mark_service, audit_service, criteria_service
from app.schemas.mark import MarkCreate, MarkResponse, CourseMarkEntry

# ADDED: matches the pattern already in imports.py — see the except blocks
# below for why raw exception text no longer reaches the client.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/marks", tags=["marks"])

# ════════════════════════════════════════════════════════════════════════════
# READ - Get all marks for an applicant
# ════════════════════════════════════════════════════════════════════════════

@router.get("/applicant/{applicant_id}", response_model=list[MarkResponse])
def get_applicant_marks(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch all marks (UCT + external) for an applicant.
    """
    marks = mark_service.get_applicant_marks(db, applicant_id)
    return marks


# ════════════════════════════════════════════════════════════════════════════
# READ - Get marks by source (UCT or External)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/applicant/{applicant_id}/uct", response_model=list[MarkResponse])
def get_uct_marks(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch only UCT marks for an applicant (CSC05 pathway).
    """
    marks = mark_service.get_marks_by_source(db, applicant_id, MarkSource.UCT)
    return marks


@router.get("/applicant/{applicant_id}/external", response_model=list[MarkResponse])
def get_external_marks(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch only external marks for an applicant (CSC06 pathway).
    """
    marks = mark_service.get_marks_by_source(db, applicant_id, MarkSource.EXTERNAL)
    return marks


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Add a single mark (manual entry for external marks)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/", response_model=MarkResponse, status_code=status.HTTP_201_CREATED)
def create_mark(
    data: MarkCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("create_mark")),
):
    """
    Create a mark (typically external — manually entered from transcript).
    The Marks page uses PUT /applicant/{id}/course/{code} below instead.

    Requires: "create_mark" (admin and convener). Stored as verified.
    The mark must be 0-100 (checked by MarkCreate).
    
    Body:
    {
      "applicant_id": 5,
      "source": "external",
      "course_id": null,
      "mark": 78,
      "course_name": "Linear Algebra",
      "prev_institution": "University of Ghana",
      "equivalency_adjustment": 0.95
    }
    
    equivalency_adjustment is a multiplier for marks from another institution
    (e.g. 80% at University Y counted as 76% at UCT -> 0.95).
    """
    try:
        mark = mark_service.create_mark(db, data, created_by=current_user.id)
        # ADDED: a new mark can change the applicant's automated decision
        criteria_service.recalculate_for_applicant(db, data.applicant_id, current_user.id)
        db.commit()
        return mark
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Mark creation failed (applicant_id=%s)", data.applicant_id)
        raise HTTPException(
            status_code=500,
            detail="Could not create the mark. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Verify a mark (mark it as checked/approved)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/{mark_id}/verify")
def verify_mark(
    mark_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("verify_mark")),
):
    """
    Mark a previously-pending mark as verified (checked/approved).

    Requires: Admin or Convenor role (see PERMISSIONS — both hold "verify_mark").

    Used when:
    1. An admin imports UCT marks -> all start as pending verification
    2. Convenor/committee reviews and approves each mark
    3. This endpoint is called to mark them verified

    Delegates to mark_service.verify_mark(), which is the one place allowed
    to change verified/status (see mark_service's own docstring) and already
    logs the change — reimplementing that here would risk the two paths
    drifting apart.
    """
    from app.models import MarkStatus

    try:
        mark = mark_service.verify_mark(db, mark_id, MarkStatus.VERIFIED, verified_by=current_user.id)
        # ADDED: a newly verified mark now counts toward the average
        criteria_service.recalculate_for_applicant(db, mark.applicant_id, current_user.id)
        db.commit()
        return {"message": "Mark verified", "mark_id": mark.id}
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Mark verification failed (mark_id=%s)", mark_id)
        raise HTTPException(
            status_code=500,
            detail="Could not verify the mark. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# IMPORT - Batch import UCT marks from spreadsheet
# ════════════════════════════════════════════════════════════════════════════

@router.post("/import/uct")
def import_uct_marks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_marks")),
):
    """
    Admin imports a CSV/Excel spreadsheet of UCT marks (from PeopleSoft).
    
    Requires: Admin role.
    
    Expected format:
    student_number | CSC2001F | CSC2002S | CSC3002F | CSC3003S
    SMTALI001      | 72       | 68       | 75       | 71
    SMTBOB002      | 85       | 80       | 88       | 82
    
    Flow:
    1. Parse file (CSV/XLSX)
    2. For each row:
       a. Find applicant by student_number
       b. Create/update Mark for each course
       c. Log each change to AuditLog
       d. Stored as verified (the values come straight from PeopleSoft)
    3. Return summary: { created: 50, updated: 12, errors: 2, flagged: 1 }

    Marks outside 0-100 are skipped and reported. Afterwards every
    programme's automated decisions are recalculated.
    """
    try:
        summary = mark_service.import_uct_marks(
            db=db,
            file_bytes=file.file.read(),
            filename=file.filename,
            imported_by=current_user.id,
        )
        # ADDED: imported marks can change automated decisions
        criteria_service.recalculate_every_program(db, current_user.id)
        db.commit()
        return summary
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("UCT marks import failed (filename=%s)", file.filename)
        raise HTTPException(
            status_code=500,
            detail="Import failed. Please check the file format and try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# IMPORT - Batch import External marks from spreadsheet (CSC06)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/import/external")
def import_external_marks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("import_marks")),
):
    """
    Convenor/admin imports a CSV/Excel of external (CSC06) marks.
    Unlike UCT marks (which come from PeopleSoft), external marks are manually
    extracted from student transcripts and entered here.
    
    Expected format:
    student_number | course_name | mapped_course | mark | institution | adjustment
    SMTALI001      | Linear Alg  | CSC2001F      | 78   | Univ Ghana   | 0.95
    
    Returns:
    {
      "created": 30,
      "updated": 5,
      "errors": 2,
      "flagged": 1,
      "message": "Import complete"
    }
    """
    try:
        summary = mark_service.import_external_marks(
            db=db,
            file_bytes=file.file.read(),
            filename=file.filename,
            imported_by=current_user.id,
        )
        # ADDED: imported marks can change automated decisions
        criteria_service.recalculate_every_program(db, current_user.id)
        db.commit()
        return summary
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("External marks import failed (filename=%s)", file.filename)
        raise HTTPException(
            status_code=500,
            detail="Import failed. Please check the file format and try again.",
        )

# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Bulk-verify all pending marks for a program
# ════════════════════════════════════════════════════════════════════════════

@router.post("/verify-all/{program_id}")
def verify_all_pending_marks(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("verify_mark")),
):
    """
    ADDED: verifies every pending mark for a program in one action.

    Exists because imports create marks as PENDING_VERIFICATION, and
    unverified marks are excluded from every average and ranking — so a
    freshly imported cohort has no usable averages at all until verification
    happens. With hundreds of marks per import, the per-mark endpoint above
    isn't a practical way to get there.

    See mark_service.verify_all_pending_for_program's docstring for the full
    reasoning, including the open question about transcript upload that makes
    per-mark review meaningful.

    Permission: "verify_mark" — same as the single-mark endpoint (admin and
    convener, per user_service.PERMISSIONS).
    """
    try:
        summary = mark_service.verify_all_pending_for_program(
            db, program_id, verified_by=current_user.id
        )
        # ADDED: newly verified marks now count toward averages
        criteria_service.recalculate_program(db, program_id, current_user.id)
        db.commit()
        return summary
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Bulk mark verification failed (program_id=%s)", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not verify marks. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# ADDED: direct mark entry (the Marks screen)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/grid/{program_id}")
def get_marks_grid(
    program_id: int,
    source: str | None = Query(None, pattern="^(csc05|csc06)$"),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Every applicant in the programme with their CSC2001F / CSC2002S /
    CSC3002F / CSC3003S marks, optionally one pathway only (?source=csc05).
    """
    return mark_service.marks_grid(db, program_id, source)


@router.put("/applicant/{applicant_id}/course/{course_code}")
def set_course_mark(
    applicant_id: int,
    course_code: str,
    data: CourseMarkEntry,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("enter_marks")),
):
    """
    Enter, change or clear ({"mark": null}) one course mark. Typed-in marks
    count as verified. Admin, convener and committee members.
    """
    try:
        mark = mark_service.set_course_mark(db, applicant_id, course_code, data.mark, current_user.id)
        # ADDED: the changed mark can change the applicant's automated decision
        criteria_service.recalculate_for_applicant(db, applicant_id, current_user.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Mark entry failed (applicant_id=%s, course=%s)", applicant_id, course_code)
        raise HTTPException(status_code=500, detail="Could not save the mark. Please try again.")
    return {"applicant_id": applicant_id, "course": course_code, "mark": mark.mark if mark else None}

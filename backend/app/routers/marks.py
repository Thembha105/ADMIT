"""
app/routers/marks.py

Mark endpoints: import UCT marks, create external marks, verify marks.
UCT marks are batch-imported (admin) from spreadsheets.
External marks are manually entered (convenor/committee) from transcripts.

Requires: mark_service with import/create/verify functions.
"""

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_role
from app.models import UserRole, MarkSource
from app.services import mark_service, audit_service
from app.schemas.mark import MarkCreate, MarkResponse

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
    current_user=Depends(require_role(UserRole.CONVENER, UserRole.COMMITTEE_MEMBER)),
):
    """
    Create a mark (typically external — manually entered from transcript).
    
    Requires: Convenor or Committee Member role.
    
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
    
    Equivalency adjustment is a lookup from institution equivalency table
    (e.g., 80% from University Y = 76% equivalent at UCT, so 0.95 factor).
    """
    try:
        mark = mark_service.create_mark(
            db=db,
            data=data,
            created_by=current_user.id,
        )
        db.commit()
        
        # Auto-trigger ranking recalculation (if needed by ranking_service)
        # This could be done here or asynchronously — depends on your arch
        
        return mark
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Mark creation failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Verify a mark (mark it as checked/approved)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/{mark_id}/verify")
def verify_mark(
    mark_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(UserRole.ADMIN, UserRole.CONVENER)),
):
    """
    Mark a previously-pending mark as verified (checked/approved).
    
    Requires: Admin or Convenor role.
    
    Used when:
    1. An admin imports UCT marks → all start as pending verification
    2. Convenor/committee reviews and approves each mark
    3. This endpoint is called to mark them verified
    
    Logging: Audit log entry created showing mark changed from pending → verified.
    """
    mark = mark_service.get_mark(db, mark_id)
    if not mark:
        raise HTTPException(status_code=404, detail="Mark not found")
    
    try:
        from app.models import MarkStatus
        old_status = mark.status
        mark.verified = True
        mark.status = MarkStatus.VERIFIED
        
        audit_service.log_change(
            db=db,
            table_name="Mark",
            record_id=mark_id,
            field_changed="verified",
            old_value=str(old_status),
            new_value="verified",
            action_type="update",
            user_id=current_user.id,
        )
        
        db.commit()
        return {"message": "Mark verified", "mark_id": mark_id}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Verification failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# IMPORT - Batch import UCT marks from spreadsheet
# ════════════════════════════════════════════════════════════════════════════

@router.post("/import/uct")
def import_uct_marks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_role(UserRole.ADMIN)),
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
       d. Mark as status=PENDING_VERIFICATION (awaits convenor review)
    3. Return summary: { created: 50, updated: 12, errors: 2, flagged: 1 }
    
    All marks start as unverified (verified=false). Convenor must explicitly
    verify each one via /marks/{mark_id}/verify endpoint.
    """
    try:
        summary = mark_service.import_uct_marks(
            db=db,
            file=file,
            imported_by=current_user.id,
        )
        db.commit()
        return summary
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# IMPORT - Batch import External marks from spreadsheet (CSC06)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/import/external")
def import_external_marks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(require_role(UserRole.ADMIN, UserRole.CONVENER)),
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
            file=file,
            imported_by=current_user.id,
        )
        db.commit()
        return summary
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import failed: {str(e)}")

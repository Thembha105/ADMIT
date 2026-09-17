"""
app/routers/criteria.py

Criteria endpoints: set and view admission thresholds per program.
Only convenors can set criteria; everyone can view.

Requires: criteria_service with CRUD + recalculation functions.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole
from app.services import criteria_service, audit_service
from app.schemas.criteria import CriteriaCreate, CriteriaResponse

router = APIRouter(prefix="/api/criteria", tags=["criteria"])

# ════════════════════════════════════════════════════════════════════════════
# READ - Get criteria for a program
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}", response_model=CriteriaResponse)
def get_criteria(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch admission criteria (thresholds) for a program.
    
    Returns:
    {
      "id": 1,
      "program_id": 1,
      "threshold_accept": 72.0,
      "threshold_reject": 60.0,
      "weighting_rules": null
    }
    
    threshold_accept: Minimum average to auto-accept (above this = ranked for acceptance)
    threshold_reject: Maximum average to auto-reject (below this = ranked for rejection)
    Anything in between = borderline (goes to committee vote)
    """
    criteria = criteria_service.get_criteria(db, program_id)
    if not criteria:
        raise HTTPException(status_code=404, detail="Criteria not found for this program")
    return criteria


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Initialize criteria for a new program
# ════════════════════════════════════════════════════════════════════════════

@router.post("/", response_model=CriteriaResponse, status_code=status.HTTP_201_CREATED)
def create_criteria(
    data: CriteriaCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("set_criteria")),
):
    """
    Initialize admission criteria for a program (convenor-only).
    
    Requires: Convenor role.
    
    Body:
    {
      "program_id": 1,
      "threshold_accept": 72.0,
      "threshold_reject": 60.0,
      "weighting_rules": null
    }
    
    Note: Each program can have at most ONE criteria row (unique constraint
    in models.py). Attempting to create criteria for a program that already
    has one will raise an error.
    """
    try:
        criteria = criteria_service.create_criteria(
            db=db,
            program_id=data.program_id,
            threshold_accept=data.threshold_accept,
            threshold_reject=data.threshold_reject,
            weighting_rules=data.weighting_rules,
            created_by=current_user.id,
        )
        db.commit()
        return criteria
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Creation failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Modify thresholds for a program
# ════════════════════════════════════════════════════════════════════════════

@router.patch("/{program_id}", response_model=CriteriaResponse)
def update_criteria(
    program_id: int,
    data: CriteriaCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("set_criteria")),
):
    """
    Update admission thresholds for a program (convenor-only).
    
    Requires: Convenor role.
    
    Example: Convenor decides to raise acceptance threshold from 70 to 72.
    
    Body:
    {
      "threshold_accept": 72.0,
      "threshold_reject": 60.0,
      "weighting_rules": null
    }
    
    CRITICAL: After threshold change, ALL pending applications must be
    re-evaluated against new criteria. This endpoint triggers that recalculation.
    
    Flow:
    1. Update Criteria row
    2. Log old/new thresholds to AuditLog
    3. Recalculate ALL pending applications in this program
    4. Create new AdmissionDecision records if rankings changed
    5. Notify committee of changes (optional — future feature)
    """
    criteria = criteria_service.get_criteria(db, program_id)
    if not criteria:
        raise HTTPException(status_code=404, detail="Criteria not found for this program")
    
    try:
        old_threshold_accept = criteria.threshold_accept
        old_threshold_reject = criteria.threshold_reject
        
        # Update thresholds
        # REMOVED: the manual audit_service.log_change() calls that used to
        # be here (for threshold_accept and threshold_reject) are gone.
        # criteria_service.update_criteria() already logs each changed field
        # internally (see its own docstring/loop) — calling log_change() again
        # here wrote a second, duplicate audit row for the same event.
        updated_criteria = criteria_service.update_criteria(
            db=db,
            program_id=program_id,
            threshold_accept=data.threshold_accept,
            threshold_reject=data.threshold_reject,
            weighting_rules=data.weighting_rules,
            updated_by=current_user.id,
        )

        # Recalculate every application in this program against the new
        # thresholds — a threshold change can silently invalidate prior
        # accept/reject calls, so this makes re-evaluation automatic.
        criteria_service.recalculate_all_decisions(db, program_id, current_user.id)
        
        db.commit()
        return updated_criteria
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Update failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# HELPER - Get ranking summary for a program (preview before setting criteria)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}/ranking-preview")
def get_ranking_preview(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Preview ranking distribution for a program (how many students would be
    accepted/borderline/rejected at various thresholds).
    
    Useful for convenor to decide on reasonable thresholds before setting them.
    
    Returns:
    {
      "average_min": 45.5,
      "average_max": 95.0,
      "applicants_total": 150,
      "thresholds": [
        { "threshold": 70, "accept_count": 80, "borderline_count": 40, "reject_count": 30 },
        { "threshold": 72, "accept_count": 75, "borderline_count": 45, "reject_count": 30 },
        { "threshold": 75, "accept_count": 60, "borderline_count": 50, "reject_count": 40 },
      ]
    }
    """
    try:
        preview = criteria_service.get_ranking_preview(db, program_id)
        return preview
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preview failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# HELPER - Get qualification summary for a program (thresholds already set)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}/qualification-summary")
def get_qualification_summary(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    How many of this program's applicants qualify (accept/borderline/reject)
    against the criteria thresholds actually set right now for this program —
    the counts the Criteria page shows next to "Current Criteria". Distinct
    from /ranking-preview above, which sweeps a set of candidate thresholds
    not yet committed to.

    Returns:
    {
      "program_id": 1,
      "threshold_accept": 72.0,
      "threshold_reject": 60.0,
      "applicants_total": 150,
      "accept_count": 80,
      "borderline_count": 40,
      "reject_count": 25,
      "not_yet_ranked_count": 5
    }
    """
    summary = criteria_service.get_qualification_summary(db, program_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Criteria not found for this program")
    return summary

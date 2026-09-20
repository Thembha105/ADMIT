"""
app/routers/criteria.py

Criteria endpoints: set and view admission thresholds per (programme, pathway).
Only conveners can set criteria; everyone can view.

CHANGED: criteria are now scoped per pathway, not just per programme. CSC05
(internal) and CSC06 (external/IT) applicants are held to different admission
standards — see the criteria-per-pathway migration and the client brief
("criteria vary by applicant institution and programme"). Every endpoint that
used to take only program_id now also takes a pathway (source), except the
plain GET /{program_id}, which returns BOTH rows so the Criteria page can
render its two sections in one request.

Requires: criteria_service with CRUD + recalculation functions.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import ApplicantPathway
from app.services import criteria_service
from app.schemas.criteria import CriteriaCreate, CriteriaUpdate, CriteriaResponse

# ADDED: matches the pattern already in imports.py — see the except blocks
# below for why raw exception text no longer reaches the client.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/criteria", tags=["criteria"])

# ════════════════════════════════════════════════════════════════════════════
# READ - Get both pathways' criteria for a programme
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}", response_model=list[CriteriaResponse])
def list_criteria(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch both criteria rows (CSC05 and CSC06) for a programme in one call —
    what the Criteria page needs to render its two sections without firing
    two requests.

    Returns:
    [
      {"id": 1, "program_id": 1, "source": "csc05", "threshold_accept": 82.0, "threshold_reject": 70.0, "weighting_rules": null},
      {"id": 2, "program_id": 1, "source": "csc06", "threshold_accept": 75.0, "threshold_reject": 65.0, "weighting_rules": null}
    ]

    Empty list means neither pathway has criteria set yet — not a 404, since
    "no criteria configured" is a normal state for a new programme, not an
    error.
    """
    return criteria_service.get_all_criteria(db, program_id)


# ════════════════════════════════════════════════════════════════════════════
# READ - Get criteria for one specific pathway
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}/{source}", response_model=CriteriaResponse)
def get_criteria(
    program_id: int,
    source: ApplicantPathway,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch admission criteria for one pathway of a programme.

    threshold_accept: minimum average to auto-accept
    threshold_reject: maximum average to auto-reject
    Anything in between = borderline (goes to committee vote)
    """
    criteria = criteria_service.get_criteria(db, program_id, source)
    if not criteria:
        raise HTTPException(
            status_code=404,
            detail=f"No criteria set for program {program_id}, pathway {source.value}",
        )
    return criteria


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Initialize criteria for one pathway
# ════════════════════════════════════════════════════════════════════════════

@router.post("/", response_model=CriteriaResponse, status_code=status.HTTP_201_CREATED)
def create_criteria(
    data: CriteriaCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("set_criteria")),
):
    """
    Initialize admission criteria for one pathway of a programme (convener-only).

    Body:
    {
      "program_id": 1, "source": "csc05",
      "threshold_accept": 82.0, "threshold_reject": 70.0,
      "weighting_rules": {"included_courses": ["CSC2001F", "CSC2002S"]}
    }

    Note: each (programme, pathway) pair can have at most ONE criteria row
    (unique constraint in models.py). A programme legitimately has two rows —
    one per pathway — which is not an error; a second row for the SAME
    pathway is.
    """
    try:
        criteria = criteria_service.create_criteria(
            db=db,
            program_id=data.program_id,
            source=data.source,
            threshold_accept=data.threshold_accept,
            threshold_reject=data.threshold_reject,
            weighting_rules=data.weighting_rules,
            created_by=current_user.id,
        )
        # ADDED: the first save of a pathway's thresholds classifies its
        # applicants straight away — before, only a later edit (PATCH) did,
        # so no automated decisions existed until thresholds changed twice.
        db.flush()
        criteria_service.recalculate_all_decisions(
            db, data.program_id, data.source, triggered_by=current_user.id,
        )
        db.commit()
        return criteria
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception(
            "Criteria creation failed (program_id=%s, source=%s)", data.program_id, data.source,
        )
        raise HTTPException(
            status_code=500,
            detail="Could not create criteria. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Modify thresholds for one pathway
# ════════════════════════════════════════════════════════════════════════════

@router.patch("/{program_id}/{source}", response_model=CriteriaResponse)
def update_criteria(
    program_id: int,
    source: ApplicantPathway,
    data: CriteriaUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("set_criteria")),
):
    """
    Update admission thresholds for one pathway of a programme (convener-only).

    CHANGED: program_id and source now come from the URL, not the body — a
    client can no longer accidentally move a criteria row to a different
    programme or pathway via PATCH. The body (CriteriaUpdate) now has every
    field OPTIONAL, so changing just threshold_accept no longer requires
    resending threshold_reject and weighting_rules too.

    Body (all fields optional):
    { "threshold_accept": 85.0 }

    CRITICAL: after a threshold change, every application on THIS PATHWAY
    (not the other one) is re-evaluated — a threshold change can silently
    invalidate prior accept/reject calls for applicants judged by it.
    """
    try:
        updated_criteria = criteria_service.update_criteria(
            db=db,
            program_id=program_id,
            source=source,
            threshold_accept=data.threshold_accept,
            threshold_reject=data.threshold_reject,
            weighting_rules=data.weighting_rules,
            updated_by=current_user.id,
        )

        # CHANGED: scoped to this pathway only — see recalculate_all_decisions's
        # own docstring for why changing CSC06 thresholds must not touch
        # CSC05 applicants.
        criteria_service.recalculate_all_decisions(db, program_id, source, current_user.id)

        db.commit()
        return updated_criteria
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception(
            "Criteria update failed (program_id=%s, source=%s)", program_id, source,
        )
        raise HTTPException(
            status_code=500,
            detail="Could not update criteria. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# HELPER - Ranking preview for one pathway
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}/{source}/ranking-preview")
def get_ranking_preview(
    program_id: int,
    source: ApplicantPathway,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Preview ranking distribution for one pathway (how many applicants would be
    accepted/borderline/rejected at various thresholds).

    CHANGED: scoped to a pathway — a combined CSC05+CSC06 preview would mix
    two cohorts governed by two different threshold sets, which is meaningless
    to a convener deciding on one of them.

    Useful for a convener deciding on reasonable thresholds before setting them.
    """
    try:
        preview = criteria_service.get_ranking_preview(db, program_id, source)
        return preview
    except Exception:
        logger.exception(
            "Ranking preview failed (program_id=%s, source=%s)", program_id, source,
        )
        raise HTTPException(
            status_code=500,
            detail="Could not build the ranking preview. Please try again.",
        )

# ════════════════════════════════════════════════════════════════════════════
# HELPER - How many applicants qualify under the thresholds CURRENTLY set
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{program_id}/{source}/qualification-summary")
def get_qualification_summary(
    program_id: int,
    source: ApplicantPathway,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    ADDED: how many of this pathway's applicants qualify to accept, sit
    borderline, or qualify to reject against the thresholds actually saved
    right now — the counts shown under "Current Criteria" on the Criteria page.

    Distinct from /ranking-preview above, which sweeps candidate thresholds
    not yet committed to; this reports the threshold in effect.

    Scoped to a pathway for the same reason as the preview: CSC05 and CSC06
    have their own thresholds, so a combined count would be meaningless.

    Returns:
    {
      "program_id": 1,
      "source": "csc05",
      "threshold_accept": 82.0,
      "threshold_reject": 70.0,
      "applicants_total": 150,
      "accept_count": 60,
      "borderline_count": 42,
      "reject_count": 46,
      "not_yet_ranked_count": 2
    }

    404 means this pathway has no thresholds saved yet — a normal state before
    a convener saves for the first time, which the page shows as "not saved
    yet" rather than as zero qualifying applicants.
    """
    summary = criteria_service.get_qualification_summary(db, program_id, source)
    if summary is None:
        raise HTTPException(
            status_code=404,
            detail=f"Criteria not found for this program and pathway ({source.value})",
        )
    return summary
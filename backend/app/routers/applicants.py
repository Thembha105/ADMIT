"""
app/routers/applicants.py

Applicant endpoints: list, view, create, update.
Used by admin (manage applicants) and convenor/committee (view applicants for decisions).

Requires: applicant_service with CRUD functions.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole, ApplicantPathway, ApplicationStatus
from app.services import applicant_service, audit_service
from app.schemas.applicant import ApplicantResponse, ApplicantCreate, ApplicantUpdate

# ADDED: matches the pattern already in imports.py — unexpected exceptions
# are logged here with a full traceback rather than returned to the client
# as raw text (see the except blocks below for why).
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/applicants", tags=["applicants"])

# ════════════════════════════════════════════════════════════════════════════
# READ - List all applicants (with filtering)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/", response_model=list[ApplicantResponse])
def list_applicants(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    program_id: int | None = Query(None),
    source: ApplicantPathway | None = Query(None),
    status: ApplicationStatus | None = Query(None),  # CHANGED: typed, so a bad value is a 422 not a 500
    query: str | None = Query(None, min_length=1),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    """
    List all applicants with optional filtering.
    
    Query params:
    - program_id: Filter by program (CSC05/CSC06)
    - source: Filter by pathway (csc05 or csc06)
    - status: Filter by application status (applied/reviewed/ready_to_register)
    - query: Search by name or student number (case-insensitive)
    - skip: Pagination offset (default 0)
    - limit: Max results per page (default 50, max 100)
    
    Returns list of applicants sorted by student number.
    """
    try:
        applicants = applicant_service.search_applicants(
            db=db,
            program_id=program_id,
            source=source,
            status=status,
            query=query,
        )
        # Apply pagination
        paginated = applicants[skip : skip + limit]
        return paginated
    except Exception:
        # CHANGED: previously returned f"Search failed: {str(e)}" — the raw
        # exception text. The real error is logged server-side with a full
        # traceback; the client gets a message they can actually act on.
        logger.exception("Applicant search failed (program_id=%s, query=%r)", program_id, query)
        raise HTTPException(
            status_code=500,
            detail="Could not search applicants. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# READ - Get single applicant (basic info)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{applicant_id}", response_model=ApplicantResponse)
def get_applicant(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch basic applicant info (name, email, pathway, etc.)
    Does NOT include marks or detailed application status — lightweight endpoint.
    """
    applicant = applicant_service.get_applicant(db, applicant_id)
    if not applicant:
        raise HTTPException(status_code=404, detail="Applicant not found")
    return applicant


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Register new applicant
# ════════════════════════════════════════════════════════════════════════════

@router.post("/", response_model=ApplicantResponse, status_code=status.HTTP_201_CREATED)
def create_applicant(
    data: ApplicantCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_applicants")),
):
    """
    Create a new applicant record.
    
    Requires: Admin role.
    
    Body:
    {
      "student_number": "SMTALI001",
      "first_name": "Alice",
      "last_name": "Smith",
      "email": "alice@uct.ac.za",
      "source": "csc05",
      "institution": null
    }
    """
    try:
        applicant = applicant_service.create_applicant(
            db=db,
            student_number=data.student_number,
            first_name=data.first_name,
            last_name=data.last_name,
            email=data.email,
            source=data.source,
            institution=data.institution,
            created_by=current_user.id,
        )
        db.commit()
        return applicant
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Applicant creation failed (student_number=%s)", data.student_number)
        raise HTTPException(
            status_code=500,
            detail="Could not create the applicant. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Modify applicant (motivation + other editable fields)
# ════════════════════════════════════════════════════════════════════════════

@router.patch("/{applicant_id}", response_model=ApplicantResponse)
def update_applicant(
    applicant_id: int,
    data: ApplicantUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("edit_applicant")),
):
    """
    Update applicant info (motivation, contact details, etc.)
    
    Requires: Admin or Convenor role.
    
    Body (all fields optional):
    {
      "motivation_text": "I want to study CS because...",
      "motivation_submitted_at": "2025-01-15T10:30:00Z",
      "motivation_included_in_review": true
    }
    
    Note: student_number and source are NOT editable — these come from import data.
    """
    applicant = applicant_service.get_applicant(db, applicant_id)
    if not applicant:
        raise HTTPException(status_code=404, detail="Applicant not found")
    
    try:
        # Prepare updates dict (exclude None values)
        updates = {k: v for k, v in data.model_dump().items() if v is not None}
        
        if not updates:
            return applicant  # No updates provided
        
        updated = applicant_service.update_applicant(
            db=db,
            applicant_id=applicant_id,
            updates=updates,
            updated_by=current_user.id,
        )
        db.commit()
        return updated
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Applicant update failed (applicant_id=%s)", applicant_id)
        raise HTTPException(
            status_code=500,
            detail="Could not update the applicant. Please try again.",
        )


# ════════════════════════════════════════════════════════════════════════════
# READ - Get applicant with full details (marks + motivation + applications)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{applicant_id}/full")
def get_applicant_full(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Fetch FULL applicant profile: personal info + all marks (UCT/external) +
    motivation + applications.

    Requires: view_all (every role).
    
    Returns:
    {
      "id": 5,
      "student_number": "SMTALI001",
      "first_name": "Alice",
      "last_name": "Smith",
      "email": "alice@uct.ac.za",
      "source": "csc06",
      "institution": "University of Ghana",
      "motivation_text": "I want to study CS because...",
      "motivation_included_in_review": true,
      "marks": [
        { "id": 1, "course_id": "CSC2001F", "mark": 72, "status": "verified" },
        ...
      ],
      "applications": [
        { "id": 1, "program_id": 1, "status": "reviewed" },
        ...
      ]
    }
    """
    applicant = applicant_service.get_applicant(db, applicant_id)
    if not applicant:
        raise HTTPException(status_code=404, detail="Applicant not found")

    # CHANGED: built explicitly — returning the ORM object only serialised
    # the applicant's own columns, never the marks and applications the
    # docstring promises.
    return {
        "id": applicant.id,
        "student_number": applicant.student_number,
        "first_name": applicant.first_name,
        "last_name": applicant.last_name,
        "email": applicant.email,
        "source": applicant.source.value if applicant.source else None,
        "institution": applicant.institution,
        "motivation_text": applicant.motivation_text,
        "motivation_included_in_review": applicant.motivation_included_in_review,
        "marks": [
            {
                "id": m.id,
                "course_id": m.course_id,
                "course_name": m.course_name,
                "mark": m.mark,
                "status": m.status.value if m.status else None,
            }
            for m in applicant.marks
        ],
        "applications": [
            {"id": a.id, "program_id": a.program_id, "status": a.status.value}
            for a in applicant.applications
        ],
    }

# ════════════════════════════════════════════════════════════════════════════
# READ - Composite list for the Applicants page (identity + status + decision + average)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/list/{program_id}")
def list_applicants_for_program(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    ADDED: backs the Applicants page, which needs data spanning four tables
    (Applicant, Application, AdmissionDecision, Mark) in a single response.

    The existing GET /api/applicants/ returns ApplicantResponse only — no
    application status, no decision, no average.

    No response_model: the shape is a composite dict assembled by the
    service, not a single ORM object, so there's no existing schema that
    matches it. The service returns plain dicts with exactly the fields
    listed below and nothing else, so there's no risk of leaking internal
    fields the way a bare ORM object would.

    Returns per applicant:
      id, student_number, first_name, last_name, source, institution,
      application_id, application_status, decision_status, average, marks_count,
      asr_program_action, asr_program_status, asr_program_reason, asr_mismatch

    `average` is null when the applicant can't be ranked yet (a UCT applicant
    needs 3 verified marks — see mark_service.average_of_marks).
    """
    try:
        return applicant_service.list_applicants_for_program(db, program_id)
    except Exception:
        logger.exception("Failed to list applicants for program_id=%s", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load applicants. Please try again.",
        )
"""
app/routers/applicants.py

Applicant endpoints: list, view, create, update.
Used by admin (manage applicants) and convenor/committee (view applicants for decisions).

Requires: applicant_service with CRUD functions.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_role
from app.models import UserRole, ApplicantPathway
from app.services import applicant_service, audit_service
from app.schemas.applicant import ApplicantResponse, ApplicantCreate, ApplicantUpdate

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
    status: str | None = Query(None),
    query: str | None = Query(None, min_length=1),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    """
    List all applicants with optional filtering.
    
    Query params:
    - program_id: Filter by program (CSC05/CSC06)
    - source: Filter by pathway (csc05 or csc06)
    - status: Filter by application status (applied/reviewed/decision_pending)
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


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
    current_user=Depends(require_role(UserRole.ADMIN)),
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
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Creation failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# UPDATE - Modify applicant (motivation + other editable fields)
# ════════════════════════════════════════════════════════════════════════════

@router.patch("/{applicant_id}", response_model=ApplicantResponse)
def update_applicant(
    applicant_id: int,
    data: ApplicantUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(UserRole.ADMIN, UserRole.CONVENER)),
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
        updates = {k: v for k, v in data.dict().items() if v is not None}
        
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
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Update failed: {str(e)}")


# ════════════════════════════════════════════════════════════════════════════
# READ - Get applicant with full details (marks + motivation + applications)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/{applicant_id}/full")
def get_applicant_full(
    applicant_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(UserRole.CONVENER, UserRole.COMMITTEE_MEMBER)),
):
    """
    Fetch FULL applicant profile: personal info + all marks (UCT/external) + 
    motivation + applications.
    
    Requires: Convenor or Committee Member role (restricted view for decision-making).
    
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
    
    # Load relationships (marks, applications)
    from sqlalchemy.orm import joinedload
    applicant = (
        db.query(applicant.__class__)
        .options(
            joinedload(applicant.__class__.marks),
            joinedload(applicant.__class__.applications),
        )
        .get(applicant_id)
    )
    
    return applicant

"""
app/routers/decisions.py

Decision endpoints: view decisions, create/override decisions, export to ASR.
Convenor/committee view ranked applicants and vote on borderline cases.
Admin exports finalized decisions back to ASR system.

Requires: decision_service with read/write/export functions.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import UserRole
from app.services import decision_service, audit_service

logger = logging.getLogger(__name__)
from app.schemas.decision import DecisionCreate, DecisionResponse

router = APIRouter(prefix="/api/decisions", tags=["decisions"])

# ════════════════════════════════════════════════════════════════════════════
# READ - Get latest decision for an application
# ════════════════════════════════════════════════════════════════════════════

@router.get("/application/{application_id}", response_model=DecisionResponse)
def get_latest_decision(
    application_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch the most recent decision for an application.
    
    Returns:
    {
      "id": 5,
      "application_id": 10,
      "decision_status": "Firm Offer",
      "decision_type": "automated",
      "condition_text": null,
      "decision_date": "2025-08-15T14:30:00Z",
      "exported_at": "2025-08-20T09:15:00Z"
    }
    """
    decision = decision_service.get_latest_decision(db, application_id)
    if not decision:
        raise HTTPException(status_code=404, detail="No decision found for this application")
    return decision


# ════════════════════════════════════════════════════════════════════════════
# READ - Get decision history for an application
# ════════════════════════════════════════════════════════════════════════════

@router.get("/application/{application_id}/history", response_model=list[DecisionResponse])
def get_decision_history(
    application_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    The decision rows for an application, oldest first. Each application has
    one decision row (updated in place), so this is normally a list of one;
    the full history of changes is in the audit log
    (GET /api/audit/AdmissionDecision/{decision_id}).
    """
    decisions = decision_service.get_decision_history(db, application_id)
    return decisions


# ════════════════════════════════════════════════════════════════════════════
# READ - Get all decisions for a program (for export/bulk review)
# ════════════════════════════════════════════════════════════════════════════

@router.get("/program/{program_id}", response_model=list[DecisionResponse])
def get_program_decisions(
    program_id: int,
    status_filter: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Fetch all decisions for a program (optionally filtered by decision status).
    
    Query params:
    - status_filter: exact decision wording, e.g. "Firm Offer"
    
    Used by:
    - Convenor to review all decisions before export
    - Admin to prepare export file
    """
    try:
        decisions = decision_service.get_program_decisions(
            db=db,
            program_id=program_id,
            status_filter=status_filter,
        )
        return decisions
    except Exception:
        logger.exception("Fetch failed")
        raise HTTPException(status_code=500, detail="Fetch failed. Please try again or contact an administrator.")


# ════════════════════════════════════════════════════════════════════════════
# CREATE - Make or override a decision (manual decision-making)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/", response_model=DecisionResponse, status_code=status.HTTP_201_CREATED)
def create_decision(
    data: DecisionCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("record_decision")),
):
    """
    Record the convener's decision for an application (first decision or an
    override of the automated / committee outcome).

    Requires: the "record_decision" permission — the convener only.
    Committee members vote instead (see committee_votes router).

    Body:
    {
      "application_id": 10,
      "decision_status": "Conditional Offer: Change application from CSC05 to CSC06",
      "condition_text": null
    }

    decision_status is stored exactly as sent and is what the ASR export's
    Decision column shows.

    CHANGED: decision_type is always set here to "convener_decision", whatever
    the request says. That type is what protects the decision from being
    overwritten by a threshold recalculation and what moves the applicant's
    Status (a convener's Firm Offer -> Ready to register), so it must not
    depend on the browser sending the right string.

    Logging: the decision service writes the audit entries.
    """
    try:
        decision = decision_service.create_decision(
            db=db,
            application_id=data.application_id,
            decision_status=data.decision_status,
            decision_type="convener_decision",
            condition_text=data.condition_text,
            created_by=current_user.id,
        )
        db.commit()
        return decision
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Decision creation failed")
        raise HTTPException(status_code=500, detail="Decision creation failed. Please try again or contact an administrator.")


# ════════════════════════════════════════════════════════════════════════════
# EXPORT - Export all finalized decisions to ASR format
# ════════════════════════════════════════════════════════════════════════════

@router.post("/export/{program_id}")
def export_decisions(
    program_id: int,
    only_new: bool = Query(False),
    decision: list[str] | None = Query(None),
    academic_plan: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("export_decisions")),
):
    """
    Export all finalized decisions to ASR-compatible format (Excel/CSV).
    
    Requires: Admin role.
    
    Generates a file: Decisions-<program_code>-<date>.xlsx
    
    Format (matches ASR Decisions sheet):
    Campus ID | Academic Plan | Last Name | First Name | Decision
    12345     | SH001CSC05    | Smith     | Alice      | Firm Offer
    12346     | SH001CSC06    | Jones     | Bob        | Deny: Not competitive
    
    Returns:
    {
      "exported_count": 145,
      "file_path": "/exports/Decisions-CSC05-2025-08-20.xlsx",
      "message": "145 decisions exported successfully"
    }
    
    Side effects:
    - All decisions marked with exported_at timestamp
    - Audit log entries created for each decision export
    - File written to disk (path configured in settings)

    ADDED — optional filters, so a list can be exported per stage (the
    Decisions page sends its current filters):
    - only_new=true      only decisions not yet sent and not already in the ASR
    - decision=...       only these Decision values (repeat the parameter)
    - academic_plan=...  only this plan, e.g. SH001CSC05
    """
    try:
        export_result = decision_service.export_to_asr(
            db=db,
            program_id=program_id,
            exported_by=current_user.id,
            only_new=only_new,
            decisions=decision or None,
            academic_plan=academic_plan,
        )
        
        db.commit()
        return export_result
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail="Export failed. Please try again or contact an administrator.")


# ════════════════════════════════════════════════════════════════════════════
# EXPORT - Download the decisions export as an actual .xlsx file
# ════════════════════════════════════════════════════════════════════════════

@router.get("/export/{program_id}/download")
def download_decision_export(
    program_id: int,
    file: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("export_decisions")),
):
    """
    Streams a Decisions .xlsx to the browser as a real download — what the
    Decisions page's "Download" button calls, as distinct from
    POST /export/{program_id} above, which generates the file and marks the
    decisions exported.

    CHANGED: pass ?file=<file_name returned by the export> to download
    exactly that export run's file — the rows that were just marked as sent.
    Without it (or if that file no longer exists) the current full list is
    built fresh, without marking anything exported.

    Requires: Admin (same as the export above).
    """
    try:
        file_path = decision_service.find_export_file(db, program_id, file) if file else None
        if file_path:
            # CHANGED: saved under ASR's own filename ("Decisions -
            # YYYY-MM-DD.xlsx") rather than the on-disk name, which keeps the
            # programme code only so same-day exports don't overwrite each other.
            return FileResponse(
                file_path,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                filename=decision_service.get_export_download_name(),
            )

        buffer, filename = decision_service.build_decision_export_workbook(db, program_id)
    except Exception:
        logger.exception("Download failed")
        raise HTTPException(status_code=500, detail="Download failed. Please try again or contact an administrator.")

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ════════════════════════════════════════════════════════════════════════════
# READ - The rows the export would write, for the Decisions page
# ════════════════════════════════════════════════════════════════════════════

@router.get("/export/{program_id}/preview")
def preview_decision_export(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    ADDED: exactly the rows the Decisions export writes, in ASR's format —
    what the Decisions page table displays.

    The page and the spreadsheet both come from
    application_service.export_decision_list(), so what a convener sees on the
    page is, row for row and word for word, what ASR receives:

    [
      {
        "Campus Id": "NKSMZW005",
        "Academic Plan": "SH001CSC05",
        "Last Name": "Nkosi",
        "First Name": "Mzwandile",
        "Decision": "Conditional Offer"
      },
      ...
    ]

    Decision is AdmissionDecision.decision_status exactly as stored.

    Read-only and side-effect free: nothing is marked exported. Open to every
    role that can see the Decisions page, unlike the export itself.
    """
    from app.services import application_service

    try:
        rows = application_service.export_decision_list(db, program_id)
    except Exception:
        logger.exception("Preview failed")
        raise HTTPException(status_code=500, detail="Preview failed. Please try again or contact an administrator.")

    # decision_id is an internal key used to mark exported decisions — not
    # something the page needs.
    return [{k: v for k, v in row.items() if k != "decision_id"} for row in rows]


# ════════════════════════════════════════════════════════════════════════════
# READ - Where this system and the faculty's records (ASR) disagree
# ════════════════════════════════════════════════════════════════════════════

@router.get("/mismatches/{program_id}")
def get_asr_mismatches(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    ADDED: every application whose decision here disagrees with the faculty's
    own record from the latest ASR import — e.g. an offer made here but the
    ASR shows the applicant withdrew, or a decision sent to the faculty that
    the ASR still shows as unprocessed.

    [
      {
        "Campus Id": "NKSMZW005", "Academic Plan": "SH001CSC05",
        "Last Name": "Nkosi", "First Name": "Mzwandile",
        "Decision": "Firm Offer",
        "ASR Program Action": "WAPP", "ASR Program Status": "CN",
        "Issue": "Withdrawn or cancelled in faculty records"
      }
    ]
    """
    from app.services import application_service

    try:
        return application_service.find_asr_mismatches(db, program_id)
    except Exception:
        logger.exception("Mismatch check failed")
        raise HTTPException(status_code=500, detail="Mismatch check failed. Please try again or contact an administrator.")


# ════════════════════════════════════════════════════════════════════════════
# READ - Get ranking summary for committee review
# ════════════════════════════════════════════════════════════════════════════

@router.get("/program/{program_id}/ranked-applicants")
def get_ranked_applicants_for_decision(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Fetch all applicants for a program, ranked by average mark (highest first).
    Used by committee to review and vote on borderline cases.
    
    Returns:
    [
      {
        "applicant_id": 1,
        "name": "Alice Smith",
        "average": 75.67,
        "rank": 1,
        "status": "accept"
      },
      {
        "applicant_id": 5,
        "name": "Bob Jones",
        "average": 74.50,
        "rank": 2,
        "status": "borderline"
      },
      {
        "applicant_id": 3,
        "name": "Carol Davis",
        "average": 70.33,
        "rank": 3,
        "status": "borderline"  ← committee must vote on this
      },
    ]
    """
    try:
        applicants = decision_service.get_ranked_applicants_for_decision(db, program_id)
        return applicants
    except Exception:
        logger.exception("Ranking fetch failed")
        raise HTTPException(status_code=500, detail="Ranking fetch failed. Please try again or contact an administrator.")

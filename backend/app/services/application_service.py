"""
application_service.py
 
Manages Application (the applicant-to-program link + its lifecycle status),
and assembles the export data the Decisions page needs to generate an
outbound Decisions-<date>.xlsx (see import pipeline notes — that file's
schema is Campus Id, Academic Plan, Last Name, First Name, Decision).
 
Note: import_service has its own _get_or_create_application() helper —
same known overlap flagged in applicant_service/mark_service, not resolved here.
"""
 
from sqlalchemy.orm import joinedload, selectinload

from app.models import Application, Applicant, ApplicationStatus
from app.services import audit_service
 
 
def get_application(db, application_id: int) -> Application | None:
    return db.get(Application, application_id)
 
 
def list_applications(db, program_id: int | None = None, status: ApplicationStatus | None = None) -> list[Application]:
    q = db.query(Application)
    if program_id is not None:
        q = q.filter_by(program_id=program_id)
    if status is not None:
        q = q.filter_by(status=status)
    return q.all()
 
 
def update_status(db, application_id: int, new_status: ApplicationStatus, updated_by: int) -> Application:
    """
    Advances an application's lifecycle status (applied -> reviewed ->
    decision_pending). Kept separate from a general update — same reasoning
    as mark_service.verify_mark() being its own function rather than a field
    in a generic update: a status transition is a deliberate action.
    """
    application = get_application(db, application_id)
    if application is None:
        raise ValueError(f"No application found with id {application_id}")
 
    old_status = application.status
    application.status = new_status
    audit_service.log_change(db, "Application", application.id, "status", old_status, new_status, updated_by)
    return application
 
 
# ════════════════════════════════════════════════════════════════════════════
# ASR Decisions file format
#
# Matched against the real ASR file (Decisions - 2022-11-07.xlsx): one sheet
# named "Decisions" with these five columns in this order. The Decision
# column is AdmissionDecision.decision_status exactly as stored — it already
# holds ASR's own wording, so nothing here translates it.
# ════════════════════════════════════════════════════════════════════════════

ASR_DECISION_COLUMNS = ["Campus Id", "Academic Plan", "Last Name", "First Name", "Decision"]

def export_decision_list(db, program_id: int) -> list[dict]:
    """
    Assembles the data for the outbound Decisions-<date>.xlsx export (see
    import pipeline notes: this schema was confirmed by comparing the real
    standalone Decisions file against the embedded Decisions sheet — Campus Id,
    Academic Plan, Last Name, First Name, Decision).
 
    Returns plain dicts, not an actual .xlsx file — building the spreadsheet
    itself is a router/presentation concern (matching the xlsx skill), not
    this service's job. This function's responsibility ends at "here's the
    correct data, in the right shape."
 
    Leaves out applications with no decision, or whose decision is still
    "Under Review" — those aren't ready for ASR yet.

    Each row carries the five ASR columns plus an internal decision_id. The
    spreadsheet writes only ASR_DECISION_COLUMNS; the Decisions page reads the
    same rows, so the page and the exported file can never disagree.
    """
    applications = (
        db.query(Application)
        # CHANGED (performance only — the exported rows are identical): the
        # join matched rows but did NOT load the related objects, so every
        # `application.applicant` and `application.decisions` access in the
        # loop below fired its own lazy-load query. At ~200ms latency that
        # made "Generate Decision Export" take minutes; these two options
        # fetch both up front so the loop never touches the network.
        .options(
            joinedload(Application.applicant),
            selectinload(Application.decisions),
        )
        .filter_by(program_id=program_id)
        .all()
    )
 
    rows = []
    for application in applications:
        if not application.decisions:
            continue  # no decision recorded yet — not ready for export
        latest_decision = max(
            application.decisions, key=lambda d: (d.decision_date, d.id)
        )

        # CHANGED: the Decision column is decision_status read as-is — it
        # already holds ASR's wording, so there is no mapping.
        decision = (latest_decision.decision_status or "").strip()
        if not decision or decision.lower().startswith("under review"):
            continue

        rows.append({
            "Campus Id": application.applicant.student_number,
            "Academic Plan": f"SH001{application.applicant.source.value.upper()}",  # matches real file format, e.g. "SH001CSC05"
            "Last Name": application.applicant.last_name,
            "First Name": application.applicant.first_name,
            "Decision": decision,
            # Not written to the spreadsheet (see ASR_DECISION_COLUMNS) —
            # lets the export mark exactly the decisions it wrote as exported.
            "decision_id": latest_decision.id,
        })
    return rows
 
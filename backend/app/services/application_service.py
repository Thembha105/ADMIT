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

from app.models import Application, Applicant, ApplicationStatus, DecisionStatus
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
# named "Decisions", these five columns in this order, and a Decision column
# worded in ASR's own vocabulary rather than this system's enum values.
# ════════════════════════════════════════════════════════════════════════════

ASR_DECISION_COLUMNS = ["Campus Id", "Academic Plan", "Last Name", "First Name", "Decision"]

ASR_FIRM_OFFER = "Firm Offer"
ASR_CONDITIONAL_OFFER = "Conditional Offer"
ASR_DENY_NOT_COMPETITIVE = "Deny: Not competitive"
ASR_DENY_REQUIREMENTS_NOT_MET = "Deny: Requirements not met"


def asr_decision_category(decision) -> str | None:
    """
    The base ASR wording for a decision, or None when the decision has no ASR
    equivalent and must not be exported.

    under_review returns None: it means "a person still has to decide", not a
    decision, and the real Decisions file contains no such rows.

    Every rejection currently maps to "Deny: Not competitive". ASR also uses
    "Deny: Requirements not met", but in the real file that is a convener's
    judgement (most were duplicate applications) that nothing in the data
    model records yet — so it cannot be derived here and is not guessed at.
    """
    status = decision.decision_status
    if status == DecisionStatus.ACCEPTED:
        return ASR_FIRM_OFFER
    if status == DecisionStatus.CONDITIONALLY_ACCEPTED:
        return ASR_CONDITIONAL_OFFER
    if status == DecisionStatus.REJECTED:
        return ASR_DENY_NOT_COMPETITIVE
    return None


def format_asr_decision(decision) -> str | None:
    """
    The full Decision cell as ASR writes it: the base wording plus, where the
    decision carries one, its condition text — following the two qualifier
    styles in the real file:

        Conditional Offer: Change application from CSC05 to CSC06
        Deny: requirements not met (duplicate application for CS)

    i.e. a colon for an offer's condition, brackets for a denial's reason.
    A firm offer is unconditional, so it never carries a qualifier.
    """
    category = asr_decision_category(decision)
    if category is None:
        return None

    qualifier = (decision.condition_text or "").strip()
    if not qualifier or category == ASR_FIRM_OFFER:
        return category
    if category == ASR_CONDITIONAL_OFFER:
        return f"{category}: {qualifier}"
    return f"{category} ({qualifier})"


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
 
    Only includes applications with a FINAL decision: no decision at all, or a
    latest decision still under_review, means it isn't ready to export.

    Each row carries the five ASR columns plus two internal keys
    (decision_category, decision_id). The spreadsheet writes only
    ASR_DECISION_COLUMNS; the Decisions page reads the same rows, so the page
    and the exported file can never disagree about what is being exported.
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

        # CHANGED: the Decision column used to be the raw enum value
        # ("accepted", "rejected", "under_review"). ASR expects its own
        # wording — see format_asr_decision. Under-review applications have
        # no ASR wording at all (they aren't decided yet), so they are left
        # out of the export entirely, as they are in the real Decisions file.
        category = asr_decision_category(latest_decision)
        if category is None:
            continue

        rows.append({
            "Campus Id": application.applicant.student_number,
            "Academic Plan": f"SH001{application.applicant.source.value.upper()}",  # matches real file format, e.g. "SH001CSC05"
            "Last Name": application.applicant.last_name,
            "First Name": application.applicant.first_name,
            "Decision": format_asr_decision(latest_decision),
            # Not written to the spreadsheet (see ASR_DECISION_COLUMNS) —
            # carried so the Decisions page can filter by category and so the
            # export can mark exactly the decisions it wrote as exported.
            "decision_category": category,
            "decision_id": latest_decision.id,
        })
    return rows
 
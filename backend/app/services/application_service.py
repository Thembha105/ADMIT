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
    ready_to_register). Kept separate from a general update — same reasoning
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
# Applicant lifecycle: applied -> reviewed -> ready to register
#
# The Status column. Worked out from the application's votes and latest
# decision, stored on Application.status, and every change is audit-logged:
#   - ready_to_register: the convener has given a Firm Offer (the latest
#     decision is "Firm Offer…" recorded as a convener_decision)
#   - reviewed: at least one committee vote, or a decision recorded by the
#     convener / committee (conditional offers and denials stay here — the
#     Decision column says which)
#   - applied: everything else, including decisions made automatically by
#     the criteria thresholds alone
# ════════════════════════════════════════════════════════════════════════════

HUMAN_DECISION_TYPES = ("convener_decision", "committee_vote")


def lifecycle_status(latest_decision, has_votes: bool) -> ApplicationStatus:
    decision_text = ((latest_decision.decision_status if latest_decision else "") or "").strip().lower()
    decision_type = latest_decision.decision_type if latest_decision else None
    # Only the convener's Firm Offer counts — not one from the criteria
    # thresholds or a committee vote outcome.
    if decision_text.startswith("firm offer") and decision_type == "convener_decision":
        return ApplicationStatus.READY_TO_REGISTER
    if has_votes or (latest_decision is not None and latest_decision.decision_type in HUMAN_DECISION_TYPES):
        return ApplicationStatus.REVIEWED
    return ApplicationStatus.APPLIED


def sync_status(db, application_id: int, changed_by: int | None) -> Application | None:
    """
    Recalculates one application's Status and saves it if it changed. Called
    after anything that can move it: a vote cast, a decision recorded.
    """
    from app.models import CommitteeVote
    from app.services import decision_service

    application = get_application(db, application_id)
    if application is None:
        return None

    has_votes = db.query(CommitteeVote.id).filter_by(application_id=application_id).first() is not None
    new_status = lifecycle_status(decision_service.get_latest_decision(db, application_id), has_votes)

    if application.status != new_status:
        audit_service.log_change(
            db, "Application", application.id, "status",
            getattr(application.status, "value", application.status), new_status.value, changed_by,
        )
        application.status = new_status
    return application


# ════════════════════════════════════════════════════════════════════════════
# Faculty records (ASR) vs this system's decisions
#
# The ASR is the faculty's official record. Each import stores its Program
# Action / Program Status / Program Reason on the application; these helpers
# read that as a simple state and compare it with the latest decision here,
# to flag inconsistencies and to tell which decisions the faculty still needs.
#
# Codes as they appear in the real CSC ASR files (October & December 2022):
#   DDEF + Applicant (reason HOD)       deferred to the department — pending
#   COND + Admitted (TERT / CERT)       conditional offer
#   ADMT + Admitted (FIRM)              firm offer
#   DEIN + Prematriculant               offer accepted: reason NDPC = it was
#                                       conditional, NDPF = it was firm
#   DENY + Cancelled (ENRQ / COMP)      denied (requirements / not competitive)
#   WADM, WAPP + Cancelled              withdrawn
#   DATA + Admitted (CONF)              data change — read from the status
# Program Status is written out in words ("Admitted", "Cancelled"...); the
# PeopleSoft short codes are accepted too. To support another code, add it to
# these maps — nothing else needs to change. Unknown codes are never guessed.
# ════════════════════════════════════════════════════════════════════════════

ASR_ACTION_STATES = {
    "DDEF": "pending", "APPL": "pending", "APP": "pending", "RAPP": "pending", "PRGC": "pending",
    "ADMT": "firm",
    "COND": "conditional",
    "DENY": "denied", "ADRV": "denied",
    "WADM": "withdrawn", "WAPP": "withdrawn", "DISC": "withdrawn",
}
# Offer accepted — which kind of offer it was comes from the Program Reason
ASR_ACCEPTED_ACTIONS = {"DEIN", "MATR"}
ASR_ACCEPTED_REASONS = {"NDPC": "conditional", "NDPF": "firm"}

ASR_STATUS_STATES = {
    "APPLICANT": "pending", "AP": "pending", "WT": "pending",
    "ADMITTED": "admitted", "AD": "admitted",
    "PREMATRICULANT": "admitted", "PM": "admitted",
    "ACTIVE": "admitted", "AC": "admitted",
    "CANCELLED": "withdrawn", "CN": "withdrawn",
    "DISCONTINUED": "withdrawn", "DC": "withdrawn",
}

# How far along each faculty state is. A student often has a CSC05 row AND a
# CSC06 row with different outcomes (e.g. accepted on one, denied on the
# other); the most advanced one is their real standing with the faculty.
ASR_STATE_PRIORITY = {
    "firm": 5, "conditional": 5, "admitted": 5,
    "pending": 3, "denied": 2, "withdrawn": 1, None: 0,
}


def _code(value) -> str:
    return str(value or "").strip().upper()


def asr_state(program_action: str | None, program_status: str | None,
              program_reason: str | None = None) -> str | None:
    """
    The faculty's view of an application as one of: pending, firm,
    conditional, admitted (an offer of unknown kind), denied, withdrawn —
    or None when the codes are blank or unknown.
    """
    action = _code(program_action)
    if action in ASR_ACCEPTED_ACTIONS:
        return ASR_ACCEPTED_REASONS.get(_code(program_reason), "admitted")
    if action in ASR_ACTION_STATES:
        return ASR_ACTION_STATES[action]
    return ASR_STATUS_STATES.get(_code(program_status))


def decision_category(decision_status: str | None) -> str | None:
    """firm / conditional / deny / review, from how the ASR wording starts."""
    text = (decision_status or "").strip().lower()
    if text.startswith("firm offer"):
        return "firm"
    if text.startswith("conditional offer"):
        return "conditional"
    if text.startswith("deny"):
        return "deny"
    if text.startswith("under review"):
        return "review"
    return None


# Which faculty states already reflect which decision — nothing to send.
_ALREADY_REFLECTED = {
    "firm": {"firm", "admitted"},
    "conditional": {"conditional", "admitted"},
    "deny": {"denied"},
}
_OFFER_STATES = {"firm", "conditional", "admitted"}


def already_in_asr(decision_status: str | None, state: str | None) -> bool:
    category = decision_category(decision_status)
    return state in _ALREADY_REFLECTED.get(category, set())


def asr_mismatch(decision_status: str | None, exported_at, state: str | None) -> str | None:
    """
    A short description of how this system and the faculty's records
    disagree, or None when they agree (or the faculty state is unknown).
    """
    if state is None:
        return None
    category = decision_category(decision_status)

    if state == "withdrawn":
        return None if category == "deny" else "Withdrawn or cancelled in faculty records"
    if category in (None, "review"):
        if state in _OFFER_STATES:
            return "Faculty records show an offer, but there is no final decision here"
        if state == "denied":
            return "Faculty records show denied, but there is no final decision here"
        return None
    if category == "deny" and state in _OFFER_STATES:
        return "Denied here, but faculty records show an offer"
    if category in ("firm", "conditional") and state == "denied":
        return "Offer made here, but faculty records show denied"
    if category == "firm" and state == "conditional":
        return "Firm offer here, conditional offer in faculty records"
    if category == "conditional" and state == "firm":
        return "Conditional offer here, firm offer in faculty records"
    if state == "pending" and exported_at is not None:
        return "Sent to the faculty, not yet processed in faculty records"
    return None


def find_asr_mismatches(db, program_id: int) -> list[dict]:
    """Every application in the programme whose decision disagrees with the ASR."""
    applications = (
        db.query(Application)
        .options(joinedload(Application.applicant), selectinload(Application.decisions))
        .filter_by(program_id=program_id)
        .all()
    )
    results = []
    for application in applications:
        latest = (
            max(application.decisions, key=lambda d: (d.decision_date, d.id))
            if application.decisions else None
        )
        state = asr_state(application.asr_program_action, application.asr_program_status,
                          application.asr_program_reason)
        issue = asr_mismatch(
            latest.decision_status if latest else None,
            latest.exported_at if latest else None,
            state,
        )
        if issue is None:
            continue
        applicant = application.applicant
        results.append({
            "Campus Id": applicant.student_number,
            "Academic Plan": f"SH001{applicant.source.value.upper()}",
            "Last Name": applicant.last_name,
            "First Name": applicant.first_name,
            "Decision": latest.decision_status if latest else None,
            "ASR Program Action": application.asr_program_action,
            "ASR Program Status": application.asr_program_status,
            "ASR Program Reason": application.asr_program_reason,
            "Issue": issue,
        })
    return results


# ════════════════════════════════════════════════════════════════════════════
# ASR Decisions file format
#
# Matched against the real ASR file (Decisions - 2022-11-07.xlsx): one sheet
# named "Decisions" with these five columns in this order. The Decision
# column is AdmissionDecision.decision_status exactly as stored — it already
# holds ASR's own wording, so nothing here translates it.
# ════════════════════════════════════════════════════════════════════════════

ASR_DECISION_COLUMNS = ["Campus Id", "Academic Plan", "Last Name", "First Name", "Decision"]

def export_decision_list(
    db,
    program_id: int,
    only_new: bool = False,
    decisions: list[str] | None = None,
    academic_plan: str | None = None,
) -> list[dict]:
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

    ADDED — filters, so a list can be exported per stage:
      only_new       only decisions the faculty still needs: never exported,
                     and not already reflected in the latest ASR
      decisions      only these exact Decision values
      academic_plan  only this plan, e.g. "SH001CSC05"
    Every row also carries "New" (would be included by only_new), which the
    Decisions page shows.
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

        plan = f"SH001{application.applicant.source.value.upper()}"  # matches real file format, e.g. "SH001CSC05"
        state = asr_state(application.asr_program_action, application.asr_program_status,
                          application.asr_program_reason)
        is_new = latest_decision.exported_at is None and not already_in_asr(decision, state)

        if only_new and not is_new:
            continue
        if decisions and decision not in decisions:
            continue
        if academic_plan and plan != academic_plan:
            continue

        rows.append({
            "Campus Id": application.applicant.student_number,
            "Academic Plan": plan,
            "Last Name": application.applicant.last_name,
            "First Name": application.applicant.first_name,
            "Decision": decision,
            # Not written to the spreadsheet (see ASR_DECISION_COLUMNS):
            # "New" is shown on the Decisions page, and decision_id lets the
            # export mark exactly the decisions it wrote as exported.
            "New": is_new,
            "decision_id": latest_decision.id,
        })
    return rows
 
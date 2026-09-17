#Themba Shongwe
#SHNTHE021

"""
decision_service.py
 
Records AdmissionDecision entries. An Application can have multiple decisions
over time (see AdmissionDecision's docstring in models.py — decisions get
revisited as new marks arrive or criteria change), so there's deliberately no
"update a decision" function here — recording a decision always means adding
a new one, matching schemas/decision.py's design (no DecisionUpdate schema).
"""
 
from datetime import datetime, timezone
from app.models import AdmissionDecision, DecisionStatus
from app.services import audit_service
 
 
def record_decision(
    db,
    application_id: int,
    decision_status: DecisionStatus,
    decision_type: str | None,
    decision_reason: str | None,
    condition_text: str | None,
    created_by: int,
) -> AdmissionDecision:
    """
    Records a new decision for an application. decision_reason is where a
    committee vote summary lives as free text (e.g. "2-1 majority to accept")
    — per the settled committee-voting scope decision, there's no structured
    per-member vote data, just this field.
    """
    decision = AdmissionDecision(
        application_id=application_id,
        decision_status=decision_status,
        decision_type=decision_type,
        decision_reason=decision_reason,
        condition_text=condition_text,
        decision_date=datetime.now(timezone.utc),
    )
    db.add(decision)
    db.flush()
    audit_service.log_change(db, "AdmissionDecision", decision.id, "create", None, decision_status, created_by)
    return decision
 
 
def get_decisions_for_application(db, application_id: int) -> list[AdmissionDecision]:
    """All decisions for an application, oldest first — shows the full history of re-evaluation."""
    return (
        db.query(AdmissionDecision)
        .filter_by(application_id=application_id)
        .order_by(AdmissionDecision.decision_date.asc())
        .all()
    )
 
 
def get_latest_decision(db, application_id: int) -> AdmissionDecision | None:
    """The most recent decision — what application_service.export_decision_list() uses."""
    decisions = get_decisions_for_application(db, application_id)
    return decisions[-1] if decisions else None
 
 
def mark_exported(db, decision_id: int, exported_by: int) -> AdmissionDecision:
    """
    Sets exported_at when a decision is actually included in a Decisions
    export run. Kept separate from record_decision — exporting happens later,
    as its own deliberate action, not at the moment a decision is first made.
    """
    decision = db.query(AdmissionDecision).get(decision_id)
    if decision is None:
        raise ValueError(f"No decision found with id {decision_id}")
 
    old_exported_at = decision.exported_at
    decision.exported_at = datetime.now(timezone.utc)
    audit_service.log_change(
        db, "AdmissionDecision", decision.id, "exported_at", old_exported_at, decision.exported_at, exported_by,
    )
    return decision


# Alias — the decisions router calls this "create_decision" (matching the
# CREATE-a-resource naming every other router uses: create_applicant,
# create_criteria, create_mark). record_decision is the more precise name
# internally (see module docstring: it's always an addition, never an edit),
# so both names point at the same function rather than picking one and
# breaking the other caller.
create_decision = record_decision


def get_decision_history(db, application_id: int) -> list[AdmissionDecision]:
    """Alias for get_decisions_for_application — the router's name for the same read."""
    return get_decisions_for_application(db, application_id)


def get_program_decisions(db, program_id: int, status_filter: DecisionStatus | None = None) -> list[AdmissionDecision]:
    """
    Latest decision per application in a program, optionally filtered by
    status. Used by the export flow to review what's about to go out, and by
    the program-wide decisions list. Returns latest-only, not full history —
    a reviewer preparing an export wants "what IS the decision right now,"
    not every revision that led there (get_decision_history covers that case).
    """
    from app.models import Application

    applications = db.query(Application).filter_by(program_id=program_id).all()
    results = []
    for application in applications:
        latest = get_latest_decision(db, application.id)
        if latest is None:
            continue
        if status_filter is not None and latest.decision_status != status_filter:
            continue
        results.append(latest)
    return results


def build_decision_export_workbook(db, program_id: int):
    """
    Builds the outbound Decisions-<program_code>-<date>.xlsx workbook for a
    program, in memory, with no side effects (no disk write, no marking
    decisions as exported) — the shared building block behind both
    export_to_asr() below (which additionally writes the file to disk and
    marks decisions exported) and the /export/{program_id}/download endpoint
    (which just needs the bytes to stream to the browser).

    Reuses application_service.export_decision_list() for the row data
    (already the confirmed ASR-matching shape: Campus Id, Academic Plan,
    Last Name, First Name, Decision) rather than re-deriving it — that
    function's whole job is producing exactly this data.

    Returns (buffer, filename) — buffer is a BytesIO positioned at the start,
    ready to read or stream.
    """
    from io import BytesIO
    from datetime import datetime, timezone
    from openpyxl import Workbook
    from app.services import application_service
    from app.models import Program

    rows = application_service.export_decision_list(db, program_id)

    wb = Workbook()
    ws = wb.active
    ws.title = "Decisions"
    if rows:
        headers = list(rows[0].keys())
        ws.append(headers)
        for row in rows:
            ws.append([row[h] for h in headers])

    program = db.query(Program).get(program_id)
    program_code = program.code if program else str(program_id)
    date_str = datetime.now(timezone.utc).date().isoformat()
    filename = f"Decisions-{program_code}-{date_str}.xlsx"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer, filename


def export_to_asr(db, program_id: int, exported_by: int) -> dict:
    """
    Builds the outbound Decisions-<program_code>-<date>.xlsx and marks every
    included decision as exported. Delegates the actual workbook-building to
    build_decision_export_workbook() so the on-disk export here and the
    browser download endpoint always produce the same file for the same data.
    """
    import os

    buffer, filename = build_decision_export_workbook(db, program_id)

    export_dir = os.getenv("EXPORT_DIR", "/tmp/admit_exports")
    os.makedirs(export_dir, exist_ok=True)
    file_path = os.path.join(export_dir, filename)
    with open(file_path, "wb") as f:
        f.write(buffer.getvalue())

    # Mark every exported decision — mirrors mark_exported()'s single-decision
    # logic, applied across the batch that just got written to the file.
    decisions = get_program_decisions(db, program_id)
    for decision in decisions:
        mark_exported(db, decision.id, exported_by)

    return {
        "exported_count": len(decisions),
        "file_path": file_path,
        "message": f"{len(decisions)} decisions exported successfully",
    }


def get_ranked_applicants_for_decision(db, program_id: int) -> list[dict]:
    """
    Ranked applicant list for the committee-review screen: name, average,
    rank, current classification, and latest decision_reason if one exists.
    Combines ranking_service's classification with the human-readable fields
    (name) and existing decision context the committee needs to actually
    review a case, not just see a number.
    """
    from app.models import Application, Applicant
    from app.services import ranking_service

    applications = db.query(Application).filter_by(program_id=program_id).all()
    applicant_ids = [a.applicant_id for a in applications]
    ranked = ranking_service.rank_applicants(db, program_id, applicant_ids)

    application_by_applicant = {a.applicant_id: a for a in applications}
    results = []
    for rank, entry in enumerate(ranked, start=1):
        applicant = db.query(Applicant).get(entry["applicant_id"])
        application = application_by_applicant.get(entry["applicant_id"])
        latest = get_latest_decision(db, application.id) if application else None
        results.append({
            "applicant_id": entry["applicant_id"],
            "name": f"{applicant.first_name} {applicant.last_name}" if applicant else None,
            "average": entry["average"],
            "rank": rank,
            "status": entry["classification"],
            "decision_reason": latest.decision_reason if latest else None,
        })
    return results
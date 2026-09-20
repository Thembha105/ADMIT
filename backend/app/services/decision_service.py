#Themba Shongwe
#SHNTHE021

"""
decision_service.py
 
Records admission decisions and produces the Decisions export for the
faculty.

Each application has ONE AdmissionDecision row. record_decision() creates it
or updates it in place, and every change is written to the audit log, so the
history of a decision lives in AuditLog. decision_status holds the decision
in ASR's own words (e.g. "Firm Offer").
"""
 
from datetime import datetime, timezone
from app.models import AdmissionDecision
from app.services import audit_service
 
 
def record_decision(
    db,
    application_id: int,
    decision_status: str,
    decision_type: str | None,
    condition_text: str | None,
    created_by: int,
) -> AdmissionDecision:
    """
    Records the decision for an application.

    CHANGED: decision_status is the decision in ASR's own words (e.g.
    "Conditional Offer: Change application from CSC05 to CSC06"), stored as
    given and exported unchanged.

    An application keeps exactly ONE decision row, updated in place, instead
    of accumulating a row per re-evaluation; the unique constraint on
    application_id enforces this at the database level.

    The transition is not lost: every changed field is written to the audit
    log with its old and new value.

    exported_at is cleared whenever the status changes — the decision that was
    exported to ASR is no longer the decision this row holds, so keeping the
    old timestamp would claim the new status had already been sent.
    """
    decision_status = (decision_status or "").strip()
    if not decision_status:
        raise ValueError("decision_status is required")

    # ADDED: a clear 400 instead of a database foreign-key error (a 500 on
    # Postgres) when the application doesn't exist.
    from app.models import Application
    if db.get(Application, application_id) is None:
        raise ValueError(f"No application found with id {application_id}")

    decision = get_latest_decision(db, application_id)

    if decision is None:
        decision = AdmissionDecision(
            application_id=application_id,
            decision_status=decision_status,
            decision_type=decision_type,
            condition_text=condition_text,
            decision_date=datetime.now(timezone.utc),
        )
        db.add(decision)
        db.flush()
        audit_service.log_change(
            db, "AdmissionDecision", decision.id, "create", None, decision_status, created_by,
        )
        _sync_application_status(db, application_id, created_by)
        return decision

    status_changed = decision.decision_status != decision_status
    for field_name, new_value in {
        "decision_status": decision_status,
        "decision_type": decision_type,
        "condition_text": condition_text,
    }.items():
        old_value = getattr(decision, field_name)
        if old_value != new_value:
            audit_service.log_change(
                db, "AdmissionDecision", decision.id, field_name, old_value, new_value, created_by,
            )
            setattr(decision, field_name, new_value)

    decision.decision_date = datetime.now(timezone.utc)
    if status_changed:
        decision.exported_at = None

    _sync_application_status(db, application_id, created_by)
    return decision


def _sync_application_status(db, application_id: int, changed_by: int | None) -> None:
    """ADDED: a new or changed decision can move the Status column."""
    from app.services import application_service
    db.flush()
    application_service.sync_status(db, application_id, changed_by)


def get_latest_decisions_bulk(db, application_ids: list[int]) -> dict[int, AdmissionDecision]:
    """
    ADDED: the same answer as calling get_latest_decision() once per
    application, but in ONE query for the whole set.

    Same round-trip reasoning as the bulk helpers in mark_service: "latest
    decision for each of 300 applications" done one at a time is 300
    sequential network waits on an operation triggered by editing one
    threshold.

    Applications with no decision are absent from the returned dict, so
    callers can use .get() and treat a miss exactly like get_latest_decision()
    returning None.
    """
    if not application_ids:
        return {}

    unique_ids = list(set(application_ids))
    latest_by_application: dict[int, AdmissionDecision] = {}

    CHUNK_SIZE = 500
    for start in range(0, len(unique_ids), CHUNK_SIZE):
        chunk = unique_ids[start:start + CHUNK_SIZE]
        decisions = (
            db.query(AdmissionDecision)
            .filter(AdmissionDecision.application_id.in_(chunk))
            .order_by(AdmissionDecision.decision_date.asc(), AdmissionDecision.id.asc())
            .all()
        )
        # Ascending order means the last seen per application is the latest —
        # the same rule as get_latest_decision()'s decisions[-1]. id breaks
        # ties, since rows written in one batch can share a timestamp.
        for decision in decisions:
            latest_by_application[decision.application_id] = decision

    return latest_by_application
 
 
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
    decision = db.get(AdmissionDecision, decision_id)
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


def get_program_decisions(db, program_id: int, status_filter: str | None = None) -> list[AdmissionDecision]:
    """
    Latest decision per application in a program, optionally filtered by
    status. Used by the export flow to review what's about to go out, and by
    the program-wide decisions list. Returns latest-only, not full history —
    a reviewer preparing an export wants "what IS the decision right now,"
    not every revision that led there (get_decision_history covers that case).
    """
    from app.models import Application

    applications = db.query(Application).filter_by(program_id=program_id).all()

    # CHANGED: was get_latest_decision() inside the loop — one query per
    # application. Same results, 1 query instead of N.
    latest_by_application = get_latest_decisions_bulk(db, [a.id for a in applications])

    results = []
    for application in applications:
        latest = latest_by_application.get(application.id)
        if latest is None:
            continue
        if status_filter is not None and latest.decision_status != status_filter:
            continue
        results.append(latest)
    return results


def get_export_dir() -> str:
    """Where export files are kept: EXPORT_DIR, or the system temp folder."""
    import os
    import tempfile

    export_dir = os.getenv("EXPORT_DIR") or os.path.join(tempfile.gettempdir(), "admit_exports")
    os.makedirs(export_dir, exist_ok=True)
    return export_dir


def _export_file_prefix(db, program_id: int) -> str:
    from app.models import Program

    program = db.get(Program, program_id)
    return f"Decisions-{program.code if program else program_id}-"


def get_export_file_path(db, program_id: int) -> str:
    """
    Where a new Decisions export is written.

    CHANGED: every export run gets its own file (date AND time in the name).
    It used to be one file per programme per day, so a second export the
    same day overwrote the first, and a later Download served whatever the
    last export happened to contain (e.g. only one filtered plan).
    """
    import os
    from datetime import datetime, timezone

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S-%f")
    return os.path.join(get_export_dir(), f"{_export_file_prefix(db, program_id)}{stamp}.xlsx")


def find_export_file(db, program_id: int, file_name: str) -> str | None:
    """
    ADDED: the path of an earlier export run of this programme, by the file
    name export_to_asr() returned — or None. Only a bare file name with this
    programme's prefix is accepted, so a request can't reach other files.
    """
    import os

    if not file_name or os.path.basename(file_name) != file_name:
        return None
    if not file_name.startswith(_export_file_prefix(db, program_id)) or not file_name.endswith(".xlsx"):
        return None
    path = os.path.join(get_export_dir(), file_name)
    return path if os.path.isfile(path) else None


def get_export_download_name() -> str:
    """
    ADDED: the filename the browser saves the export as — ASR's own naming,
    "Decisions - YYYY-MM-DD.xlsx", taken from the real Decisions file.

    Deliberately separate from get_export_file_path(): the copy kept on disk
    still carries the programme code so two programmes exported on the same
    day don't overwrite each other, while the person downloading it gets the
    name ASR expects.
    """
    from datetime import datetime, timezone

    return f"Decisions - {datetime.now(timezone.utc).date().isoformat()}.xlsx"


def _write_decision_workbook(rows: list[dict]):
    """
    Writes export rows to an in-memory workbook in ASR's exact layout: one
    sheet named "Decisions", the five ASR_DECISION_COLUMNS in order, and
    nothing else — the rows' internal key (decision_id)
    are not written.

    CHANGED: the header row is now always written, even with no rows. It used
    to be skipped when empty, producing a headerless file ASR couldn't map.
    """
    from io import BytesIO
    from openpyxl import Workbook
    from app.services.application_service import ASR_DECISION_COLUMNS

    wb = Workbook()
    ws = wb.active
    ws.title = "Decisions"
    ws.append(ASR_DECISION_COLUMNS)
    for row in rows:
        ws.append([row[column] for column in ASR_DECISION_COLUMNS])

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def build_decision_export_workbook(db, program_id: int, **filters) -> tuple:
    """
    ADDED: builds the outbound Decisions workbook in memory with no side
    effects — no disk write, no marking decisions exported. Used by the
    download endpoint when no already-built file is on disk to serve.

    Reuses application_service.export_decision_list() for the row data
    rather than re-deriving it.

    Returns (buffer, filename); buffer is a BytesIO positioned at the start.
    """
    from app.services import application_service

    rows = application_service.export_decision_list(db, program_id, **filters)
    return _write_decision_workbook(rows), get_export_download_name()


def export_to_asr(db, program_id: int, exported_by: int, **filters) -> dict:
    """
    Builds the outbound Decisions-<program_code>-<date>.xlsx, writes it to
    disk, and marks every included decision as exported.

    CHANGED: the file is deliberately left on disk so the download endpoint
    can stream it straight back rather than rebuilding the same workbook from
    the same data — that duplicated rebuild is why downloading used to take as
    long as generating.
    """
    from app.services import application_service

    # ADDED: filters (only_new / decisions / academic_plan) pass straight
    # through, so each stage can be exported as its own list.
    rows = application_service.export_decision_list(db, program_id, **filters)
    buffer = _write_decision_workbook(rows)

    file_path = get_export_file_path(db, program_id)
    with open(file_path, "wb") as f:
        f.write(buffer.getvalue())

    # Mark the exported decisions — mirrors mark_exported()'s single-decision
    # logic, applied across the batch that just got written to the file.
    #
    # CHANGED: marks exactly the decisions that were WRITTEN, taken from the
    # rows themselves. It used to mark every decision in the programme via
    # get_program_decisions(), which also stamped under-review decisions as
    # "exported" even though they never appear in the file — and reported
    # them in exported_count, so the number shown didn't match the file.
    written_ids = {row["decision_id"] for row in rows}
    decisions = [d for d in get_program_decisions(db, program_id) if d.id in written_ids]
    exported_at = datetime.now(timezone.utc)
    audit_entries = []
    for decision in decisions:
        audit_entries.append({
            "table_name": "AdmissionDecision",
            "record_id": decision.id,
            "field_changed": "exported_at",
            "old_value": decision.exported_at,
            "new_value": exported_at,
            "changed_by": exported_by,
        })
        decision.exported_at = exported_at

    audit_service.log_changes_bulk(db, audit_entries)

    import os

    return {
        "exported_count": len(decisions),
        "file_path": file_path,
        # ADDED: the Decisions page downloads exactly this run's file by name
        "file_name": os.path.basename(file_path),
        "download_name": get_export_download_name(),
        "message": f"{len(decisions)} decisions exported successfully",
    }


def get_ranked_applicants_for_decision(db, program_id: int) -> list[dict]:
    """
    Ranked applicant list for the committee-review screen: name, average,
    rank and current classification.
    Combines ranking_service's classification with the human-readable fields
    (name) the committee needs to actually review a case, not just see a number.
    """
    from app.models import Application, Applicant
    from app.services import ranking_service

    applications = db.query(Application).filter_by(program_id=program_id).all()
    applicant_ids = [a.applicant_id for a in applications]
    ranked = ranking_service.rank_applicants(db, program_id, applicant_ids)

    # CHANGED: names in one query instead of one db.get() per applicant
    applicants_by_id = {
        a.id: a for a in db.query(Applicant).filter(Applicant.id.in_(applicant_ids))
    } if applicant_ids else {}

    results = []
    for rank, entry in enumerate(ranked, start=1):
        applicant = applicants_by_id.get(entry["applicant_id"])
        results.append({
            "applicant_id": entry["applicant_id"],
            "name": f"{applicant.first_name} {applicant.last_name}" if applicant else None,
            "average": entry["average"],
            "rank": rank,
            "status": entry["classification"],
        })
    return results
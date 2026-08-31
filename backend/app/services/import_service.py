#Themba Shongwe
#SHNTHE021

"""
import_service.py
 
Handles ingestion of admissions data from Excel files (ASR exports, UCT marks,
and external/IT applicant processing sheets).
 
Design notes
------------
Source files can arrive in two shapes:
  1. A standalone .xlsx with one relevant sheet (e.g. the December marks update)
  2. A single workbook bundling several sheets at once (e.g. the October
     "HonoursApplicationProcessing" file, which contains ASR-shaped data,
     UCTMarks-shaped data, and ITApplicationProcessing data together)
 
So import_snapshot() does NOT assume "one file = one data type." It scans every
uploaded file, and every sheet within it, and dispatches each one to the right
parser based on its header row. This means the Import page can accept any mix
of files in one go and doesn't need to know in advance what it's receiving.
 
Four source types are recognized: ASR, UCTMarks, ITApplicationProcessing, and
Motivations (Microsoft Forms export — matched to Applicant.student_number,
populates motivation_text/motivation_submitted_at). Transcripts are explicitly
OUT of scope here: they're per-applicant PDF uploads, not bulk spreadsheet rows,
and belong in document_service against ApplicantDocument instead.
 
The following sheets are intentionally NOT parsed, because they are computed
outputs rather than source data (confirmed by inspecting the real files —
e.g. CSApplicationProcessing's mark columns are identical to UCTMarks, just
joined and averaged):
  - "Extracted"                (derived dedup/status lookup)
  - "CSApplicationProcessing"  (derived from UCTMarks + ASR)
  - "Decisions*"                (export output, not import input)
 
Any OTHER sheet whose headers don't match a known fingerprint is reported in
ImportResult.unrecognized_sheets rather than silently dropped, so an admin
notices if something they expected to import didn't get picked up.
 
All writes for a single import happen through one db session, on one router-owned
transaction: a corrupt/unreadable file rolls back the whole batch (router's except
block), but an individual bad row within an otherwise valid file is skipped and
reported rather than failing the batch (backlog item 4). import_snapshot() itself
never calls db.commit()/db.rollback() — matching this codebase's convention that
routers own the transaction, not services.
"""
 
from dataclasses import dataclass, field
from datetime import datetime, timezone
 
from app.models import (
    Applicant,
    ApplicantPathway,
    Application,
    ApplicationStatus,
    ImportBatch,
    Mark,
    MarkSource,
    MarkStatus,
)
from app.services import audit_service
 
 
# RESULT TYPES:

@dataclass
class FlaggedRow:
    """A row that imported but needs human attention (not a hard failure)."""
    student_number: str
    reason: str  # e.g. "Applied to both CSC05 and CSC06", "Missing required field: Email Address"
    sheet: str
 
 
@dataclass
class ImportResult:
    """Summary returned to the Import page after a snapshot import completes."""
    applicants_created: int = 0
    applicants_updated: int = 0
    applications_created: int = 0
    marks_created: int = 0
    marks_updated: int = 0
    rows_skipped: int = 0
    flagged: list[FlaggedRow] = field(default_factory=list)
    sheets_detected: list[str] = field(default_factory=list)  # for the preview screen
    unrecognized_sheets: list[str] = field(default_factory=list)  # sheets we couldn't identify — surfaced, not silently dropped
 
 
# SHEET DETECTION:


"""
Header fingerprints used to identify a sheet's data type regardless of
which file it arrived in. Only the first few required columns are checked,
since column order/count can vary slightly between snapshots.
"""

_ASR_REQUIRED_HEADERS = {"Application Number", "Campus Id", "Academic Program Code", "Program Action"}
_UCT_MARKS_REQUIRED_HEADERS = {"Student ID", "CSC2001F", "CSC2002S"}
_IT_PROCESSING_REQUIRED_HEADERS = {"Student ID", "CorrectPrevDegree", "DegreeCompleted", "HasMinViableMarks"}

_MOTIVATIONS_ID_HEADERS = {"UCT studentID"}
 
# Sheets we deliberately never import, even if present in an uploaded workbook.
_IGNORED_SHEET_NAMES = {"Extracted", "CSApplicationProcessing"}
_IGNORED_SHEET_PREFIXES = ("Decisions",)
 
 
def _detect_sheet_type(headers: set[str], sheet_name: str) -> str | None:
    """
    Given a sheet's header row, return one of "asr", "uct_marks", "it_processing",
    "motivations", or None if the sheet should be skipped (unrecognized, or a known
    derived/output sheet).
    """
    if sheet_name in _IGNORED_SHEET_NAMES or sheet_name.startswith(_IGNORED_SHEET_PREFIXES):
        return None
    if _ASR_REQUIRED_HEADERS.issubset(headers):
        return "asr"
    if _IT_PROCESSING_REQUIRED_HEADERS.issubset(headers):
        return "it_processing"  # check before uct_marks: IT sheet also has course columns
    if _UCT_MARKS_REQUIRED_HEADERS.issubset(headers):
        return "uct_marks"
    if _MOTIVATIONS_ID_HEADERS.issubset(headers) and any("Motivation" in str(h) for h in headers if h):
        return "motivations"
    return None
 
 
## PARSERS — each returns a list of clean row dicts, one per sheet row.
# Malformed individual rows are dropped here and reported, not raised.

def _parse_asr_sheet(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """
    Parse ASR-shaped rows into applicant + application fields.
 
    One row per (applicant, programme choice) — an applicant who applied to
    both CSC05 and CSC06 will have two rows here with the same Campus Id.
    """
    parsed, invalid = [], []
    for row in rows:
        student_number = row.get("Campus Id")
        if not student_number or not row.get("Last Name") or not row.get("First Name"):
            invalid.append(f"Missing required field for row: {row}")
            continue
        plan = (row.get("Academic Plan 1") or "")
        source = ApplicantPathway.CSC06 if "CSC06" in plan else ApplicantPathway.CSC05
        parsed.append({
            "student_number": student_number,
            "first_name": row["First Name"],
            "last_name": row["Last Name"],
            "email": row.get("Email Address"),
            "source": source,
            "program_action": row.get("Program Action"),
        })
    return parsed, invalid
 
 
def _parse_uct_marks_sheet(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Parse UCTMarks-shaped rows (CSC05 pathway) into individual Mark records."""
    course_columns = ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"]
    parsed, invalid = [], []
    for row in rows:
        student_number = row.get("Student ID")
        if not student_number:
            invalid.append(f"Missing Student ID for row: {row}")
            continue
        for course_id in course_columns:
            raw_mark = row.get(course_id)
            if raw_mark in (None, "", " "):
                continue
            if isinstance(raw_mark, str) and not raw_mark.replace(".", "", 1).isdigit():
                # e.g. "PA" (pass/ungraded) — not a numeric mark, skip and flag rather than crash
                invalid.append(f"Non-numeric mark '{raw_mark}' for {student_number}/{course_id}")
                continue
            parsed.append({
                "student_number": student_number,
                "course_id": course_id,
                "mark": float(raw_mark),
                "source": MarkSource.UCT,
            })
    return parsed, invalid
 
 
def _parse_it_processing_sheet(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Parse ITApplicationProcessing rows (CSC06 pathway) into applicant screening + Mark records."""
    course_columns = ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"]
    parsed, invalid = [], []
    for row in rows:
        student_number = row.get("Student ID")
        if not student_number:
            invalid.append(f"Missing Student ID for row: {row}")
            continue
        marks = []
        for course_id in course_columns:
            raw_mark = row.get(course_id)
            if raw_mark in (None, "", " "):
                continue
            if isinstance(raw_mark, str) and not raw_mark.replace(".", "", 1).isdigit():
                invalid.append(f"Non-numeric mark '{raw_mark}' for {student_number}/{course_id}")
                continue
            marks.append({"course_name": course_id, "mark": float(raw_mark), "source": MarkSource.EXTERNAL})
        parsed.append({
            "student_number": student_number,
            "screening": {
                "has_min_viable_marks": _to_bool(row.get("HasMinViableMarks")),
                "correct_prev_degree": _to_bool(row.get("CorrectPrevDegree")),
                "degree_completed": _to_bool(row.get("DegreeCompleted")),
            },
            "marks": marks,
        })
    return parsed, invalid
 
 
def _to_bool(value) -> bool | None:
    """Excel screening columns are typically Y/N/blank rather than real booleans."""
    if value is None or value == "" or value == " ":
        return None
    return str(value).strip().upper() in ("Y", "YES", "TRUE", "1")
 
 
def _parse_motivations_sheet(rows: list[dict], headers: list) -> tuple[list[dict], list[str]]:
    """
    Parse a Microsoft-Forms-style motivations export into (student_number, motivation_text) pairs.
 
    The motivation question column's exact wording changes by year/program (e.g. "...into
    Computer Science Honours"), so the column is located dynamically rather than by fixed name.
    Blank/whitespace-only entries mean "not yet submitted" — these are skipped, not written as
    an empty motivation (so we never overwrite a real motivation with blank on a re-import).
    """
    motivation_column = next((h for h in headers if h and "Motivation" in str(h)), None)
    parsed, invalid = [], []
    for row in rows:
        student_number = row.get("UCT studentID")
        if not student_number:
            invalid.append(f"Missing UCT studentID for row: {row}")
            continue
        motivation_text = row.get(motivation_column)
        if not motivation_text or not str(motivation_text).strip():
            continue  # not yet submitted — nothing to import for this row
        parsed.append({"student_number": student_number, "motivation_text": str(motivation_text).strip()})
    return parsed, invalid
 
 
#DB HELPERS — to prevent blindly inserting :
#N.B Upsert - updates a record if it exists or inserts a new record if it does not.

 
def _get_or_create_applicant(db, row: dict, imported_by: int) -> tuple[Applicant, str]:
    """
    Returns (applicant, "created" | "updated" | "unchanged").

    Three-state for the same reason as _upsert_mark: with a bare bool, an applicant
    who already existed and had nothing change still got counted as "updated",
    inflating the import summary shown to the admin.
    """
    applicant = db.query(Applicant).filter_by(student_number=row["student_number"]).first()
    if applicant is None:
        applicant = Applicant(
            student_number=row["student_number"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            email=row.get("email"),
            source=row["source"],
        )
        db.add(applicant)
        db.flush()  # assign applicant.id without committing yet
        audit_service.log_change(db, "Applicant", applicant.id, "create", None, row["student_number"], imported_by)
        return applicant, "created"

    changed = False
    for field_name in ("first_name", "last_name", "email"):
        new_value = row.get(field_name)
        if new_value and getattr(applicant, field_name) != new_value:
            audit_service.log_change(
                db, "Applicant", applicant.id, field_name,
                getattr(applicant, field_name), new_value, imported_by,
            )
            setattr(applicant, field_name, new_value)
            changed = True
    return applicant, ("updated" if changed else "unchanged")


def _get_or_create_application(db, applicant: Applicant, program_id: int, imported_by: int) -> tuple[Application, str]:
    application = db.query(Application).filter_by(applicant_id=applicant.id, program_id=program_id).first()
    if application is None:
        application = Application(applicant_id=applicant.id, program_id=program_id, status=ApplicationStatus.APPLIED)
        db.add(application)
        db.flush()
        audit_service.log_change(db, "Application", application.id, "create", None, "applied", imported_by)
        return application, "created"
    return application, "unchanged"
 
 
def _upsert_mark(db, applicant: Applicant, mark_row: dict, imported_by: int) -> tuple[Mark, str]:
    """
    Upsert a single mark. Returns (mark, "created" | "updated" | "unchanged").

    Keying: UCT marks are identified by course_id, external marks by course_name.
    This matters — external marks never populate course_id, so keying every source
    on course_id alone made all of an external applicant's marks collapse into one
    row (each new mark overwriting the last). Keying on the field that is actually
    populated for that source is what keeps them distinct.

    The three-state return (rather than a bare bool) is what lets the caller tell
    marks_created apart from marks_updated — a plain "did anything change" boolean
    conflates the two and leaves marks_updated permanently at zero.
    """
    source = mark_row["source"]
    course_id = mark_row.get("course_id")
    course_name = mark_row.get("course_name")

    # Match on whichever identifier this source actually populates.
    lookup = {"applicant_id": applicant.id, "source": source}
    if source == MarkSource.EXTERNAL:
        lookup["course_name"] = course_name
    else:
        lookup["course_id"] = course_id
    existing = db.query(Mark).filter_by(**lookup).first()

    if existing is None:
        mark = Mark(
            applicant_id=applicant.id,
            source=source,
            mark=mark_row["mark"],
            course_id=course_id,
            course_name=course_name,
            verified=False,
            status=MarkStatus.PENDING_VERIFICATION,
        )
        db.add(mark)
        db.flush()
        audit_service.log_change(db, "Mark", mark.id, "create", None, mark_row["mark"], imported_by)
        return mark, "created"

    if existing.mark != mark_row["mark"]:
        audit_service.log_change(db, "Mark", existing.id, "mark", existing.mark, mark_row["mark"], imported_by)
        existing.mark = mark_row["mark"]
        existing.status = MarkStatus.PENDING_VERIFICATION  # changed mark needs re-verification
        existing.verified = False
        return existing, "updated"

    return existing, "unchanged"


# DEDUPLICATION : re-derives what the "Extracted" sheet currently computes by hand

def deduplicate(db, applicant_ids: list[int]) -> list[FlaggedRow]:
    """
    Flags applicants who need manual admin attention:
      - Applied to both CSC05 and CSC06 (two Application rows, same applicant)
      - Applied to the wrong stream given their marks (e.g. CSC05 with no UCT marks on file)
 
    Does not resolve these automatically — mirrors the current manual process
    of correcting the plan code by hand after review.
    """
    flagged = []
    for applicant_id in applicant_ids:
        applicant = db.query(Applicant).get(applicant_id)
        applications = db.query(Application).filter_by(applicant_id=applicant_id).all()
        if len(applications) > 1:
            flagged.append(FlaggedRow(
                student_number=applicant.student_number,
                reason="Applied to more than one programme (CSC05 + CSC06)",
                sheet="asr",
            ))
        if applicant.source == ApplicantPathway.CSC05:
            has_uct_marks = db.query(Mark).filter_by(applicant_id=applicant_id, source=MarkSource.UCT).count() > 0
            if not has_uct_marks:
                flagged.append(FlaggedRow(
                    student_number=applicant.student_number,
                    reason="Marked CSC05 (internal) but has no UCT marks on file",
                    sheet="uct_marks",
                ))
    return flagged
 
 
# PER-SHEET IMPORTERS
#
# One function per recognized sheet type. Previously these were four inline
# elif-blocks inside import_snapshot(), which made that function ~94 lines and
# four levels deep. Splitting them out means each can be read — and tested —
# on its own, and import_snapshot() becomes a thin dispatcher.
#
# Each takes the already-parsed rows and mutates `result` / `touched_applicant_ids`
# in place, so the counters stay in one object rather than being threaded back
# through four different return values.


def _resolve_applicant(db, student_number: str, result: ImportResult) -> Applicant | None:
    """
    Look up an existing applicant by student number, counting a miss as a skipped row.

    Shared by the marks/screening/motivations importers: all three attach data to
    applicants that ASR should have created already. A miss means the ASR sheet was
    missing or hadn't been imported yet — that's a row we skip and report, not an
    applicant we invent from a marks row (which would create a half-populated
    record with no name or pathway).
    """
    applicant = db.query(Applicant).filter_by(student_number=student_number).first()
    if applicant is None:
        result.rows_skipped += 1
        return None
    return applicant


def _import_asr_rows(db, rows: list[dict], program_id: int, imported_by: int,
                     result: ImportResult, touched: set) -> None:
    """ASR is the only sheet that creates applicants and applications."""
    parsed, invalid = _parse_asr_sheet(rows)
    result.rows_skipped += len(invalid)

    for row in parsed:
        applicant, applicant_outcome = _get_or_create_applicant(db, row, imported_by)
        touched.add(applicant.id)
        if applicant_outcome == "created":
            result.applicants_created += 1
        elif applicant_outcome == "updated":
            result.applicants_updated += 1

        _, application_outcome = _get_or_create_application(db, applicant, program_id, imported_by)
        if application_outcome == "created":
            result.applications_created += 1


def _import_uct_marks_rows(db, rows: list[dict], imported_by: int,
                           result: ImportResult, touched: set) -> None:
    """UCTMarks (CSC05 pathway) — attaches marks to applicants ASR already created."""
    parsed, invalid = _parse_uct_marks_sheet(rows)
    result.rows_skipped += len(invalid)

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result)
        if applicant is None:
            continue
        touched.add(applicant.id)
        _, outcome = _upsert_mark(db, applicant, row, imported_by)
        _count_mark_outcome(result, outcome)


def _import_it_processing_rows(db, rows: list[dict], imported_by: int,
                               result: ImportResult, touched: set) -> None:
    """
    ITApplicationProcessing (CSC06 pathway) — carries BOTH the manual screening
    flags and the applicant's external transcript marks, which is why it does two
    things where the other importers do one.
    """
    parsed, invalid = _parse_it_processing_sheet(rows)
    result.rows_skipped += len(invalid)

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result)
        if applicant is None:
            continue
        touched.add(applicant.id)

        for field_name, value in row["screening"].items():
            if value is not None and getattr(applicant, field_name) != value:
                audit_service.log_change(
                    db, "Applicant", applicant.id, field_name,
                    getattr(applicant, field_name), value, imported_by,
                )
                setattr(applicant, field_name, value)

        for mark_row in row["marks"]:
            _, outcome = _upsert_mark(db, applicant, mark_row, imported_by)
            _count_mark_outcome(result, outcome)


def _import_motivations_rows(db, rows: list[dict], headers: list, imported_by: int,
                             result: ImportResult, touched: set) -> None:
    """Microsoft Forms motivations export — matched to applicants by student number."""
    parsed, invalid = _parse_motivations_sheet(rows, headers)
    result.rows_skipped += len(invalid)

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result)
        if applicant is None:
            continue
        touched.add(applicant.id)

        if applicant.motivation_text != row["motivation_text"]:
            audit_service.log_change(
                db, "Applicant", applicant.id, "motivation_text",
                applicant.motivation_text, row["motivation_text"], imported_by,
            )
            applicant.motivation_text = row["motivation_text"]
            applicant.motivation_submitted_at = datetime.now(timezone.utc)


def _count_mark_outcome(result: ImportResult, outcome: str) -> None:
    """Route a single _upsert_mark outcome to the right counter."""
    if outcome == "created":
        result.marks_created += 1
    elif outcome == "updated":
        result.marks_updated += 1


# MAIN ENTRY POINT


def _read_sheet(ws) -> tuple[list, list[dict]]:
    """Turn a worksheet into (headers, row-dicts). Row 1 is assumed to be the header row."""
    headers = [c.value for c in ws[1]]
    rows = [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True)]
    return headers, rows


def import_snapshot(db, files: list, program_id: int, imported_by: int) -> ImportResult:
    """
    Accepts one or more uploaded files (standalone or bundled workbooks), auto-detects
    every recognizable sheet inside them, and imports all of it in a single transaction.

    files: list of (filename, openpyxl.Workbook) — already-loaded workbooks,
           loading/parsing the raw upload bytes is the router's job, not this function's.

    Does NOT commit or rollback — per this codebase's convention, the router commits
    after this returns successfully, and rolls back in its except block on failure.
    All writes here happen through the same db session, so a router-level rollback
    correctly undoes the whole batch if anything downstream fails.

    This function's only job is dispatch: identify each sheet, hand it to the right
    importer, and collect the result. The actual per-sheet work lives in the
    _import_*_rows functions above.
    """
    result = ImportResult()
    touched_applicant_ids: set[int] = set()

    for filename, workbook in files:
        for sheet_name in workbook.sheetnames:
            headers, rows = _read_sheet(workbook[sheet_name])
            sheet_type = _detect_sheet_type(set(headers), sheet_name)

            if sheet_type is None:
                # Distinguish "known-and-intentionally-ignored" (Extracted,
                # CSApplicationProcessing, Decisions*) from "genuinely unrecognized" —
                # only the latter needs surfacing, since the former is expected and
                # would just create noise in the preview.
                if (sheet_name not in _IGNORED_SHEET_NAMES
                        and not sheet_name.startswith(_IGNORED_SHEET_PREFIXES)):
                    result.unrecognized_sheets.append(f"{filename}:{sheet_name}")
                continue

            result.sheets_detected.append(f"{filename}:{sheet_name} ({sheet_type})")

            if sheet_type == "asr":
                _import_asr_rows(db, rows, program_id, imported_by, result, touched_applicant_ids)
            elif sheet_type == "uct_marks":
                _import_uct_marks_rows(db, rows, imported_by, result, touched_applicant_ids)
            elif sheet_type == "it_processing":
                _import_it_processing_rows(db, rows, imported_by, result, touched_applicant_ids)
            elif sheet_type == "motivations":
                _import_motivations_rows(db, rows, headers, imported_by, result, touched_applicant_ids)

    result.flagged = deduplicate(db, list(touched_applicant_ids))
    return result


# IMPORT BATCH PERSISTENCE
#
# import_snapshot() above only returns an in-memory ImportResult — nothing
# about the run is durable until create_import_batch() below writes it to the
# ImportBatch table. Kept as a separate step (not folded into import_snapshot
# itself) so import_snapshot stays focused on "what changed in the data,"
# while persistence of the summary is the router's explicit second step —
# same reasoning as decision_service.mark_exported being separate from
# record_decision.


def create_import_batch(db, program_id: int, imported_by: int, import_result: ImportResult, filenames: list[str]) -> ImportBatch:
    """
    Persists one ImportResult as a queryable ImportBatch row. filenames is
    passed separately rather than pulled from import_result.sheets_detected,
    since sheets_detected holds "filename:sheet (type)" strings, not the bare
    filenames this field is meant to hold.
    """
    batch = ImportBatch(
        imported_by_id=imported_by,
        program_id=program_id,
        filenames=filenames,
        sheets_detected=import_result.sheets_detected,
        unrecognized_sheets=import_result.unrecognized_sheets,
        applicants_created=import_result.applicants_created,
        applicants_updated=import_result.applicants_updated,
        applications_created=import_result.applications_created,
        marks_created=import_result.marks_created,
        marks_updated=import_result.marks_updated,
        rows_skipped=import_result.rows_skipped,
        flagged_count=len(import_result.flagged),
    )
    db.add(batch)
    db.flush()
    return batch


def get_import_batch(db, batch_id: int) -> ImportBatch | None:
    return db.query(ImportBatch).get(batch_id)


def get_import_history(db, program_id: int, skip: int = 0, limit: int = 50) -> list[ImportBatch]:
    """Past import runs for a program, most recent first."""
    return (
        db.query(ImportBatch)
        .filter_by(program_id=program_id)
        .order_by(ImportBatch.imported_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def preview_import(db, program_id: int, files: list) -> dict:
    """
    Dry-run: detects and parses every sheet WITHOUT writing anything to the
    database, so an admin can catch a malformed file before it touches real
    data. Deliberately does not reuse import_snapshot() with a rollback-after
    trick — that would still flush audit log entries and object states into
    the session, requiring a full session reset to undo cleanly. Running the
    parsers directly and never touching db.add()/db.flush() at all is the
    simpler guarantee: nothing here CAN write, because nothing here calls
    the functions that write.

    files: list of (filename, openpyxl.Workbook) — same shape as import_snapshot.
    """
    sheets_preview = []
    unrecognized = []
    warnings = []

    for filename, workbook in files:
        for sheet_name in workbook.sheetnames:
            headers, rows = _read_sheet(workbook[sheet_name])
            sheet_type = _detect_sheet_type(set(headers), sheet_name)

            if sheet_type is None:
                if (sheet_name not in _IGNORED_SHEET_NAMES
                        and not sheet_name.startswith(_IGNORED_SHEET_PREFIXES)):
                    unrecognized.append(f"{filename}:{sheet_name}")
                continue

            parser = {
                "asr": _parse_asr_sheet,
                "uct_marks": _parse_uct_marks_sheet,
                "it_processing": _parse_it_processing_sheet,
            }.get(sheet_type)
            if parser:
                parsed, invalid = parser(rows)
            elif sheet_type == "motivations":
                parsed, invalid = _parse_motivations_sheet(rows, headers)
            else:
                parsed, invalid = rows, []

            if invalid:
                warnings.append(f"{filename}:{sheet_name} — {len(invalid)} invalid row(s) will be skipped")

            sheets_preview.append({
                "filename": filename,
                "sheet_name": sheet_name,
                "type": sheet_type,
                "row_count": len(rows),
                "sample_rows": parsed[:5],
            })

    return {
        "files_submitted": len(files),
        "sheets_detected": sheets_preview,
        "unrecognized_sheets": unrecognized,
        "errors": [],
        "warnings": warnings,
    }
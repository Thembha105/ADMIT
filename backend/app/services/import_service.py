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

 
def _get_or_create_applicant(db, row: dict, imported_by: int) -> tuple[Applicant, bool]:
    """Returns (applicant, created). Updates changed fields and logs them if the applicant already exists."""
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
        return applicant, True
 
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
    return applicant, changed
 
 
def _get_or_create_application(db, applicant: Applicant, program_id: int, imported_by: int) -> tuple[Application, bool]:
    application = db.query(Application).filter_by(applicant_id=applicant.id, program_id=program_id).first()
    if application is None:
        application = Application(applicant_id=applicant.id, program_id=program_id, status=ApplicationStatus.APPLIED)
        db.add(application)
        db.flush()
        audit_service.log_change(db, "Application", application.id, "create", None, "applied", imported_by)
        return application, True
    return application, False
 
 
def _upsert_mark(db, applicant: Applicant, mark_row: dict, imported_by: int) -> tuple[Mark, bool]:
    """Upsert keyed on (applicant_id, course_id, source) — matches the unique constraint on Mark."""
    course_key = mark_row.get("course_id") or mark_row.get("course_name")
    existing = db.query(Mark).filter_by(
        applicant_id=applicant.id, source=mark_row["source"], course_id=mark_row.get("course_id"),
    ).first()
 
    if existing is None:
        mark = Mark(
            applicant_id=applicant.id,
            source=mark_row["source"],
            mark=mark_row["mark"],
            course_id=mark_row.get("course_id"),
            course_name=mark_row.get("course_name"),
            status=MarkStatus.PENDING_VERIFICATION,
        )
        db.add(mark)
        db.flush()
        audit_service.log_change(db, "Mark", mark.id, "create", None, mark_row["mark"], imported_by)
        return mark, True
 
    if existing.mark != mark_row["mark"]:
        audit_service.log_change(db, "Mark", existing.id, "mark", existing.mark, mark_row["mark"], imported_by)
        existing.mark = mark_row["mark"]
        existing.status = MarkStatus.PENDING_VERIFICATION  # changed mark needs re-verification
        existing.verified = False
        return existing, True
    return existing, False
 
 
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
 
 
# Main functiton(meat and potatoes.)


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
    """
    result = ImportResult()
    touched_applicant_ids = set()
 
    for filename, workbook in files:
        for sheet_name in workbook.sheetnames:
            ws = workbook[sheet_name]
            headers = [c.value for c in ws[1]]
            rows = [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True)]
 
            sheet_type = _detect_sheet_type(set(headers), sheet_name)
            if sheet_type is None:
                # Distinguish "known-and-intentionally-ignored" (Extracted, CSApplicationProcessing,
                # Decisions*) from "genuinely unrecognized" — only the latter needs surfacing,
                # since the former is expected and would just create noise in the preview.
                if sheet_name not in _IGNORED_SHEET_NAMES and not sheet_name.startswith(_IGNORED_SHEET_PREFIXES):
                    result.unrecognized_sheets.append(f"{filename}:{sheet_name}")
                continue
            result.sheets_detected.append(f"{filename}:{sheet_name} ({sheet_type})")
 
            if sheet_type == "asr":
                parsed, invalid = _parse_asr_sheet(rows)
                result.rows_skipped += len(invalid)
                for row in parsed:
                    applicant, created = _get_or_create_applicant(db, row, imported_by)
                    touched_applicant_ids.add(applicant.id)
                    result.applicants_created += int(created)
                    result.applicants_updated += int(not created)
                    _, app_created = _get_or_create_application(db, applicant, program_id, imported_by)
                    result.applications_created += int(app_created)
 
            elif sheet_type == "uct_marks":
                parsed, invalid = _parse_uct_marks_sheet(rows)
                result.rows_skipped += len(invalid)
                for row in parsed:
                    applicant = db.query(Applicant).filter_by(student_number=row["student_number"]).first()
                    if applicant is None:
                        result.rows_skipped += 1
                        continue
                    touched_applicant_ids.add(applicant.id)
                    _, mark_created = _upsert_mark(db, applicant, row, imported_by)
                    result.marks_created += int(mark_created)
 
            elif sheet_type == "it_processing":
                parsed, invalid = _parse_it_processing_sheet(rows)
                result.rows_skipped += len(invalid)
                for row in parsed:
                    applicant = db.query(Applicant).filter_by(student_number=row["student_number"]).first()
                    if applicant is None:
                        result.rows_skipped += 1
                        continue
                    touched_applicant_ids.add(applicant.id)
                    for field_name, value in row["screening"].items():
                        if value is not None and getattr(applicant, field_name) != value:
                            audit_service.log_change(
                                db, "Applicant", applicant.id, field_name,
                                getattr(applicant, field_name), value, imported_by,
                            )
                            setattr(applicant, field_name, value)
                    for mark_row in row["marks"]:
                        _, mark_created = _upsert_mark(db, applicant, mark_row, imported_by)
                        result.marks_created += int(mark_created)
 
            elif sheet_type == "motivations":
                parsed, invalid = _parse_motivations_sheet(rows, headers)
                result.rows_skipped += len(invalid)
                for row in parsed:
                    applicant = db.query(Applicant).filter_by(student_number=row["student_number"]).first()
                    if applicant is None:
                        result.rows_skipped += 1
                        continue
                    touched_applicant_ids.add(applicant.id)
                    if applicant.motivation_text != row["motivation_text"]:
                        audit_service.log_change(
                            db, "Applicant", applicant.id, "motivation_text",
                            applicant.motivation_text, row["motivation_text"], imported_by,
                        )
                        applicant.motivation_text = row["motivation_text"]
                        applicant.motivation_submitted_at = datetime.now(timezone.utc)
 
    result.flagged = deduplicate(db, list(touched_applicant_ids))
    return result
 













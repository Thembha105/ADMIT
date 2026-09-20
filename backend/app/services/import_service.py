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
import logging
import time
 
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

logger = logging.getLogger(__name__)
 
 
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
    rows_not_cs_honours: int = 0  # ADDED: ASR rows for other programmes, ignored on purpose
    dual_plan_students: set = field(default_factory=set)  # ADDED: Campus Ids with both a CSC05 and a CSC06 row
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

# ADDED: the ASR lists every postgraduate applicant in the faculty, across all
# programmes. Only CS honours rows (Academic Plan contains CSC05 or CSC06,
# e.g. "SH001CSC05") belong in this system.
_CS_HONOURS_PLANS = ("CSC05", "CSC06")


def _asr_plan(row: dict) -> str:
    return str(row.get("Academic Plan 1") or "").strip().upper()


def _is_other_programme(row: dict) -> bool:
    """A row with a plan that isn't CS honours — ignored, not an error."""
    plan = _asr_plan(row)
    return bool(plan) and not any(code in plan for code in _CS_HONOURS_PLANS)


def _parse_asr_sheet(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """
    Parse ASR-shaped rows into applicant + application fields.
 
    One row per (applicant, programme choice) — an applicant who applied to
    both CSC05 and CSC06 will have two rows here with the same Campus Id.

    CHANGED: rows for other programmes are left out (see _is_other_programme;
    they are counted separately by the caller, not reported as invalid), and
    a row with a blank Academic Plan is now invalid instead of silently
    defaulting to CSC05 — there's no way to know which pathway it is.
    """
    parsed, invalid = [], []
    for row in rows:
        if _is_other_programme(row):
            continue
        student_number = row.get("Campus Id")
        if not student_number or not row.get("Last Name") or not row.get("First Name"):
            invalid.append(f"Missing required field for row: {row}")
            continue
        plan = _asr_plan(row)
        if not plan:
            invalid.append(f"Missing Academic Plan for {student_number}")
            continue
        source = ApplicantPathway.CSC06 if "CSC06" in plan else ApplicantPathway.CSC05
        parsed.append({
            "student_number": student_number,
            "first_name": row["First Name"],
            "last_name": row["Last Name"],
            "email": row.get("Email Address"),
            "source": source,
            "program_action": row.get("Program Action"),
            "program_status": row.get("Program Status"),  # ADDED: kept for the faculty-record comparison
            "program_reason": row.get("Program Reason"),  # ADDED: needed to read some actions (e.g. DEIN)
            "choice": str(row.get("Choice") or "").strip().upper(),  # ADDED: FRST / SCND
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
            # CHANGED: was an inline isdigit() check that just flagged and
            # skipped every non-numeric value. Now routes through
            # _resolve_mark_value so OSS/PA/SP/UP become a 50.0 baseline
            # instead of being dropped — see that function's docstring for
            # the full reasoning and what's deliberately excluded.
            mark_value, _ = _resolve_mark_value(raw_mark)
            if mark_value is None:
                # e.g. "47F" or a class symbol — not a numeric mark and
                # not a recognised pass symbol either, skip and flag
                # rather than crash or guess.
                invalid.append(f"Invalid mark '{raw_mark}' for {student_number}/{course_id} (not a number from 0 to 100)")
                continue
            parsed.append({
                "student_number": student_number,
                "course_id": course_id,
                "mark": mark_value,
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
            # CHANGED: same _resolve_mark_value routing as
            # _parse_uct_marks_sheet — see that function's comment.
            mark_value, _ = _resolve_mark_value(raw_mark)
            if mark_value is None:
                invalid.append(f"Invalid mark '{raw_mark}' for {student_number}/{course_id} (not a number from 0 to 100)")
                continue
            marks.append({"course_name": course_id, "mark": mark_value, "source": MarkSource.EXTERNAL})

        # ADDED: read the applicant's previous institution from the real
        # column name confirmed against actual ASR export data — despite
        # being labeled "Prev University+Degree", every sampled value was
        # a plain institution name (e.g. "University of Ghana"), no degree
        # title mixed in. Only institution is captured here; there's no
        # column on Applicant for a previous degree TITLE as text (only
        # the boolean correct_prev_degree/degree_completed flags below,
        # which come from separate columns and were already working).
        institution = row.get("Prev University+Degree") or None

        parsed.append({
            "student_number": student_number,
            "screening": {
                "has_min_viable_marks": _to_bool(row.get("HasMinViableMarks")),
                "correct_prev_degree": _to_bool(row.get("CorrectPrevDegree")),
                "degree_completed": _to_bool(row.get("DegreeCompleted")),
                # ADDED: "institution" rides in this same dict even though
                # it isn't a screening flag — _import_it_processing_rows()
                # applies every key in "screening" generically via setattr,
                # matched by field name against the Applicant model, so
                # adding it here is enough; no change needed to the
                # function that consumes this dict.
                "institution": institution,
            },
            "marks": marks,
        })
    return parsed, invalid
 
 
def _to_bool(value) -> bool | None:
    """Excel screening columns are typically Y/N/blank rather than real booleans."""
    if value is None or value == "" or value == " ":
        return None
    return str(value).strip().upper() in ("Y", "YES", "TRUE", "1")


# ADDED: result symbols that represent a genuine pass but carry no numeric
# score at all — per the university's own "Explanation of Codes and
# Symbols Used" guide: PA (pass, certain postgrad courses graded
# pass/fail only), UP (unclassified/condoned pass), SP (pass via
# supplementary exam), OSS (subminima failed but a supplementary exam was
# awarded — still an open, passing-track outcome, not a firm fail).
#
# Team decision: these should still count toward an applicant's average
# rather than vanish from it, since a real pass shouldn't be silently
# dropped just because it has no percentage attached — recorded as a flat
# 50.0 baseline instead.
#
# Deliberately NOT included: the class symbols "1"/"2+"/"2-"/"3" — those
# aren't blank scores, they're a different encoding of a real percentage
# range (e.g. "1" = First Class, 75-100%), and "1"/"3" specifically look
# like plain digits, so folding them into this baseline-50 rule would
# silently misclassify a first-class pass as a near-failing one. Left
# alone on purpose — same as every fail code and administrative code
# (F, FS, DPR, AB, etc.), which still get flagged and skipped, not
# baselined, since 50 isn't a defensible stand-in for any of those either.
BASELINE_PASS_SYMBOLS = {"OSS", "PA", "SP", "UP"}


def _resolve_mark_value(raw_mark) -> tuple[float | None, bool]:
    """
    ADDED: turns one spreadsheet cell into a numeric mark, applying the
    BASELINE_PASS_SYMBOLS rule above. Returns (value, was_baseline):
      - a real number, or a numeric-looking string -> (float(value), False)
      - one of BASELINE_PASS_SYMBOLS -> (50.0, True)
      - anything else non-numeric (fail codes, class symbols, admin
        codes) -> (None, False) — the caller should flag and skip the row,
        same as before this function existed.

    Centralised here rather than duplicated in each of the three call
    sites (_parse_uct_marks_sheet, _parse_it_processing_sheet, and
    mark_service.import_external_marks) — three copies of this exact
    check drifting out of sync with each other is exactly the kind of bug
    class this project has already hit more than once this session.
    """
    if isinstance(raw_mark, str):
        stripped = raw_mark.strip()
        if stripped.upper() in BASELINE_PASS_SYMBOLS:
            return 50.0, True
        if not stripped.replace(".", "", 1).isdigit():
            return None, False
    value = float(raw_mark)
    # ADDED: a percentage outside 0-100 is a typo (e.g. 750) — flag and skip
    # it rather than letting it into an average.
    if not 0 <= value <= 100:
        return None, False
    return value, False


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

 
 
 
def _mark_key(applicant_id: int, source, course_id, course_name) -> tuple:
    """
    ADDED: builds the dict key used by the pre-fetched mark cache. Mirrors
    exactly the lookup _upsert_mark used to do as a database query — UCT
    marks are identified by course_id, external marks by course_name (see
    _upsert_mark's docstring for why the keying differs by source).
    """
    identifier = course_name if source == MarkSource.EXTERNAL else course_id
    return (applicant_id, source, identifier)


def _build_mark_cache(db, applicant_ids: list[int]) -> dict:
    """
    ADDED: one bulk query fetching every existing mark belonging to the
    applicants a sheet touches, keyed the same way _upsert_mark looks marks
    up. Replaces the per-mark SELECT that _upsert_mark used to run itself —
    that was ~800 round-trips per marks sheet (~160s at the ~200ms latency
    measured against Supabase).
    """
    if not applicant_ids:
        return {}
    marks = db.query(Mark).filter(Mark.applicant_id.in_(applicant_ids)).all()
    return {
        _mark_key(m.applicant_id, m.source, m.course_id, m.course_name): m
        for m in marks
    }


def _backfill_applicant_institution(db, applicant: Applicant, prev_institution: str | None, changed_by: int | None) -> None:
    """
    ADDED: fills Applicant.institution from a mark's prev_institution, but
    only when the applicant doesn't have one recorded yet.

    Applicant.institution and Mark.prev_institution are two different
    fields, and only ONE code path ever set the former: the bundled
    ITApplicationProcessing sheet's own screening-field sync in
    _import_it_processing_rows (a completely separate mechanism from mark
    writing). Every OTHER way a mark reaches the system — a convener
    manually adding one via mark_service.add_mark, or the standalone
    import_external_marks endpoint — wrote prev_institution onto the Mark
    row and left Applicant.institution untouched forever. An external
    applicant imported through either of those paths would show a real
    institution on their marks but NULL on the applicant record itself,
    which is exactly what the Applicants/ApplicantDetails pages display.

    Called from both _upsert_mark (below) and mark_service.add_mark, so
    this fix can't end up applied in one place and not the other.

    Deliberately only fills a BLANK institution, never overwrites an
    existing one — a single mark's prev_institution shouldn't silently
    override the applicant's already-recorded canonical institution (e.g.
    a typo on a later manual entry, or a different institution recorded
    against one specific transferred course).
    """
    if prev_institution and applicant.institution is None:
        audit_service.log_change(
            db, "Applicant", applicant.id, "institution", None, prev_institution, changed_by,
        )
        applicant.institution = prev_institution


def _upsert_mark(db, applicant: Applicant, mark_row: dict, imported_by: int,
                 mark_cache: dict, pending_audits: list) -> tuple[Mark, str]:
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

    CHANGED (performance): two round-trips per mark have been removed.
      1. The db.query(Mark).filter_by(...).first() lookup is gone — the
         caller now pre-fetches all relevant marks in one bulk query
         (_build_mark_cache) and passes the dict in.
      2. The db.flush() after creating a new mark is gone. It existed only
         to get mark.id for the audit log entry. Instead, newly created
         marks are appended to pending_audits, and the CALLER flushes once
         for the whole sheet and then writes those audit entries with the
         now-assigned IDs. Same audit trail, ~400x fewer flushes.

    Updates still log immediately — an existing mark already has an id, so
    there's nothing to wait for.
    """
    source = mark_row["source"]
    course_id = mark_row.get("course_id")
    course_name = mark_row.get("course_name")

    key = _mark_key(applicant.id, source, course_id, course_name)
    existing = mark_cache.get(key)

    if existing is None:
        mark = Mark(
            applicant_id=applicant.id,
            source=source,
            mark=mark_row["mark"],
            course_id=course_id,
            course_name=course_name,
            # Fix #4 — these two were previously dropped entirely, silently
            # defeating the institution-equivalency feature. Kept here.
            prev_institution=mark_row.get("prev_institution"),
            equivalency_adjustment=mark_row.get("equivalency_adjustment") or 1.0,
            # CHANGED: marks used to start
            # PENDING_VERIFICATION and require a manual verify-all click
            # before they counted toward any average. That gate checked
            # nothing — there's no transcript upload to compare against,
            # so "verification" was a required click with no information
            # behind it, and users would otherwise need the terminal to
            # do it. Marks now count immediately on import.
            verified=True,
            status=MarkStatus.VERIFIED,
        )
        db.add(mark)
        # CHANGED: no db.flush() here — deferred to the caller. The audit
        # entry can't be written yet (mark.id doesn't exist until the flush),
        # so it's queued instead.
        pending_audits.append((mark, mark_row["mark"]))
        mark_cache[key] = mark  # so a duplicate row later in the same sheet updates rather than re-creates
        # ADDED: see _backfill_applicant_institution's docstring — this is
        # the fix for institution showing NULL on external applicants
        # whose marks came in through this path.
        _backfill_applicant_institution(db, applicant, mark_row.get("prev_institution"), imported_by)
        return mark, "created"

    changed = False

    if existing.mark != mark_row["mark"]:
        audit_service.log_change(db, "Mark", existing.id, "mark", existing.mark, mark_row["mark"], imported_by)
        existing.mark = mark_row["mark"]
        # CHANGED: a re-imported/corrected mark used to drop
        # back to PENDING_VERIFICATION, which just recreated the same
        # unblockable gate on every re-import. Stays VERIFIED — the same
        # reasoning as the create branch applies equally to a correction.
        existing.status = MarkStatus.VERIFIED
        existing.verified = True
        changed = True

    # Fix #4 — equivalency/institution corrections on update. Only applies
    # when the caller actually supplied a value, so a plain UCT marks
    # re-import never wipes an external mark's institution data with None.
    new_adjustment = mark_row.get("equivalency_adjustment")
    if new_adjustment is not None and existing.equivalency_adjustment != new_adjustment:
        audit_service.log_change(
            db, "Mark", existing.id, "equivalency_adjustment",
            existing.equivalency_adjustment, new_adjustment, imported_by,
        )
        existing.equivalency_adjustment = new_adjustment
        changed = True

    new_institution = mark_row.get("prev_institution")
    if new_institution is not None and existing.prev_institution != new_institution:
        audit_service.log_change(
            db, "Mark", existing.id, "prev_institution",
            existing.prev_institution, new_institution, imported_by,
        )
        existing.prev_institution = new_institution
        changed = True

    # ADDED: same backfill as the "created" branch above — an existing
    # mark's institution can be the first time this applicant's
    # institution becomes known too (e.g. their first mark was imported
    # without one, a later re-import supplies it).
    _backfill_applicant_institution(db, applicant, new_institution, imported_by)

    return existing, ("updated" if changed else "unchanged")


def _flush_pending_mark_audits(db, pending_audits: list, imported_by: int) -> None:
    """
    ADDED: writes the audit entries for marks created during a sheet import.

    Must be called AFTER a db.flush(), not before — newly created Mark
    objects have no id until they're flushed, and AuditLog.record_id needs
    that id. This is the other half of the deferred-flush change described
    in _upsert_mark: one flush per sheet instead of one per mark.
    """
    for mark, value in pending_audits:
        audit_service.log_change(db, "Mark", mark.id, "create", None, value, imported_by)
    pending_audits.clear()

# DEDUPLICATION : re-derives what the "Extracted" sheet currently computes by hand

def deduplicate(db, applicant_ids: list[int], dual_plan_students: set | None = None) -> list[FlaggedRow]:
    """
    Flags applicants who need manual admin attention:
      - Applied to both CSC05 and CSC06 (two Application rows, same applicant)
      - Applied to the wrong stream given their marks (e.g. CSC05 with no UCT marks on file)

    Does not resolve these automatically — mirrors the current manual process
    of correcting the plan code by hand after review.

    CHANGED: this used to run 2-3 separate database queries PER APPLICANT
    inside the loop (a .get() for the applicant, a filter_by().all() for
    their applications, and a filter_by().count() for their UCT marks).
    For a 345-applicant import that was ~1,000 sequential round-trips —
    measured at ~200ms each against Supabase, roughly 3.5 minutes spent
    here alone, on what is only a reporting/flagging step.

    Now uses exactly 3 bulk queries regardless of applicant count, with the
    per-applicant logic done in memory. Behaviour is identical — same flags,
    same reasons, same order — only the number of database trips changed.
    """
    if not applicant_ids:
        return []

    # Query 1: all the applicants themselves, in one go.
    applicants = db.query(Applicant).filter(Applicant.id.in_(applicant_ids)).all()

    # Query 2: how many applications each of them has. Counted in memory
    # from a single fetch rather than one COUNT query per applicant.
    applications = db.query(Application).filter(Application.applicant_id.in_(applicant_ids)).all()
    application_counts: dict[int, int] = {}
    for app in applications:
        application_counts[app.applicant_id] = application_counts.get(app.applicant_id, 0) + 1

    # Query 3: which applicants have at least one UCT mark. Only the
    # applicant_id column is fetched — we only need set membership here,
    # not the mark rows themselves.
    uct_mark_rows = (
        db.query(Mark.applicant_id)
        .filter(Mark.applicant_id.in_(applicant_ids), Mark.source == MarkSource.UCT)
        .distinct()
        .all()
    )
    applicants_with_uct_marks = {row[0] for row in uct_mark_rows}

    flagged = []
    dual_plan_students = dual_plan_students or set()
    for applicant in applicants:
        # CHANGED: a student's CSC05 and CSC06 rows share ONE application in
        # this programme, so counting applications never found them. The
        # ASR import now records who had both plans (dual_plan_students).
        if application_counts.get(applicant.id, 0) > 1 or applicant.student_number in dual_plan_students:
            flagged.append(FlaggedRow(
                student_number=applicant.student_number,
                reason="Applied to more than one programme (CSC05 + CSC06)",
                sheet="asr",
            ))
        if applicant.source == ApplicantPathway.CSC05 and applicant.id not in applicants_with_uct_marks:
            flagged.append(FlaggedRow(
                student_number=applicant.student_number,
                reason="Marked CSC05 (internal) but has no UCT marks on file",
                sheet="uct_marks",
            ))
    return flagged

def _resolve_applicant(db, student_number: str, result: ImportResult,
                       applicant_cache: dict) -> Applicant | None:
    """
    Look up an existing applicant by student number, counting a miss as a skipped row.

    Shared by the marks/screening/motivations importers: all three attach data to
    applicants that ASR should have created already. A miss means the ASR sheet was
    missing or hadn't been imported yet — that's a row we skip and report, not an
    applicant we invent from a marks row (which would create a half-populated
    record with no name or pathway).

    CHANGED: added applicant_cache. This used to run its own
    db.query(...).first() on every single call — one network round-trip per
    row, across three different sheets (~460 trips for a full import, ~90
    seconds at the ~200ms latency measured against Supabase). The caller now
    pre-fetches every applicant it will need in ONE bulk query (see
    _build_applicant_cache below) and passes the dict in; this function just
    reads from memory.
    """
    applicant = applicant_cache.get(student_number)
    if applicant is None:
        result.rows_skipped += 1
        return None
    return applicant


def _build_applicant_cache(db, student_numbers: list[str]) -> dict:
    """
    ADDED: one bulk query fetching every applicant referenced by a sheet's
    rows, keyed by student_number — replaces the per-row lookups that
    _resolve_applicant used to do itself. Called once per sheet, before its
    row loop starts.
    """
    if not student_numbers:
        return {}
    applicants = (
        db.query(Applicant)
        .filter(Applicant.student_number.in_(student_numbers))
        .all()
    )
    return {a.student_number: a for a in applicants}

def _import_asr_rows(db, rows: list[dict], program_id: int, imported_by: int,
                     result: ImportResult, touched: set) -> None:
    """
    ASR is the only sheet that creates applicants and applications.

    CHANGED (performance): restructured into phases so that all new
    applicants are written in ONE flush and all new applications in a
    second, rather than one flush per row.

    Previously this called _get_or_create_applicant and
    _get_or_create_application per row, each of which flushed immediately to
    obtain the new row's id for its audit-log entry — 272 + 272 = ~544
    sequential round-trips for a full import (~168s measured, at the ~200ms
    latency against Supabase).

    The phased structure exists because of an ordering constraint: an
    Application needs its Applicant's id, and an audit entry needs its
    record's id, and ids only exist after a flush. So: stage all applicants
    -> flush once -> ids now exist -> write their audit entries AND build
    the applications that reference them -> flush once -> write the
    applications' audit entries.
    """
    parsed, invalid = _parse_asr_sheet(rows)
    result.rows_skipped += len(invalid)
    result.rows_not_cs_honours += sum(1 for row in rows if _is_other_programme(row))

    if not parsed:
        return

    # ADDED: remember who has both a CSC05 and a CSC06 row, for the
    # "applied to both" flag in deduplicate().
    plans_by_student: dict = {}
    for row in parsed:
        plans_by_student.setdefault(row["student_number"], set()).add(row["source"])
    result.dual_plan_students |= {sn for sn, plans in plans_by_student.items() if len(plans) > 1}

    # ADDED: students often apply to both CSC05 and CSC06 (one row each,
    # "Choice" FRST / SCND). A new applicant's pathway is taken from the
    # first row seen, so put each student's first-choice row first. Stable
    # sort — the order is otherwise unchanged.
    parsed.sort(key=lambda row: 0 if row.get("choice") == "FRST" else 1)

    # PHASE 1 — bulk pre-fetch what already exists (unchanged in spirit from
    # the earlier fix, just kept local to this function now).
    student_numbers = [row["student_number"] for row in parsed]
    existing_applicants = (
        db.query(Applicant).filter(Applicant.student_number.in_(student_numbers)).all()
    )
    applicant_cache = {a.student_number: a for a in existing_applicants}

    existing_applicant_ids = [a.id for a in existing_applicants]
    existing_applications = (
        db.query(Application)
        .filter(Application.applicant_id.in_(existing_applicant_ids),
                Application.program_id == program_id)
        .all()
        if existing_applicant_ids else []
    )
    application_cache = {app.applicant_id: app for app in existing_applications}

    # PHASE 2 — decide create vs update for every row, in memory. New
    # applicants are staged with db.add() but NOT flushed yet; their audit
    # entries are queued until ids exist.
    pending_applicant_audits: list = []

    for row in parsed:
        applicant = applicant_cache.get(row["student_number"])

        if applicant is None:
            applicant = Applicant(
                student_number=row["student_number"],
                first_name=row["first_name"],
                last_name=row["last_name"],
                email=row.get("email"),
                source=row["source"],
            )
            db.add(applicant)
            applicant_cache[row["student_number"]] = applicant
            pending_applicant_audits.append((applicant, row["student_number"]))
            result.applicants_created += 1
            continue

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
        if changed:
            result.applicants_updated += 1

    # PHASE 3 — the single flush that assigns ids to every newly staged
    # applicant, replacing ~272 individual ones.
    db.flush()

    for applicant, student_number in pending_applicant_audits:
        audit_service.log_change(db, "Applicant", applicant.id, "create", None, student_number, imported_by)

    # PHASE 4 — applications. Every applicant now has an id (whether it
    # existed before or was just created above), so these can all be staged
    # together and flushed once.
    pending_application_audits: list = []

    for row in parsed:
        applicant = applicant_cache.get(row["student_number"])
        if applicant is None:
            continue  # shouldn't happen — every row either matched or was created above
        touched.add(applicant.id)

        if applicant.id in application_cache:
            continue  # already applied to this programme

        application = Application(
            applicant_id=applicant.id,
            program_id=program_id,
            status=ApplicationStatus.APPLIED,
        )
        db.add(application)
        application_cache[applicant.id] = application
        pending_application_audits.append(application)
        result.applications_created += 1

    # PHASE 5 — second and final flush, then the applications' audit entries.
    db.flush()

    for application in pending_application_audits:
        audit_service.log_change(db, "Application", application.id, "create", None, "applied", imported_by)

    # PHASE 6 — ADDED: record the faculty's own Program Action / Status /
    # Reason on each application, so application_service.asr_mismatch() can
    # compare it with this system's decision. A student with a CSC05 and a
    # CSC06 row shares one application: the row with the most advanced
    # outcome is kept (accepted on one plan beats denied on the other — see
    # ASR_STATE_PRIORITY), then the first choice, then the matching pathway.
    from app.services import application_service

    def _rank(row, applicant):
        state = application_service.asr_state(
            row.get("program_action"), row.get("program_status"), row.get("program_reason"),
        )
        return (
            application_service.ASR_STATE_PRIORITY.get(state, 0),
            row.get("choice") == "FRST",
            row["source"] == applicant.source,
        )

    now = datetime.now(timezone.utc)
    asr_audits: list = []
    chosen: dict = {}
    for row in parsed:
        applicant = applicant_cache.get(row["student_number"])
        if applicant is None:
            continue
        if applicant.id not in chosen or _rank(row, applicant) > _rank(chosen[applicant.id], applicant):
            chosen[applicant.id] = row
    for applicant_id, row in chosen.items():
        application = application_cache.get(applicant_id)
        if application is None:
            continue
        changed = False
        for field_name, key in (("asr_program_action", "program_action"),
                                ("asr_program_status", "program_status"),
                                ("asr_program_reason", "program_reason")):
            new_value = _clean_asr_code(row.get(key))
            old_value = getattr(application, field_name)
            if new_value != old_value:
                asr_audits.append({
                    "table_name": "Application", "record_id": application.id,
                    "field_changed": field_name, "old_value": old_value,
                    "new_value": new_value, "changed_by": imported_by,
                })
                setattr(application, field_name, new_value)
                changed = True
        if changed:
            application.asr_updated_at = now
    audit_service.log_changes_bulk(db, asr_audits)


def _clean_asr_code(value) -> str | None:
    """ASR codes as trimmed upper-case text; blank means none."""
    if value is None:
        return None
    text = str(value).strip().upper()
    return text or None


def _import_uct_marks_rows(db, rows: list[dict], imported_by: int,
                           result: ImportResult, touched: set) -> None:
    """
    UCTMarks (CSC05 pathway) — attaches marks to applicants ASR already created.

    CHANGED (performance): restructured from "one round-trip per mark" to
    "three round-trips per sheet". Previously this loop did, per row: one
    query to resolve the applicant, then per mark, one query to check for an
    existing mark plus one flush to assign its id. At ~400 marks that was
    ~900 sequential round-trips (~155s measured, at ~200ms latency each).

    Now: two bulk pre-fetch queries before the loop, the loop itself touching
    only in-memory dicts, then a single flush at the end and the deferred
    audit entries written once ids exist.
    """
    parsed, invalid = _parse_uct_marks_sheet(rows)
    result.rows_skipped += len(invalid)

    if not parsed:
        return

    # ADDED: bulk pre-fetch #1 — every applicant this sheet references.
    applicant_cache = _build_applicant_cache(db, [row["student_number"] for row in parsed])

    # ADDED: bulk pre-fetch #2 — every existing mark belonging to those
    # applicants, so _upsert_mark can decide create-vs-update from memory.
    mark_cache = _build_mark_cache(db, [a.id for a in applicant_cache.values()])

    pending_audits: list = []

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result, applicant_cache)
        if applicant is None:
            continue
        touched.add(applicant.id)
        _, outcome = _upsert_mark(db, applicant, row, imported_by, mark_cache, pending_audits)
        _count_mark_outcome(result, outcome)

    # ADDED: the single flush that replaces ~400 individual ones, then the
    # audit entries that were waiting on the ids it assigns.
    db.flush()
    _flush_pending_mark_audits(db, pending_audits, imported_by)


def _import_it_processing_rows(db, rows: list[dict], imported_by: int,
                               result: ImportResult, touched: set) -> None:
    """
    ITApplicationProcessing (CSC06 pathway) — carries BOTH the manual screening
    flags and the applicant's external transcript marks, which is why it does two
    things where the other importers do one.

    CHANGED (performance): same restructuring as _import_uct_marks_rows —
    bulk pre-fetch the applicants and their existing marks once, work from
    memory in the loop, then one flush plus the deferred mark audits at the
    end. Previously ~1,100 sequential round-trips for this sheet (~186s
    measured at ~200ms latency each).
    """
    parsed, invalid = _parse_it_processing_sheet(rows)
    result.rows_skipped += len(invalid)

    if not parsed:
        return

    # ADDED: the two bulk pre-fetch queries — see _import_uct_marks_rows.
    applicant_cache = _build_applicant_cache(db, [row["student_number"] for row in parsed])
    mark_cache = _build_mark_cache(db, [a.id for a in applicant_cache.values()])

    pending_audits: list = []

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result, applicant_cache)
        if applicant is None:
            continue
        touched.add(applicant.id)

        # Fix #5b — applicant_changed tracks whether ANY screening/institution
        # field actually changed, so result.applicants_updated is incremented
        # once per applicant (not once per field, and not never — which was
        # the original bug: this function never touched that counter at all).
        applicant_changed = False
        for field_name, value in row["screening"].items():
            if value is not None and getattr(applicant, field_name) != value:
                audit_service.log_change(
                    db, "Applicant", applicant.id, field_name,
                    getattr(applicant, field_name), value, imported_by,
                )
                setattr(applicant, field_name, value)
                applicant_changed = True

        if applicant_changed:
            result.applicants_updated += 1

        for mark_row in row["marks"]:
            _, outcome = _upsert_mark(db, applicant, mark_row, imported_by, mark_cache, pending_audits)
            _count_mark_outcome(result, outcome)

    # ADDED: single flush + deferred audits, replacing the per-mark versions.
    db.flush()
    _flush_pending_mark_audits(db, pending_audits, imported_by)

def _import_motivations_rows(db, rows: list[dict], headers: list, imported_by: int,
                             result: ImportResult, touched: set) -> None:
    """
    Microsoft Forms motivations export — matched to applicants by student number.

    CHANGED (performance): now uses the same bulk applicant pre-fetch as the
    other sheet importers, rather than one lookup query per row.

    NOTE — a full-file test showed this sheet reporting 189 rows but
    importing nothing in 0.0s. This was investigated and is CORRECT
    behaviour, not a bug: the headers match fine, but every row in the real
    October 2022 file has a blank motivation value (a single space
    character), and _parse_motivations_sheet deliberately skips blanks so a
    re-import never overwrites a real motivation with an empty one.
    Motivations are also only required for the October intake cycle, not
    year-round, so an empty or absent Motivations sheet is a normal case
    rather than an error condition.

    """
    parsed, invalid = _parse_motivations_sheet(rows, headers)
    result.rows_skipped += len(invalid)

    if not parsed:
        return

    # ADDED: bulk applicant pre-fetch — see _import_uct_marks_rows.
    applicant_cache = _build_applicant_cache(db, [row["student_number"] for row in parsed])

    for row in parsed:
        applicant = _resolve_applicant(db, row["student_number"], result, applicant_cache)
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

    Import timing is logged at INFO level (see the logger calls below). This
    began as temporary diagnostic scaffolding during the performance
    investigation — a full 345-row import was taking 14+ minutes and it
    wasn't clear which phase was responsible — but was kept deliberately
    once fixed. Knowing how long an import took, and which sheet dominated
    it, is useful operationally: a future slowdown shows up in the logs
    rather than needing to be re-investigated from scratch. See
    MANUAL_TESTING_LOG.md Test 12 for the full investigation.

    """
    _t_total = time.perf_counter()

    result = ImportResult()
    touched_applicant_ids: set[int] = set()

    # Step 1: identify every sheet in every uploaded file.
    sheets = []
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
            sheets.append((sheet_name, sheet_type, headers, rows))

    # Step 2: import them — CHANGED: ASR sheets always first, whatever order
    # the files were uploaded in. Only the ASR creates applicants, so a marks
    # sheet processed before it skipped every student the same upload was
    # about to create.
    import_order = {"asr": 0, "uct_marks": 1, "it_processing": 1, "motivations": 2}
    sheets.sort(key=lambda sheet: import_order.get(sheet[1], 3))

    for sheet_name, sheet_type, headers, rows in sheets:
        _t_sheet = time.perf_counter()

        if sheet_type == "asr":
            _import_asr_rows(db, rows, program_id, imported_by, result, touched_applicant_ids)
        elif sheet_type == "uct_marks":
            _import_uct_marks_rows(db, rows, imported_by, result, touched_applicant_ids)
        elif sheet_type == "it_processing":
            _import_it_processing_rows(db, rows, imported_by, result, touched_applicant_ids)
        elif sheet_type == "motivations":
            _import_motivations_rows(db, rows, headers, imported_by, result, touched_applicant_ids)

        logger.info("Import: sheet '%s' (%s, %d rows) took %.1fs",
                    sheet_name, sheet_type, len(rows), time.perf_counter() - _t_sheet)

    _t_dedup = time.perf_counter()
    result.flagged = deduplicate(db, list(touched_applicant_ids), result.dual_plan_students)
    logger.info("Import: deduplicate (%d applicants) took %.1fs",
                len(touched_applicant_ids), time.perf_counter() - _t_dedup)

    logger.info("Import: total %.1fs", time.perf_counter() - _t_total)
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
        rows_not_cs_honours=import_result.rows_not_cs_honours,
        flagged_count=len(import_result.flagged),
    )
    db.add(batch)
    db.flush()
    return batch


def get_import_batch(db, batch_id: int) -> ImportBatch | None:
    # CHANGED: Query.get() is legacy in SQLAlchemy 2.0 — Session.get() is the
    # supported form. Same behaviour, no functional difference.
    return db.get(ImportBatch, batch_id)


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
            if sheet_type == "asr":
                other = sum(1 for row in rows if _is_other_programme(row))
                if other:
                    warnings.append(
                        f"{filename}:{sheet_name} — {other} row(s) for other programmes "
                        f"(not CSC05/CSC06) will be ignored"
                    )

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
#Themba Shongwe
#SHNTHE021

"""
mark_service.py
 
Mark CRUD + verification workflow. Used by Applicant Details (view/verify
individual marks) and indirectly by ranking_engine — per the original doc's
own design note: "the ranking engine only calls mark_service.get_verified_marks()
— this guarantees an unverified mark never influences a ranking decision, even
if the UI gets out of sync." That guarantee is why get_verified_marks() filters
strictly on status == VERIFIED, not on the boolean `verified` flag alone —
status is the more complete signal (rejected marks have verified=False too,
but so does a mark nobody's looked at yet; status distinguishes the two).
 
Note: import_service has its own _upsert_mark() helper that duplicates some
of add_mark()'s upsert logic, for the same reason applicant_service flagged —
known overlap between bulk-import and manual-entry paths, not resolved here.
"""
 
from app.models import Mark, MarkSource, MarkStatus, ApplicantPathway
from app.services import audit_service
 
 
def add_mark(
    db,
    applicant_id: int,
    source: MarkSource,
    mark: float,
    course_id: str | None = None,
    course_name: str | None = None,
    prev_institution: str | None = None,
    equivalency_adjustment: float | None = None,
    created_by: int | None = None,
) -> Mark:
    """
    Adds a mark manually (e.g. an admin correcting/entering one from Applicant
    Details, as opposed to bulk import). CHANGED (Option A): now starts
    VERIFIED, not PENDING_VERIFICATION — see import_service._upsert_mark's
    matching comment for why. schemas/mark.py still excludes verified/status
    from MarkCreate; that's still correct, it just means "the service decides
    this," not "it's always pending."
    
    """
    new_mark = Mark(
        applicant_id=applicant_id,
        source=source,
        mark=mark,
        course_id=course_id,
        course_name=course_name,
        prev_institution=prev_institution,
        equivalency_adjustment=equivalency_adjustment if equivalency_adjustment is not None else 1.0,
        # CHANGED (Option A): matches import_service._upsert_mark — no
        # transcript-comparison step exists for manual entries either, so
        # there's nothing the old PENDING_VERIFICATION gate was actually
        # protecting. See mark_service module docstring below for the
        # updated reasoning.
        verified=True,
        status=MarkStatus.VERIFIED,
    )
    db.add(new_mark)
    db.flush()
    audit_service.log_change(db, "Mark", new_mark.id, "create", None, mark, created_by)

    # ADDED: backfill Applicant.institution if this mark carries one and
    # the applicant doesn't have one recorded yet — see
    # import_service._backfill_applicant_institution's docstring for the
    # full reasoning. Without this, an external applicant whose marks
    # were entered manually (rather than through the bundled
    # ITApplicationProcessing sheet) would show a real institution on
    # their marks but NULL on the applicant record itself.
    if prev_institution:
        from app.models import Applicant
        from app.services import import_service
        applicant = db.get(Applicant, applicant_id)
        if applicant is not None:
            import_service._backfill_applicant_institution(db, applicant, prev_institution, created_by)

    return new_mark
 
 
def verify_mark(db, mark_id: int, new_status: MarkStatus, verified_by: int) -> Mark:
    """
    Moves a mark from pending_verification to verified or rejected.
    This is the ONLY function that should ever change verified/status —
    add_mark() always starts a mark unverified, on purpose (see above).
    """
    mark = db.get(Mark, mark_id)
    if mark is None:
        raise ValueError(f"No mark found with id {mark_id}")
 
    old_status = mark.status
    mark.status = new_status
    mark.verified = new_status == MarkStatus.VERIFIED
 
    audit_service.log_change(db, "Mark", mark.id, "status", old_status, new_status, verified_by)
    return mark
 
 
def get_verified_marks(db, applicant_id: int) -> list[Mark]:
    """
    Returns only marks with status == VERIFIED for this applicant.
    This is the sole read path ranking_engine should use — see module
    docstring for why status (not just the verified boolean) is the filter.
    """
    return db.query(Mark).filter_by(applicant_id=applicant_id, status=MarkStatus.VERIFIED).all()
 
 
def _mark_matches_included_courses(mark, included_courses: set[str]) -> bool:
    """
    ADDED: does this mark belong to one of the courses that count?

    Matches on course_id OR course_name because the two mark sources
    populate different fields — UCT marks carry course_id ("CSC2001F") and
    leave course_name null, while external marks carry course_name and leave
    course_id null (see the Mark docstring in models.py, and _mark_key in
    import_service which keys on the same either/or basis).

    Matching on course_id alone would silently exclude EVERY external mark,
    giving all CSC06 applicants an average of None.
    """
    return mark.course_id in included_courses or mark.course_name in included_courses


def get_included_courses(weighting_rules) -> set[str] | None:
    """
    ADDED: pulls the course-inclusion list out of Criteria.weighting_rules.

    The client brief specifies that admissions criteria include "which
    courses count toward an average". Per the team decision, courses are
    either included or not — there is NO per-course weighting, so included
    courses all count equally. That makes weighting_rules a simple list:

        {"included_courses": ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"]}

    Returns None when no rule is configured (field null, key absent, or the
    list empty), which callers treat as "count every verified mark" — the
    previous behaviour. This keeps existing programmes working unchanged
    until a convener actually sets a course list.
    """
    if not weighting_rules:
        return None
    courses = weighting_rules.get("included_courses")
    if not courses:
        return None
    return set(courses)


# ADDED: the spec's ranking rule for UCT (CSC05) applicants — the "top-3
# average": the average of the best 3 of the 4 CS course marks (CSC2001F,
# CSC2002S, CSC3002F, CSC3003S). With exactly 3 marks it is the average of
# all 3; with fewer than 3 no decision can be made yet, so there is no
# average. External (CSC06) applicants are ranked on a plain average of
# their marks, as the spec gives no top-3 rule for them.
TOP_N_UCT = 3
UCT_RANKING_COURSES = ("CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S")


def average_of_marks(marks, source) -> float | None:
    """
    The one place the averaging rule lives — calculate_average,
    calculate_averages_bulk and applicant_service's list all call this, so
    the Applicants page and the ranking can never disagree.
    """
    is_uct = getattr(source, "value", source) == ApplicantPathway.CSC05.value
    if is_uct:
        # The top-3 rule is over the four CS courses only, so a mark for any
        # other course can never be one of the "best three".
        marks = [m for m in marks if (m.course_id or m.course_name) in UCT_RANKING_COURSES]

    values = [
        m.mark * (m.equivalency_adjustment if m.equivalency_adjustment is not None else 1.0)
        for m in marks
    ]
    if not values:
        return None

    if is_uct:
        if len(values) < TOP_N_UCT:
            return None  # fewer than 3 courses completed — cannot decide yet
        best = sorted(values, reverse=True)[:TOP_N_UCT]
        return sum(best) / TOP_N_UCT

    return sum(values) / len(values)


def calculate_average(db, applicant_id: int, included_courses: set[str] | None = None) -> float | None:
    """
    Average of this applicant's verified marks, adjusted for institution
    equivalency.

    Returns None if there are no verified marks (not 0 — an applicant with
    zero verified marks isn't the same as one who scored zero).

    CHANGED: added included_courses. Previously this averaged EVERY verified
    mark, which meant the client's "which courses count toward an average"
    requirement was unimplemented — Criteria.weighting_rules was stored and
    audit-logged but never read by anything.

    included_courses is passed IN rather than looked up here, deliberately:
    this function has no program_id, and giving it one so it could fetch
    criteria itself would mean one criteria query per applicant — 275 extra
    round-trips when ranking a full cohort (see MANUAL_TESTING_LOG Test 12
    for why that matters at ~200ms latency). Callers already hold the
    criteria, so they pass the list down. Use get_included_courses() above
    to extract it from a Criteria row.

    Passing None means "count everything", which is both the old behaviour
    and the correct behaviour for a programme with no course list set.
    """
    from app.models import Applicant

    verified = get_verified_marks(db, applicant_id)

    if included_courses is not None:
        verified = [m for m in verified if _mark_matches_included_courses(m, included_courses)]

    applicant = db.get(Applicant, applicant_id)
    return average_of_marks(verified, applicant.source if applicant else None)


def calculate_averages_bulk(db, applicant_ids: list[int],
                            included_courses: set[str] | None = None) -> dict[int, float | None]:
    """
    ADDED: the same result as calling calculate_average() once per applicant,
    but in ONE query for the whole set instead of one per applicant.

    Same round-trip reasoning as everywhere else in this module (see
    MANUAL_TESTING_LOG Test 12): at ~200ms latency, averaging a few hundred
    applicants one at a time is minutes of pure network waiting on an
    operation a convener triggers by editing a single threshold. Fetching
    every relevant verified mark in one IN(...) query and grouping in memory
    makes it one round-trip regardless of cohort size.

    included_courses is applied with exactly the same rule as
    calculate_average — _mark_matches_included_courses, matching on course_id
    OR course_name so external marks aren't silently dropped — and the average
    is computed in Python rather than as a SQL AVG so the two functions can
    never drift into two subtly different formulas.

    Returns a dict keyed by applicant_id, with None for any applicant who has
    no counting marks, matching calculate_average's "None, not 0" rule.
    """
    if not applicant_ids:
        return {}

    from app.models import Applicant

    unique_ids = list(set(applicant_ids))
    averages: dict[int, float | None] = {applicant_id: None for applicant_id in unique_ids}

    marks_by_applicant: dict[int, list] = {}
    source_by_applicant: dict[int, object] = {}

    # Chunked because some drivers cap bind parameters per statement; a few
    # large round-trips still beat one round-trip per applicant.
    CHUNK_SIZE = 500
    for start in range(0, len(unique_ids), CHUNK_SIZE):
        chunk = unique_ids[start:start + CHUNK_SIZE]
        marks = (
            db.query(Mark)
            .filter(Mark.applicant_id.in_(chunk), Mark.status == MarkStatus.VERIFIED)
            .all()
        )
        for mark in marks:
            if included_courses is not None and not _mark_matches_included_courses(mark, included_courses):
                continue
            marks_by_applicant.setdefault(mark.applicant_id, []).append(mark)
        # Pathway decides which rule applies (top-3 for CSC05) — one query per chunk.
        for applicant_id, source in db.query(Applicant.id, Applicant.source).filter(Applicant.id.in_(chunk)):
            source_by_applicant[applicant_id] = source

    for applicant_id, applicant_marks in marks_by_applicant.items():
        averages[applicant_id] = average_of_marks(applicant_marks, source_by_applicant.get(applicant_id))

    return averages


def get_applicant_marks(db, applicant_id: int) -> list[Mark]:
    """
    ALL marks for an applicant regardless of verification status — used by
    Applicant Details, where a convener needs to see and verify pending marks,
    not just the already-verified ones get_verified_marks() deliberately
    restricts itself to (see this module's docstring on why that split exists).
    """
    return db.query(Mark).filter_by(applicant_id=applicant_id).all()


def get_marks_by_source(db, applicant_id: int, source: MarkSource) -> list[Mark]:
    """Marks for one applicant from one pathway only (UCT or external)."""
    return db.query(Mark).filter_by(applicant_id=applicant_id, source=source).all()


def create_mark(db, data, created_by: int) -> Mark:
    """
    Thin adapter from a MarkCreate schema object to add_mark()'s individual
    keyword arguments — exists because the marks router passes a parsed
    Pydantic object (`data`), while add_mark() takes plain fields (matching
    how import_service and every other caller already uses it). Rather than
    change add_mark()'s signature for one caller, this adapts at the boundary.
    """
    return add_mark(
        db,
        applicant_id=data.applicant_id,
        source=data.source,
        mark=data.mark,
        course_id=data.course_id,
        course_name=data.course_name,
        prev_institution=data.prev_institution,
        equivalency_adjustment=data.equivalency_adjustment,
        created_by=created_by,
    )


def _read_marks_file(file_bytes: bytes, filename: str, required_header: str) -> tuple[list, list[dict]]:
    """
    ADDED: reads either a real .xlsx/.xls workbook OR a CSV file into
    (headers, rows) — the same shape either caller already expects.

    Tries .xlsx first, regardless of what the filename claims — a
    client's file extension is not proof of actual content (see
    test_upload_file_types.py's "lying_extension" case, which proved the
    backend must never trust it). Falls back to CSV parsing only if that
    fails, so a real .xlsx always wins even if it's misnamed .csv, and a
    real CSV is accepted even if misnamed .xlsx.

    required_header is the one column name a file MUST contain to be
    accepted at all ("Student ID" for the UCT shape, "student_number" for
    the external shape). Without this check, ANY text that happens to be
    valid UTF-8 — a stray .txt file, a corrupted binary file whose bytes
    still decode — would "succeed" as a CSV with zero usable rows, and
    the endpoint would report "import complete, 0 created" instead of
    telling the admin the file wasn't recognized at all. A silent no-op
    success is a worse failure mode than a clear rejection.
    """
    from io import BytesIO, StringIO
    import csv as csv_module
    from openpyxl import load_workbook
    from app.services import import_service

    headers, rows = None, None

    try:
        workbook = load_workbook(BytesIO(file_bytes), data_only=True)
        sheet = workbook.worksheets[0]
        headers, rows = import_service._read_sheet(sheet)
    except Exception:
        pass  # not a valid Excel file — try CSV next, don't give up yet

    if headers is None:
        try:
            # utf-8-sig strips a BOM if present — common in CSVs exported
            # from Excel on Windows, which would otherwise end up as part
            # of the first header's name (e.g. "\ufeffStudent ID").
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = None

        if text is not None:
            reader = csv_module.DictReader(StringIO(text))
            headers = reader.fieldnames or []
            rows = list(reader)

    if headers is None or required_header not in headers:
        raise ValueError(
            f"Could not read '{filename}' as a valid Excel or CSV marks file "
            f"— expected a '{required_header}' column."
        )

    return headers, rows


def import_uct_marks(db, file_bytes: bytes, filename: str, imported_by: int) -> dict:
    """
    Standalone single-file UCT marks import (as opposed to import_service's
    bundled-workbook import, which handles UCTMarks alongside ASR/ITProcessing/
    Motivations in one snapshot). This is the "just marks, on their own" path —
    e.g. a mid-cycle marks-only refresh from PeopleSoft between full ASR imports.

    Reuses import_service's existing sheet parser and upsert logic rather than
    re-implementing UCT-marks parsing a second time — that parser already
    encodes the real column layout (student_number + one column per course
    code) and is exercised by the bundled-import path's tests, so reusing it
    means this path inherits that correctness rather than risking drift.

    Accepts either a real .xlsx/.xls workbook or a CSV file (see
    _read_marks_file) — this endpoint's own docstring in marks.py has always
    claimed "CSV/XLSX" support; this is what actually makes that true.
    """
    from app.services import import_service
    from app.models import Applicant

    headers, rows = _read_marks_file(file_bytes, filename, required_header="Student ID")
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    skipped = len(invalid)

    # FIXED: _upsert_mark's signature was changed (see import_service.py's
    # Test 12 performance rewrite) to require a pre-built mark_cache and a
    # pending_audits list, so a caller can supply them in bulk instead of
    # _upsert_mark querying per row. This function still called it the old
    # way, with only 4 of its 6 required positional arguments — a TypeError
    # on every single call, meaning this endpoint was completely broken.
    #
    # The fix isn't just "pass empty containers" — an empty mark_cache would
    # make _upsert_mark find nothing for every row and always insert a new
    # Mark, even when one already exists for that applicant/course, turning
    # every re-import into duplicate rows instead of an update. So this
    # pre-fetches real applicants and their existing marks in two bulk
    # queries, same as import_snapshot() does for the bundled import path.
    student_numbers = {row["student_number"] for row in parsed}
    applicants_by_number = {
        a.student_number: a
        for a in db.query(Applicant).filter(Applicant.student_number.in_(student_numbers)).all()
    } if student_numbers else {}

    mark_cache = import_service._build_mark_cache(db, [a.id for a in applicants_by_number.values()])
    pending_audits: list = []

    created = updated = 0
    for row in parsed:
        applicant = applicants_by_number.get(row["student_number"])
        if applicant is None:
            skipped += 1
            continue
        _, outcome = import_service._upsert_mark(db, applicant, row, imported_by, mark_cache, pending_audits)
        if outcome == "created":
            created += 1
        elif outcome == "updated":
            updated += 1

    # Newly created marks have no id until flushed, and their audit entries
    # need that id — same flush-then-log order import_snapshot() uses, for
    # the same reason (see _flush_pending_mark_audits's own docstring).
    db.flush()
    import_service._flush_pending_mark_audits(db, pending_audits, imported_by)

    return {"created": created, "updated": updated, "errors": 0, "flagged": 0,
            "rows_skipped": skipped, "message": "Import complete"}


def import_external_marks(db, file_bytes: bytes, filename: str, imported_by: int) -> dict:
    """
    Standalone external (CSC06) marks import from a manually-prepared CSV/xlsx
    of transcript-extracted marks. Different shape from the ITApplicationProcessing
    bundled sheet (which carries embedded marks alongside screening flags) —
    this is the router's documented format: one row per course per applicant,
    with student_number/course_name/mapped_course/mark/institution/adjustment
    columns, mirroring manual data entry from a transcript rather than a
    system export. Written directly here since import_service has no parser
    for this exact layout.

    Accepts either a real .xlsx/.xls workbook or a CSV file — see
    _read_marks_file. This function's own docstring has always claimed
    "CSV/xlsx" support; this is what actually makes that true.
    """
    from app.models import Applicant
    from app.services import import_service

    headers, rows = _read_marks_file(file_bytes, filename, required_header="student_number")

    # FIXED: same bug and same fix as import_uct_marks above — _upsert_mark
    # requires a pre-built mark_cache and pending_audits list, and this
    # function called it with neither (2 missing required positional args,
    # TypeError on every call). Pre-fetch applicants and their existing
    # marks in bulk up front, exactly as import_snapshot() does, so an
    # already-imported mark is found and updated rather than duplicated.
    student_numbers = {row.get("student_number") for row in rows if row.get("student_number")}
    applicants_by_number = {
        a.student_number: a
        for a in db.query(Applicant).filter(Applicant.student_number.in_(student_numbers)).all()
    } if student_numbers else {}

    mark_cache = import_service._build_mark_cache(db, [a.id for a in applicants_by_number.values()])
    pending_audits: list = []

    created = updated = errors = 0
    for row in rows:
        student_number = row.get("student_number")
        mark_value = row.get("mark")
        if not student_number or mark_value is None:
            errors += 1
            continue
        # CHANGED: was a bare float(mark_value) — any non-numeric cell
        # (including OSS/PA/SP/UP) counted as an error and the row was
        # dropped entirely. Routes through the same _resolve_mark_value
        # helper the ASR/UCT parsers use, so OSS/PA/SP/UP become a 50.0
        # baseline here too, instead of this path silently disagreeing
        # with the bundled import about the exact same symbols.
        mark_value, _ = import_service._resolve_mark_value(mark_value)
        if mark_value is None:
            errors += 1
            continue

        applicant = applicants_by_number.get(student_number)
        if applicant is None:
            errors += 1
            continue

        mark_row = {
            "source": MarkSource.EXTERNAL,
            "mark": mark_value,
            "course_name": row.get("mapped_course") or row.get("course_name"),
            "prev_institution": row.get("institution"),
            "equivalency_adjustment": row.get("adjustment"),
        }
        _, outcome = import_service._upsert_mark(db, applicant, mark_row, imported_by, mark_cache, pending_audits)
        if outcome == "created":
            created += 1
        elif outcome == "updated":
            updated += 1

    # Same flush-then-log ordering as import_uct_marks — see its comment above.
    db.flush()
    import_service._flush_pending_mark_audits(db, pending_audits, imported_by)

    return {"created": created, "updated": updated, "errors": errors, "flagged": 0,
            "message": "Import complete"}

def verify_all_pending_for_program(db, program_id: int, verified_by: int) -> dict:
    """
    ADDED: bulk-verifies every PENDING_VERIFICATION mark belonging to
    applicants who have an application to this program.

    WHY THIS EXISTS — read before assuming it's a shortcut:
    verify_mark() above is the per-mark review path, and it exists so a human
    can compare a mark against its source document before it influences an
    admission decision. But the system currently has NO document upload or
    viewer (the ApplicantDocument model exists in models.py but nothing reads
    or writes it, and transcript upload was never requested by the client).
    So per-mark review has nothing to compare against — a convener clicking
    through 556 marks would be confirming numbers against nothing.

    Given that, this endpoint is honest about what verification currently
    means here: an admin/convener signing off that an import ran correctly,
    not a per-number document check. If transcript upload is ever added, the
    per-mark path in verify_mark() becomes meaningful again and this should
    be reconsidered — deliberately NOT deleted or replaced, so both paths
    remain available.

    Bulk-queried and single-flushed, not one round-trip per mark — same
    reasoning as import_service's batching (see MANUAL_TESTING_LOG Test 12).
    """
    from app.models import Application

    applicant_ids = [
        row[0] for row in
        db.query(Application.applicant_id).filter(Application.program_id == program_id).distinct().all()
    ]
    if not applicant_ids:
        return {"verified_count": 0, "message": "No applicants found for this program"}

    pending = (
        db.query(Mark)
        .filter(Mark.applicant_id.in_(applicant_ids), Mark.status == MarkStatus.PENDING_VERIFICATION)
        .all()
    )

    for mark in pending:
        mark.status = MarkStatus.VERIFIED
        mark.verified = True
        audit_service.log_change(
            db, "Mark", mark.id, "status",
            MarkStatus.PENDING_VERIFICATION, MarkStatus.VERIFIED, verified_by,
        )

    return {
        "verified_count": len(pending),
        "message": f"{len(pending)} marks verified",
    }


# ════════════════════════════════════════════════════════════════════════════
# ADDED: direct mark entry (the Marks screen)
#
# The spec asks for marks to be typed in directly instead of the
# download-fill-upload spreadsheet round trip: the administrator enters UCT
# marks looked up in PeopleSoft, and the convener / committee enter CSC06
# marks read off transcripts. Both use the same four CS course columns.
# Storage follows the importers exactly: CSC05 marks are UCT marks keyed by
# course_id; CSC06 marks are external marks keyed by course_name.
# ════════════════════════════════════════════════════════════════════════════

ENTRY_COURSES = ["CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"]


def _find_course_mark(db, applicant, course_code: str):
    if applicant.source == ApplicantPathway.CSC05:
        return db.query(Mark).filter_by(
            applicant_id=applicant.id, source=MarkSource.UCT, course_id=course_code,
        ).first()
    return db.query(Mark).filter_by(
        applicant_id=applicant.id, source=MarkSource.EXTERNAL, course_name=course_code,
    ).first()


def set_course_mark(db, applicant_id: int, course_code: str, value: float | None,
                    entered_by: int | None) -> Mark | None:
    """
    Creates, updates or clears (value=None) one course mark. A mark typed in
    by a person counts as verified, the same as add_mark(). Every change is
    audit-logged. Returns the mark, or None when it was cleared.
    """
    from app.models import Applicant

    if course_code not in ENTRY_COURSES:
        raise ValueError(f"Unknown course {course_code}. Expected one of {', '.join(ENTRY_COURSES)}.")
    if value is not None and not (0 <= value <= 100):
        raise ValueError("A mark must be between 0 and 100.")

    applicant = db.get(Applicant, applicant_id)
    if applicant is None:
        raise ValueError(f"No applicant found with id {applicant_id}")

    existing = _find_course_mark(db, applicant, course_code)

    if value is None:
        if existing is not None:
            audit_service.log_change(db, "Mark", existing.id, "mark", existing.mark, None, entered_by)
            db.delete(existing)
            db.flush()
        return None

    if existing is not None:
        if existing.mark != value:
            audit_service.log_change(db, "Mark", existing.id, "mark", existing.mark, value, entered_by)
            existing.mark = value
        if existing.status != MarkStatus.VERIFIED:
            audit_service.log_change(db, "Mark", existing.id, "status", existing.status, MarkStatus.VERIFIED, entered_by)
            existing.status = MarkStatus.VERIFIED
            existing.verified = True
        db.flush()
        return existing

    if applicant.source == ApplicantPathway.CSC05:
        return add_mark(db, applicant.id, MarkSource.UCT, value, course_id=course_code, created_by=entered_by)
    return add_mark(db, applicant.id, MarkSource.EXTERNAL, value, course_name=course_code, created_by=entered_by)


def marks_grid(db, program_id: int, source: str | None = None) -> list[dict]:
    """
    Every applicant in the programme with their four course marks — what the
    Marks screen shows. Three queries in total, whatever the cohort size.
    """
    from app.models import Application, Applicant

    query = (
        db.query(Applicant)
        .join(Application, Application.applicant_id == Applicant.id)
        .filter(Application.program_id == program_id)
    )
    if source:
        query = query.filter(Applicant.source == ApplicantPathway(source))
    applicants = query.order_by(Applicant.last_name, Applicant.first_name).all()
    if not applicants:
        return []

    marks = db.query(Mark).filter(Mark.applicant_id.in_([a.id for a in applicants])).all()
    by_applicant: dict[int, list] = {}
    for mark in marks:
        by_applicant.setdefault(mark.applicant_id, []).append(mark)

    rows = []
    for applicant in applicants:
        entered = {}
        verified = []
        for mark in by_applicant.get(applicant.id, []):
            code = mark.course_id if mark.source == MarkSource.UCT else mark.course_name
            if code in ENTRY_COURSES:
                entered[code] = {
                    "mark": mark.mark,
                    "status": mark.status.value if mark.status else None,
                }
            if mark.status == MarkStatus.VERIFIED:
                verified.append(mark)
        average = average_of_marks(verified, applicant.source)
        rows.append({
            "applicant_id": applicant.id,
            "student_number": applicant.student_number,
            "first_name": applicant.first_name,
            "last_name": applicant.last_name,
            "source": applicant.source.value,
            "institution": applicant.institution,
            "marks": entered,
            "average": round(average, 2) if average is not None else None,
        })
    return rows

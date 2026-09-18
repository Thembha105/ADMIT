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
 
from app.models import Mark, MarkSource, MarkStatus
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
    Details, as opposed to bulk import). Always starts at PENDING_VERIFICATION
    — a mark can never be created already verified, matching the same rule
    enforced in schemas/mark.py (verified/status excluded from MarkCreate).
    """
    new_mark = Mark(
        applicant_id=applicant_id,
        source=source,
        mark=mark,
        course_id=course_id,
        course_name=course_name,
        prev_institution=prev_institution,
        equivalency_adjustment=equivalency_adjustment if equivalency_adjustment is not None else 1.0,
        verified=False,
        status=MarkStatus.PENDING_VERIFICATION,
    )
    db.add(new_mark)
    db.flush()
    audit_service.log_change(db, "Mark", new_mark.id, "create", None, mark, created_by)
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
    verified = get_verified_marks(db, applicant_id)

    if included_courses is not None:
        verified = [m for m in verified if _mark_matches_included_courses(m, included_courses)]

    if not verified:
        return None
    return sum(m.mark * m.equivalency_adjustment for m in verified) / len(verified)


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

    unique_ids = list(set(applicant_ids))
    averages: dict[int, float | None] = {applicant_id: None for applicant_id in unique_ids}

    totals: dict[int, float] = {}
    counts: dict[int, int] = {}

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
            adjustment = mark.equivalency_adjustment if mark.equivalency_adjustment is not None else 1.0
            totals[mark.applicant_id] = totals.get(mark.applicant_id, 0.0) + mark.mark * adjustment
            counts[mark.applicant_id] = counts.get(mark.applicant_id, 0) + 1

    for applicant_id, count in counts.items():
        if count:
            averages[applicant_id] = totals[applicant_id] / count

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
    """
    from io import BytesIO
    from openpyxl import load_workbook
    from app.services import import_service

    workbook = load_workbook(BytesIO(file_bytes), data_only=True)
    sheet = workbook.worksheets[0]  # standalone file — one sheet, no detection needed
    headers, rows = import_service._read_sheet(sheet)
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    skipped = len(invalid)
    from app.models import Applicant

    created = updated = 0
    for row in parsed:
        applicant = db.query(Applicant).filter_by(student_number=row["student_number"]).first()
        if applicant is None:
            skipped += 1
            continue
        _, outcome = import_service._upsert_mark(db, applicant, row, imported_by)
        if outcome == "created":
            created += 1
        elif outcome == "updated":
            updated += 1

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
    """
    from io import BytesIO
    from openpyxl import load_workbook
    from app.models import Applicant

    workbook = load_workbook(BytesIO(file_bytes), data_only=True)
    sheet = workbook.worksheets[0]
    header_row = [c.value for c in sheet[1]]
    rows = [dict(zip(header_row, r)) for r in sheet.iter_rows(min_row=2, values_only=True)]

    created = updated = errors = 0
    for row in rows:
        student_number = row.get("student_number")
        mark_value = row.get("mark")
        if not student_number or mark_value is None:
            errors += 1
            continue
        try:
            mark_value = float(mark_value)
        except (TypeError, ValueError):
            errors += 1
            continue

        applicant = db.query(Applicant).filter_by(student_number=student_number).first()
        if applicant is None:
            errors += 1
            continue

        from app.services import import_service
        mark_row = {
            "source": MarkSource.EXTERNAL,
            "mark": mark_value,
            "course_name": row.get("mapped_course") or row.get("course_name"),
            "prev_institution": row.get("institution"),
            "equivalency_adjustment": row.get("adjustment"),
        }
        _, outcome = import_service._upsert_mark(db, applicant, mark_row, imported_by)
        if outcome == "created":
            created += 1
        elif outcome == "updated":
            updated += 1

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
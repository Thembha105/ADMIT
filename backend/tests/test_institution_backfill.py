"""
tests/test_institution_backfill.py

Tests for Applicant.institution being backfilled from a mark's
prev_institution — the fix for external applicants showing NULL
institution even when their marks correctly carried one.

Root cause: Applicant.institution and Mark.prev_institution are two
different fields. Only the bundled ITApplicationProcessing import path
ever set the former (via a separate screening-field sync, nothing to do
with mark-writing at all). Every other way a mark reaches the system —
mark_service.add_mark (manual entry) and the standalone
import_external_marks endpoint — wrote prev_institution onto the Mark
row and left Applicant.institution untouched forever.

Covers both of the fixed write paths, plus the safety rule that makes
the fix defensible: an already-recorded institution must never be
silently overwritten by a later mark's prev_institution value.
"""

from io import BytesIO

import pytest
from openpyxl import Workbook

from app.models import ApplicantPathway, MarkSource, AuditLog
from app.services import mark_service


# ══════════════════════════════════════════════════════════════════
# mark_service.add_mark — manual single-mark entry
# ══════════════════════════════════════════════════════════════════

def test_add_mark_backfills_blank_institution(db, admin_user, make_applicant):
    applicant = make_applicant("BACKFILL001", source=ApplicantPathway.CSC06)
    assert applicant.institution is None

    mark_service.add_mark(
        db, applicant_id=applicant.id, source=MarkSource.EXTERNAL, mark=82.0,
        course_name="Calculus I", prev_institution="University of Nairobi",
        equivalency_adjustment=1.0, created_by=admin_user.id,
    )

    assert applicant.institution == "University of Nairobi"


def test_add_mark_does_not_overwrite_existing_institution(db, admin_user, make_applicant):
    """
    The rule that makes this fix safe: a mark's prev_institution only
    fills a BLANK institution — it must never silently override one the
    applicant already has (e.g. from a typo on a later manual entry, or a
    different institution tied to one specific transferred course).
    """
    applicant = make_applicant("BACKFILL002", source=ApplicantPathway.CSC06,
                                institution="Original University")

    mark_service.add_mark(
        db, applicant_id=applicant.id, source=MarkSource.EXTERNAL, mark=70.0,
        course_name="Physics I", prev_institution="Different University",
        equivalency_adjustment=1.0, created_by=admin_user.id,
    )

    assert applicant.institution == "Original University"  # unchanged


def test_add_mark_with_no_prev_institution_leaves_institution_untouched(db, admin_user, make_applicant):
    """A UCT mark (no prev_institution at all) must not touch institution."""
    applicant = make_applicant("BACKFILL003", source=ApplicantPathway.CSC05)

    mark_service.add_mark(
        db, applicant_id=applicant.id, source=MarkSource.UCT, mark=72.0,
        course_id="CSC2001F", created_by=admin_user.id,
    )

    assert applicant.institution is None


def test_add_mark_backfill_is_recorded_in_audit_log(db, admin_user, make_applicant):
    applicant = make_applicant("BACKFILL004", source=ApplicantPathway.CSC06)

    mark_service.add_mark(
        db, applicant_id=applicant.id, source=MarkSource.EXTERNAL, mark=75.0,
        course_name="Chemistry I", prev_institution="University of Lagos",
        equivalency_adjustment=1.0, created_by=admin_user.id,
    )

    logs = db.query(AuditLog).filter_by(
        table_name="Applicant", record_id=applicant.id, field_changed="institution",
    ).all()
    assert len(logs) == 1
    assert logs[0].old_value is None
    assert logs[0].new_value == "University of Lagos"
    assert logs[0].user_id == admin_user.id


# ══════════════════════════════════════════════════════════════════
# mark_service.import_external_marks — the standalone bulk endpoint
# ══════════════════════════════════════════════════════════════════

def _external_workbook(rows: list[tuple]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["student_number", "course_name", "mapped_course", "mark", "institution", "adjustment"])
    for row in rows:
        ws.append(list(row))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_external_marks_backfills_blank_institution(db, admin_user, make_applicant):
    """
    The specific regression this file exists to prevent: an external
    applicant whose marks came in through this endpoint used to show
    NULL institution forever, even though Mark.prev_institution was
    correctly populated the whole time.
    """
    applicant = make_applicant("BACKFILL005", source=ApplicantPathway.CSC06)
    assert applicant.institution is None

    file_bytes = _external_workbook([
        ("BACKFILL005", "Linear Algebra", "CSC2001F", 78, "University of Ghana", 0.95),
    ])
    mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert applicant.institution == "University of Ghana"


def test_import_external_marks_does_not_overwrite_existing_institution(db, admin_user, make_applicant):
    applicant = make_applicant("BACKFILL006", source=ApplicantPathway.CSC06,
                                institution="Already Recorded University")

    file_bytes = _external_workbook([
        ("BACKFILL006", "Linear Algebra", "CSC2001F", 78, "Some Other University", 1.0),
    ])
    mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert applicant.institution == "Already Recorded University"


def test_import_external_marks_second_row_backfills_if_first_had_no_institution(db, admin_user, make_applicant):
    """
    A student with multiple external courses — the first row happens to
    have no institution value, the second does. Institution should still
    end up filled in from whichever row actually carried it.
    """
    applicant = make_applicant("BACKFILL007", source=ApplicantPathway.CSC06)

    file_bytes = _external_workbook([
        ("BACKFILL007", "Course One", "CSC2001F", 70, "", 1.0),  # blank institution
        ("BACKFILL007", "Course Two", "CSC2002S", 75, "University of Accra", 1.0),
    ])
    mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert applicant.institution == "University of Accra"


# ══════════════════════════════════════════════════════════════════
# The bundled ITApplicationProcessing path — confirms it still works
# correctly (it always did, via a separate mechanism), and that the new
# backfill logic in _upsert_mark doesn't double-apply or conflict with it.
# ══════════════════════════════════════════════════════════════════

def test_bundled_it_processing_import_still_sets_institution(db, admin_user, program):
    from openpyxl import Workbook as WB
    from app.services import import_service
    from app.models import Applicant

    wb = WB()
    asr_sheet = wb.active
    asr_sheet.title = "ASR"
    asr_sheet.append(["Application Number", "Campus Id", "Academic Program Code",
                       "Program Action", "First Name", "Last Name", "Email Address", "Academic Plan 1"])
    asr_sheet.append([1, "BACKFILL008", "CSC3003S", "APP", "Test", "Bundled", "t@example.com", "SH001CSC06"])

    it_sheet = wb.create_sheet("ITApplicationProcessing")
    it_sheet.append(["Student ID", "HasMinViableMarks", "CorrectPrevDegree", "DegreeCompleted",
                      "Prev University+Degree", "CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"])
    it_sheet.append(["BACKFILL008", "Y", "Y", "Y", "University of Ghana", 78, None, None, None])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    from openpyxl import load_workbook
    workbook = load_workbook(buf, data_only=True)

    import_service.import_snapshot(
        db=db, files=[("test.xlsx", workbook)], program_id=program.id, imported_by=admin_user.id,
    )

    applicant = db.query(Applicant).filter_by(student_number="BACKFILL008").first()
    assert applicant.institution == "University of Ghana"

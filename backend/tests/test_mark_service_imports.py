"""
tests/test_mark_service_imports.py

Tests for mark_service.import_uct_marks() and import_external_marks() —
the standalone single-file marks-only import paths (as opposed to
import_service.import_snapshot()'s bundled ASR+marks import).

Why this file exists: both functions called import_service._upsert_mark()
with only 4 of its 6 required positional arguments (missing mark_cache and
pending_audits, added during the Test 12 performance rewrite) — a TypeError
on every single call. Neither function had ANY test coverage before this
file, which is exactly how a completely broken endpoint went unnoticed —
same gap class as applicant_service.get_applicant() (Test 19) and
audit_service.get_user_activity_summary().

Real .xlsx files are built in memory with openpyxl, matching the exact
column layouts these functions and their routers' docstrings expect —
these are integration-style tests (the full openpyxl round-trip, not just
the parsers), since the bug that broke these functions specifically was in
plumbing (unpassed arguments) that a pure-parser unit test would not catch.
"""

from io import BytesIO

import pytest
from openpyxl import Workbook

from app.models import Applicant, ApplicantPathway, Mark, AuditLog
from app.services import mark_service


def _uct_workbook(rows: list[tuple]) -> bytes:
    """rows: list of (student_id, csc2001f, csc2002s, csc3002f, csc3003s)."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Student ID", "CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"])
    for row in rows:
        ws.append(list(row))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _external_workbook(rows: list[tuple]) -> bytes:
    """rows: list of (student_number, course_name, mapped_course, mark, institution, adjustment)."""
    wb = Workbook()
    ws = wb.active
    ws.append(["student_number", "course_name", "mapped_course", "mark", "institution", "adjustment"])
    for row in rows:
        ws.append(list(row))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ══════════════════════════════════════════════════════════════════
# import_uct_marks
# ══════════════════════════════════════════════════════════════════

def test_import_uct_marks_creates_new_marks(db, admin_user, make_applicant):
    """
    The specific regression this file exists to prevent: this call used to
    raise TypeError before doing anything at all.
    """
    applicant = make_applicant("UCTIMP001", source=ApplicantPathway.CSC05)
    file_bytes = _uct_workbook([("UCTIMP001", 72, 68, None, None)])

    result = mark_service.import_uct_marks(db, file_bytes, "marks.xlsx", admin_user.id)

    assert result["created"] == 2
    assert result["updated"] == 0
    assert result["rows_skipped"] == 0

    marks = db.query(Mark).filter_by(applicant_id=applicant.id).all()
    assert len(marks) == 2
    assert {m.course_id for m in marks} == {"CSC2001F", "CSC2002S"}


def test_import_uct_marks_updates_in_place_not_duplicates(db, admin_user, make_applicant):
    """
    The specific failure mode a naive fix (passing empty containers instead
    of a real pre-fetched cache) would still have: every re-import would
    insert a new row instead of updating the existing one, since
    _upsert_mark would never find what's already in the database.
    """
    applicant = make_applicant("UCTIMP002", source=ApplicantPathway.CSC05)

    mark_service.import_uct_marks(
        db, _uct_workbook([("UCTIMP002", 72, None, None, None)]), "v1.xlsx", admin_user.id,
    )
    result2 = mark_service.import_uct_marks(
        db, _uct_workbook([("UCTIMP002", 90, None, None, None)]), "v2.xlsx", admin_user.id,
    )

    assert result2["created"] == 0
    assert result2["updated"] == 1

    marks = db.query(Mark).filter_by(applicant_id=applicant.id).all()
    assert len(marks) == 1  # not 2 — must not have duplicated
    assert marks[0].mark == 90.0


def test_import_uct_marks_skips_unknown_student_number(db, admin_user, make_applicant):
    make_applicant("UCTIMP003", source=ApplicantPathway.CSC05)
    file_bytes = _uct_workbook([("NOBODY999", 55, None, None, None)])

    result = mark_service.import_uct_marks(db, file_bytes, "marks.xlsx", admin_user.id)

    assert result["created"] == 0
    assert result["rows_skipped"] == 1


def test_import_uct_marks_non_numeric_mark_is_skipped_not_crashed(db, admin_user, make_applicant):
    make_applicant("UCTIMP004", source=ApplicantPathway.CSC05)
    file_bytes = _uct_workbook([("UCTIMP004", "47F", 60, None, None)])  # "47F" — real-data grade suffix

    result = mark_service.import_uct_marks(db, file_bytes, "marks.xlsx", admin_user.id)

    assert result["created"] == 1  # CSC2002S (60) still comes through
    assert result["rows_skipped"] == 1  # CSC2001F ("47F") flagged, not crashed


def test_import_uct_marks_writes_audit_entries(db, admin_user, make_applicant):
    """
    Pins the other half of the fix: pending_audits must actually be flushed
    and logged, not just silently dropped by passing an empty list that's
    never read again.
    """
    applicant = make_applicant("UCTIMP005", source=ApplicantPathway.CSC05)
    file_bytes = _uct_workbook([("UCTIMP005", 72, None, None, None)])

    mark_service.import_uct_marks(db, file_bytes, "marks.xlsx", admin_user.id)

    logs = db.query(AuditLog).filter_by(table_name="Mark").all()
    assert len(logs) == 1
    assert logs[0].new_value == "72.0"
    assert logs[0].user_id == admin_user.id


# ══════════════════════════════════════════════════════════════════
# import_external_marks
# ══════════════════════════════════════════════════════════════════

def test_import_external_marks_creates_new_mark(db, admin_user, make_applicant):
    applicant = make_applicant("EXTIMP001", source=ApplicantPathway.CSC06)
    file_bytes = _external_workbook([
        ("EXTIMP001", "Linear Algebra", "CSC2001F", 78, "University of Ghana", 0.95),
    ])

    result = mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert result["created"] == 1
    assert result["updated"] == 0
    assert result["errors"] == 0

    marks = db.query(Mark).filter_by(applicant_id=applicant.id).all()
    assert len(marks) == 1
    assert marks[0].course_name == "CSC2001F"  # mapped_course preferred over course_name
    assert marks[0].mark == 78.0
    assert marks[0].equivalency_adjustment == 0.95
    assert marks[0].prev_institution == "University of Ghana"


def test_import_external_marks_updates_in_place_not_duplicates(db, admin_user, make_applicant):
    applicant = make_applicant("EXTIMP002", source=ApplicantPathway.CSC06)

    mark_service.import_external_marks(
        db,
        _external_workbook([("EXTIMP002", "Linear Algebra", "CSC2001F", 78, "Uni Ghana", 0.95)]),
        "v1.xlsx", admin_user.id,
    )
    result2 = mark_service.import_external_marks(
        db,
        _external_workbook([("EXTIMP002", "Linear Algebra", "CSC2001F", 85, "Uni Ghana", 0.90)]),
        "v2.xlsx", admin_user.id,
    )

    assert result2["created"] == 0
    assert result2["updated"] == 1

    marks = db.query(Mark).filter_by(applicant_id=applicant.id).all()
    assert len(marks) == 1  # not 2
    assert marks[0].mark == 85.0
    assert marks[0].equivalency_adjustment == 0.90


def test_import_external_marks_missing_mark_value_is_an_error(db, admin_user, make_applicant):
    make_applicant("EXTIMP003", source=ApplicantPathway.CSC06)
    file_bytes = _external_workbook([
        ("EXTIMP003", "No Mark Course", None, None, "Somewhere", 1.0),
    ])

    result = mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert result["created"] == 0
    assert result["errors"] == 1


def test_import_external_marks_unknown_applicant_is_an_error_not_crash(db, admin_user):
    file_bytes = _external_workbook([
        ("NOBODY999", "Some Course", "CSC2002S", 60, "Somewhere", 1.0),
    ])

    result = mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert result["created"] == 0
    assert result["errors"] == 1

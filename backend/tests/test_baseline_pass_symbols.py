"""
tests/test_baseline_pass_symbols.py

Tests for the OSS/PA/SP/UP -> baseline 50 rule (team decision), and for
the class symbols ("1"/"2+"/"2-"/"3") deliberately being excluded from
that rule — a "1" means First Class (75-100%), not a literal 1% mark, so
folding it into the same baseline would misclassify a strong pass as a
near-failure.

Covers all three places the rule needs to apply consistently:
  - import_service._parse_uct_marks_sheet (bundled ASR import, UCT/CSC05)
  - import_service._parse_it_processing_sheet (bundled ASR import, CSC06)
  - mark_service.import_external_marks (standalone external-marks endpoint)

Plus direct unit tests on the shared _resolve_mark_value() helper itself,
since it's the one place this logic actually lives — the three call
sites above just route through it.
"""

from io import BytesIO

import pytest
from openpyxl import Workbook

from app.services import import_service, mark_service


# ══════════════════════════════════════════════════════════════════
# _resolve_mark_value — the shared helper, tested directly
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("symbol", ["OSS", "PA", "SP", "UP"])
def test_resolve_mark_value_baselines_pass_symbols_to_50(symbol):
    value, was_baseline = import_service._resolve_mark_value(symbol)
    assert value == 50.0
    assert was_baseline is True


@pytest.mark.parametrize("symbol", ["oss", "pa", "sp", "up", " OSS ", "Pa"])
def test_resolve_mark_value_baseline_is_case_and_whitespace_insensitive(symbol):
    value, was_baseline = import_service._resolve_mark_value(symbol)
    assert value == 50.0
    assert was_baseline is True


@pytest.mark.parametrize("symbol", ["1", "3"])
def test_resolve_mark_value_class_symbols_that_look_like_digits_are_STILL_UNRESOLVED(symbol):
    """
    KNOWN, STILL-OPEN ISSUE — not fixed by this file, documented honestly
    rather than asserted away. "1" (First Class, 75-100%) and "3" (Third
    Class, 50-59%) are plain digit strings, so the pre-existing isdigit()
    check — unchanged by the baseline-50 feature this file otherwise
    tests — reads them as literal numeric marks: float("1") = 1.0,
    float("3") = 3.0. A First Class pass gets recorded as a 1% mark.
    This predates the baseline-50 work and is a SEPARATE decision still
    waiting on a team call (map to a representative percentage? baseline
    50 like the other symbols? something else?) — see the open question
    raised alongside this feature. This test exists so that decision, once
    made, has an obvious place to land — flip this assertion when it does.
    """
    value, was_baseline = import_service._resolve_mark_value(symbol)
    assert value == float(symbol)  # documents current behavior, not desired behavior
    assert was_baseline is False


@pytest.mark.parametrize("symbol", ["2+", "2-"])
def test_resolve_mark_value_does_not_baseline_non_digit_class_symbols(symbol):
    """
    "2+"/"2-" aren't digit-shaped, so unlike "1"/"3" above they already
    correctly fall through to flag-and-skip today — this part of the
    class-symbol question isn't open, only "1"/"3" are (see the test above).
    """
    value, was_baseline = import_service._resolve_mark_value(symbol)
    assert value is None
    assert was_baseline is False


@pytest.mark.parametrize("code", ["F", "FS", "SF", "DPR", "AB", "OS", "GIP", "EXA", "47F"])
def test_resolve_mark_value_still_flags_fail_and_admin_codes(code):
    """Fail codes and administrative codes stay flagged, not baselined — 50 isn't a defensible stand-in for a fail."""
    value, was_baseline = import_service._resolve_mark_value(code)
    assert value is None
    assert was_baseline is False


def test_resolve_mark_value_still_handles_real_numbers():
    assert import_service._resolve_mark_value("72") == (72.0, False)
    assert import_service._resolve_mark_value("72.5") == (72.5, False)
    assert import_service._resolve_mark_value(72) == (72.0, False)  # already numeric, not a string
    assert import_service._resolve_mark_value(72.5) == (72.5, False)


# ══════════════════════════════════════════════════════════════════
# _parse_uct_marks_sheet — the bundled ASR import, UCT/CSC05 path
# ══════════════════════════════════════════════════════════════════

def test_parse_uct_marks_sheet_baselines_pa_to_50():
    rows = [{"Student ID": "BASE001", "CSC2001F": "PA", "CSC2002S": None, "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(invalid) == 0  # not flagged as invalid anymore
    assert len(parsed) == 1
    assert parsed[0]["mark"] == 50.0
    assert parsed[0]["course_id"] == "CSC2001F"


def test_parse_uct_marks_sheet_baselines_all_four_symbols_same_row():
    rows = [{"Student ID": "BASE002", "CSC2001F": "OSS", "CSC2002S": "PA", "CSC3002F": "SP", "CSC3003S": "UP"}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(invalid) == 0
    assert len(parsed) == 4
    assert all(p["mark"] == 50.0 for p in parsed)


def test_parse_uct_marks_sheet_still_flags_non_digit_class_symbols():
    """
    Regression guard for "2+"/"2-" specifically — these are not
    digit-shaped, so they correctly stay flagged, not baselined. ("1"/"3"
    are excluded from this test — see the STILL_UNRESOLVED test above;
    they currently pass through as literal 1.0/3.0 marks, a separate,
    still-open decision, not something this baseline-50 change touches.)
    """
    rows = [{"Student ID": "BASE003", "CSC2001F": "2+", "CSC2002S": "2-", "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(parsed) == 0
    assert len(invalid) == 2


def test_parse_uct_marks_sheet_mixed_real_and_baseline_marks():
    """A student with some real percentages and one PA — only the PA gets baselined, the rest stay real."""
    rows = [{"Student ID": "BASE004", "CSC2001F": 72, "CSC2002S": "PA", "CSC3002F": 65, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(invalid) == 0
    marks_by_course = {p["course_id"]: p["mark"] for p in parsed}
    assert marks_by_course["CSC2001F"] == 72.0
    assert marks_by_course["CSC2002S"] == 50.0  # baselined
    assert marks_by_course["CSC3002F"] == 65.0


# ══════════════════════════════════════════════════════════════════
# _parse_it_processing_sheet — the bundled ASR import, CSC06/external path
# ══════════════════════════════════════════════════════════════════

def test_parse_it_processing_sheet_baselines_pass_symbols():
    rows = [{
        "Student ID": "BASE005", "HasMinViableMarks": "Y", "CorrectPrevDegree": "Y",
        "DegreeCompleted": "Y", "Prev University+Degree": "Test University",
        "CSC2001F": "UP", "CSC2002S": None, "CSC3002F": None, "CSC3003S": None,
    }]
    parsed, invalid = import_service._parse_it_processing_sheet(rows)

    assert len(invalid) == 0
    assert len(parsed[0]["marks"]) == 1
    assert parsed[0]["marks"][0]["mark"] == 50.0
    assert parsed[0]["marks"][0]["course_name"] == "CSC2001F"


def test_parse_it_processing_sheet_still_flags_non_digit_class_symbols():
    """Same "2+"/"2-" regression guard as the UCT-path test above — see its docstring."""
    rows = [{
        "Student ID": "BASE006", "HasMinViableMarks": "Y", "CorrectPrevDegree": "Y",
        "DegreeCompleted": "Y", "Prev University+Degree": "Test University",
        "CSC2001F": "2+", "CSC2002S": None, "CSC3002F": None, "CSC3003S": None,
    }]
    parsed, invalid = import_service._parse_it_processing_sheet(rows)

    assert len(parsed[0]["marks"]) == 0
    assert len(invalid) == 1


# ══════════════════════════════════════════════════════════════════
# mark_service.import_external_marks — the standalone endpoint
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


def test_import_external_marks_baselines_pass_symbols(db, admin_user, make_applicant):
    from app.models import Mark

    applicant = make_applicant("EXTBASE001", **{})
    file_bytes = _external_workbook([
        ("EXTBASE001", "Foreign Course", "CSC2001F", "PA", "Some University", 1.0),
    ])

    result = mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert result["created"] == 1
    assert result["errors"] == 0

    marks = db.query(Mark).filter_by(applicant_id=applicant.id).all()
    assert len(marks) == 1
    assert marks[0].mark == 50.0


def test_import_external_marks_still_errors_on_class_symbols(db, admin_user, make_applicant):
    """Regression guard: the standalone endpoint must agree with the bundled import — class symbols are still errors, not baselined."""
    make_applicant("EXTBASE002", **{})
    file_bytes = _external_workbook([
        ("EXTBASE002", "Foreign Course", "CSC2001F", "2+", "Some University", 1.0),
    ])

    result = mark_service.import_external_marks(db, file_bytes, "external.xlsx", admin_user.id)

    assert result["created"] == 0
    assert result["errors"] == 1

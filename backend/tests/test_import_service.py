"""
tests/test_import_service.py

Tests for import_service's PARSERS — the pure functions that turn raw
spreadsheet rows into clean dicts, before any database write happens.

Deliberately no database fixtures here: _parse_*_sheet functions take plain
row dicts and return plain row dicts. This keeps the tests fast and focused
on parsing logic specifically, separate from the database-touching import
functions (which would need db fixtures and are better tested via the
manual testing log against real files — see Tests 11, 12, 16 for why real
files matter more than synthetic ones for this particular area: three real
bugs were found by testing against actual ASR exports that no invented test
data would have surfaced).
"""

import pytest

from app.models import ApplicantPathway, MarkSource
from app.services import import_service


# ══════════════════════════════════════════════════════════════════
# _parse_asr_sheet
# ══════════════════════════════════════════════════════════════════

def test_parses_valid_asr_row():
    rows = [{
        "Campus Id": "TESTAPP001", "First Name": "Alice", "Last Name": "Smith",
        "Email Address": "alice@example.com", "Academic Plan 1": "SH001CSC05",
        "Program Action": "APP",
    }]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert len(invalid) == 0
    assert parsed[0]["student_number"] == "TESTAPP001"
    assert parsed[0]["source"] == ApplicantPathway.CSC05


def test_csc06_detected_from_academic_plan(): 
    rows = [{
        "Campus Id": "TESTAPP002", "First Name": "Bob", "Last Name": "Jones",
        "Email Address": None, "Academic Plan 1": "SH001CSC06", "Program Action": "APP",
    }]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert parsed[0]["source"] == ApplicantPathway.CSC06


def test_missing_academic_plan_is_flagged_not_defaulted():
    """
    CHANGED (deliberately): a blank Academic Plan used to silently default to
    CSC05. There's no way to know the pathway, so the row is now reported as
    invalid instead of guessed.
    """
    rows = [{
        "Campus Id": "TESTAPP003", "First Name": "Carol", "Last Name": "Lee",
        "Email Address": None, "Academic Plan 1": None, "Program Action": "APP",
    }]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert parsed == []
    assert len(invalid) == 1


def test_other_programmes_are_ignored_not_invalid():
    """
    ADDED: the ASR covers every postgraduate applicant in the faculty. Rows
    for other programmes are left out entirely and aren't counted as errors.
    """
    rows = [
        {"Campus Id": "CSAPP001", "First Name": "Ann", "Last Name": "Cs",
         "Email Address": None, "Academic Plan 1": "SH001CSC05", "Program Action": "APP"},
        {"Campus Id": "PHYAPP001", "First Name": "Ben", "Last Name": "Phy",
         "Email Address": None, "Academic Plan 1": "SH004PHY01", "Program Action": "APP"},
    ]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert [p["student_number"] for p in parsed] == ["CSAPP001"]
    assert invalid == []


def test_row_missing_required_field_is_flagged_not_crashed():
    rows = [{
        "Campus Id": "TESTAPP004", "First Name": None, "Last Name": "NoFirstName",
        "Email Address": None, "Academic Plan 1": "SH001CSC05", "Program Action": "APP",
    }]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert len(parsed) == 0
    assert len(invalid) == 1


def test_one_bad_row_does_not_block_the_rest_of_the_sheet():
    rows = [
        {"Campus Id": "TESTAPP005", "First Name": "Good", "Last Name": "Row",
         "Email Address": None, "Academic Plan 1": "SH001CSC05", "Program Action": "APP"},
        {"Campus Id": None, "First Name": "Bad", "Last Name": "Row",  # missing Campus Id
         "Email Address": None, "Academic Plan 1": "SH001CSC05", "Program Action": "APP"},
    ]
    parsed, invalid = import_service._parse_asr_sheet(rows)

    assert len(parsed) == 1
    assert len(invalid) == 1


# ══════════════════════════════════════════════════════════════════
# _parse_uct_marks_sheet
# ══════════════════════════════════════════════════════════════════

def test_parses_valid_uct_marks_row():
    rows = [{"Student ID": "TESTAPP006", "CSC2001F": 72, "CSC2002S": 68, "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(invalid) == 0
    assert len(parsed) == 2  # CSC2001F and CSC2002S only — blanks skipped
    marks = {m["course_id"]: m["mark"] for m in parsed}
    assert marks["CSC2001F"] == 72.0
    assert marks["CSC2002S"] == 68.0


def test_non_numeric_mark_is_flagged_not_crashed():
    """
    Real data includes grade-letter suffixes like "47F" (confirmed against
    the real December 2022 marks file — see MANUAL_TESTING_LOG.md Test 12).
    Must be flagged and skipped, not raise, and not silently coerced to a
    number.
    """
    rows = [{"Student ID": "TESTAPP007", "CSC2001F": "47F", "CSC2002S": 60, "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(invalid) == 1
    assert "47F" in invalid[0]
    assert len(parsed) == 1  # CSC2002S still comes through
    assert parsed[0]["course_id"] == "CSC2002S"


def test_blank_marks_are_skipped_not_treated_as_zero():
    """
    A blank cell means "no mark for this course yet", not a 0 — treating it
    as 0 would drag an applicant's average down for a course they simply
    haven't been marked on.
    """
    rows = [{"Student ID": "TESTAPP008", "CSC2001F": "", "CSC2002S": " ", "CSC3002F": None, "CSC3003S": 75}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(parsed) == 1
    assert parsed[0]["course_id"] == "CSC3003S"


def test_missing_student_id_is_flagged():
    rows = [{"Student ID": None, "CSC2001F": 70, "CSC2002S": None, "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert len(parsed) == 0
    assert len(invalid) == 1


def test_uct_marks_source_is_always_uct():
    rows = [{"Student ID": "TESTAPP009", "CSC2001F": 70, "CSC2002S": None, "CSC3002F": None, "CSC3003S": None}]
    parsed, invalid = import_service._parse_uct_marks_sheet(rows)

    assert parsed[0]["source"] == MarkSource.UCT


# ══════════════════════════════════════════════════════════════════
# _parse_it_processing_sheet
# ══════════════════════════════════════════════════════════════════

def test_parses_screening_flags_and_institution():
    """
    "Prev University+Degree" is the real column name confirmed against
    actual ASR export data — every sampled value was a plain institution
    name despite the misleading header (see MANUAL_TESTING_LOG.md's note on
    this — no degree title was ever mixed in).
    """
    rows = [{
        "Student ID": "TESTAPP010", "HasMinViableMarks": "Y", "CorrectPrevDegree": "Y",
        "DegreeCompleted": "N", "Prev University+Degree": "University of Ghana",
        "CSC2001F": None, "CSC2002S": None, "CSC3002F": None, "CSC3003S": None,
    }]
    parsed, invalid = import_service._parse_it_processing_sheet(rows)

    row = parsed[0]
    assert row["screening"]["has_min_viable_marks"] is True
    assert row["screening"]["correct_prev_degree"] is True
    assert row["screening"]["degree_completed"] is False
    assert row["screening"]["institution"] == "University of Ghana"


def test_blank_institution_becomes_none_not_empty_string():
    rows = [{
        "Student ID": "TESTAPP011", "HasMinViableMarks": "Y", "CorrectPrevDegree": "Y",
        "DegreeCompleted": "Y", "Prev University+Degree": "",
        "CSC2001F": None, "CSC2002S": None, "CSC3002F": None, "CSC3003S": None,
    }]
    parsed, invalid = import_service._parse_it_processing_sheet(rows)

    assert parsed[0]["screening"]["institution"] is None


def test_it_processing_marks_are_external_source():
    rows = [{
        "Student ID": "TESTAPP012", "HasMinViableMarks": "Y", "CorrectPrevDegree": "Y",
        "DegreeCompleted": "Y", "Prev University+Degree": "Some University",
        "CSC2001F": 80, "CSC2002S": None, "CSC3002F": None, "CSC3003S": None,
    }]
    parsed, invalid = import_service._parse_it_processing_sheet(rows)

    assert len(parsed[0]["marks"]) == 1
    assert parsed[0]["marks"][0]["source"] == MarkSource.EXTERNAL
    assert parsed[0]["marks"][0]["course_name"] == "CSC2001F"  # keyed on course_name, not course_id


# ══════════════════════════════════════════════════════════════════
# _to_bool
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("raw,expected", [
    ("Y", True), ("Yes", True), ("y", True), ("TRUE", True), ("1", True),
    ("N", False), ("No", False), ("anything-else", False),
    (None, None), ("", None), (" ", None),
])
def test_to_bool_handles_excel_yes_no_columns(raw, expected):
    """
    Excel screening columns are Y/N/blank, not real booleans — blank must
    mean "not recorded" (None), distinct from an explicit "N" (False).
    """
    assert import_service._to_bool(raw) is expected


# ══════════════════════════════════════════════════════════════════
# _parse_motivations_sheet
# ══════════════════════════════════════════════════════════════════

def test_parses_real_motivation_text():
    headers = ["UCT studentID", "Surname", "First name",
               "Motivation for acceptance into Computer Science Honours"]
    rows = [{
        "UCT studentID": "TESTAPP013", "Surname": "Smith", "First name": "Alice",
        "Motivation for acceptance into Computer Science Honours": "I want to study CS because...",
    }]
    parsed, invalid = import_service._parse_motivations_sheet(rows, headers)

    assert parsed[0]["student_number"] == "TESTAPP013"
    assert parsed[0]["motivation_text"] == "I want to study CS because..."


def test_blank_motivation_is_skipped_not_imported_as_empty():
    """
    The exact real-world case found in the October 2022 file (see
    MANUAL_TESTING_LOG.md Test 12): every row had a single-space
    "motivation" — must be skipped so a re-import never overwrites a real
    motivation with blank.
    """
    headers = ["UCT studentID", "Motivation for acceptance into Computer Science Honours"]
    rows = [{"UCT studentID": "TESTAPP014", "Motivation for acceptance into Computer Science Honours": " "}]
    parsed, invalid = import_service._parse_motivations_sheet(rows, headers)

    assert len(parsed) == 0
    assert len(invalid) == 0  # not an error — just nothing to import for this row


def test_motivation_column_located_by_partial_header_match():
    """
    The exact question-wording column varies by year/programme (e.g. "...into
    Computer Science Honours" vs a different programme name), so the column
    is found by searching for "Motivation" in the header text, not an exact
    fixed name.
    """
    headers = ["UCT studentID", "Motivation for admission into a completely different programme name"]
    rows = [{
        "UCT studentID": "TESTAPP015",
        "Motivation for admission into a completely different programme name": "Real text here",
    }]
    parsed, invalid = import_service._parse_motivations_sheet(rows, headers)

    assert parsed[0]["motivation_text"] == "Real text here"


# ══════════════════════════════════════════════════════════════════
# _detect_sheet_type
# ══════════════════════════════════════════════════════════════════

def test_detects_asr_sheet():
    headers = {"Application Number", "Campus Id", "Academic Program Code", "Program Action"}
    assert import_service._detect_sheet_type(headers, "AnySheetName") == "asr"


def test_detects_uct_marks_sheet():
    headers = {"Student ID", "CSC2001F", "CSC2002S"}
    assert import_service._detect_sheet_type(headers, "AnySheetName") == "uct_marks"


def test_it_processing_checked_before_uct_marks():
    """
    ITApplicationProcessing also has course-mark columns, so it would match
    the UCTMarks fingerprint too — the check order matters. Confirmed order
    is deliberate (see the comment in _detect_sheet_type itself).
    """
    headers = {"Student ID", "CSC2001F", "CSC2002S", "CorrectPrevDegree", "DegreeCompleted", "HasMinViableMarks"}
    assert import_service._detect_sheet_type(headers, "AnySheetName") == "it_processing"


def test_detects_asr_data_regardless_of_sheet_name():
    """
    Confirmed against real data (MANUAL_TESTING_LOG.md Test 12): the real
    bundled file's ASR-shaped sheet is literally named "Copied", not "ASR".
    Detection must be header-based, not name-based, or that sheet would be
    silently skipped in every real import.
    """
    headers = {"Application Number", "Campus Id", "Academic Program Code", "Program Action"}
    assert import_service._detect_sheet_type(headers, "Copied") == "asr"


def test_ignored_sheet_names_return_none_even_with_matching_headers():
    headers = {"Application Number", "Campus Id", "Academic Program Code", "Program Action"}
    assert import_service._detect_sheet_type(headers, "Extracted") is None


def test_decisions_prefixed_sheets_are_ignored():
    headers = {"Campus Id", "Academic Plan", "Decision"}
    assert import_service._detect_sheet_type(headers, "Decisions-2022-10-19") is None


def test_unrecognized_headers_return_none():
    headers = {"Some", "Random", "Columns"}
    assert import_service._detect_sheet_type(headers, "Mystery Sheet") is None
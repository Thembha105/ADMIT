"""
tests/test_upload_file_types.py

Router-level tests: what actually happens when a non-.xlsx (or malformed)
file is uploaded to each of the four upload endpoints. This project's
first router-level tests — see conftest.py's `client` fixture for why
these need a real HTTP request rather than a direct service call, and
TESTING_STRATEGY.md's own "not yet covered" list, which named exactly
this gap ("API/endpoint tests: status codes, auth gates, at the router
level").

All four endpoints below now accept CSV as well as real .xlsx/.xls —
imports.py's _load_as_workbook() and mark_service._read_marks_file() both
try real Excel first (content decides, never the filename — see
"lying_extension" below) and fall back to CSV. The two differ in how they
validate an unrecognized shape: mark_service checks for one required
column name; imports.py's CSV path checks that the sheet matches ANY of
its four recognized shapes (ASR/UCTMarks/ITProcessing/Motivations), since
a CSV is only ever one sheet and there's nothing else it could be if it
matches none of them. Either way, garbage content is a clean rejection,
not a silent no-op "success."

Endpoints covered:
  - POST /api/imports/batch/{program_id}    — bundled ASR import, commits
  - POST /api/imports/preview/{program_id}  — same parsing, dry-run
  - POST /api/marks/import/uct               — standalone UCT marks
  - POST /api/marks/import/external           — standalone external marks

Two architectural facts these tests pin down, since they explain why the
failure MODE differs by endpoint even though the underlying cause (a bad
file) is the same:
  - imports.py's router does the file-loading itself (_load_as_workbook),
    wraps it in try/except, and never lets a raw exception reach the client.
  - marks.py's router does NOT call load_workbook() — that happens
    inside mark_service.import_uct_marks()/import_external_marks()
    (the service layer). The router's own try/except still catches
    whatever those functions raise, so the client-facing behaviour ends
    up the same, but the exception travels through one more layer first.
"""

import pytest


# ══════════════════════════════════════════════════════════════════
# Sample "files" — built once, reused across every endpoint's tests.
# ══════════════════════════════════════════════════════════════════

def _valid_xlsx_bytes() -> bytes:
    """A real, valid .xlsx workbook — UCT-marks-shaped, for the happy path."""
    from io import BytesIO
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Student ID", "CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"])
    ws.append(["UPLOADTEST001", 72, 68, None, None])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _valid_external_xlsx_bytes() -> bytes:
    """A real, valid .xlsx workbook in the standalone external-marks shape."""
    from io import BytesIO
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["student_number", "course_name", "mapped_course", "mark", "institution", "adjustment"])
    ws.append(["UPLOADTEST002", "Linear Algebra", "CSC2001F", 78, "Test University", 0.95])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _asr_csv_bytes(student_number: str) -> bytes:
    """A minimal, correctly-shaped ASR CSV — matches _ASR_REQUIRED_HEADERS."""
    return (
        b"Application Number,Campus Id,Academic Program Code,Program Action,"
        b"First Name,Last Name,Email Address,Academic Plan 1\n"
        + f"1,{student_number},CSC3003S,APP,Test,CsvImport,test@example.com,SH001CSC05\n".encode()
    )


BAD_FILES = {
    "plain_text": (b"this is just a plain text file, not a spreadsheet at all", "notes.txt", "text/plain"),
    "pdf_content": (b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF", "transcript.pdf", "application/pdf"),
    "empty_file": (b"", "empty.xlsx", "application/octet-stream"),
    "truncated_xlsx": (b"PK\x03\x04" + b"\x00" * 20, "corrupted.xlsx", "application/octet-stream"),
    # The important one: a file whose NAME claims .xlsx but whose content
    # is garbage — proves the backend validates actual content, not the
    # filename a client (or a bypassed frontend check) happens to send.
    "lying_extension": (b"not actually an excel file", "looks_valid.xlsx", "application/octet-stream"),
}


def _assert_clean_failure(response, expected_status=(400, 500)):
    """
    Shared assertion: whatever the exact status code, the response body
    must never contain raw Python/library internals — that's the specific
    leak the #11 router cleanup (logger.exception + generic message) was
    for, and file uploads are exactly the path most likely to trigger an
    unexpected exception type this project hasn't seen before.
    """
    assert response.status_code in expected_status, (
        f"Expected an error status, got {response.status_code}: {response.text}"
    )
    body_lower = response.text.lower()
    for leaked_term in ("zipfile", "traceback", "badzipfile", "site-packages", ".py", "nameerror", "typeerror"):
        assert leaked_term not in body_lower, (
            f"Response leaked raw internals ({leaked_term!r} found): {response.text}"
        )


# ══════════════════════════════════════════════════════════════════
# POST /api/imports/batch/{program_id} — bundled ASR import
# ══════════════════════════════════════════════════════════════════

def test_import_batch_accepts_a_real_xlsx(client, program, make_applicant):
    # A UCT-marks-shaped sheet only creates Mark rows for EXISTING
    # applicants (matched by student_number) — it never creates new
    # Applicant rows itself, that's the ASR sheet type's job. Without
    # this, applicants_created would correctly be 0 and this test would
    # be checking the wrong field for what this sheet type actually does.
    make_applicant("UPLOADTEST001")

    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": ("marks.xlsx", _valid_xlsx_bytes(),
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["marks_created"] >= 1


@pytest.mark.parametrize("key", list(BAD_FILES.keys()))
def test_import_batch_rejects_bad_files_cleanly(client, program, key):
    content, filename, content_type = BAD_FILES[key]
    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": (filename, content, content_type)},
    )
    _assert_clean_failure(response)


def test_import_batch_with_no_files_returns_400(client, program):
    """FastAPI's own File(...) requirement — no files attached at all."""
    response = client.post(f"/api/imports/batch/{program.id}", files={})
    assert response.status_code in (400, 422)


# ══════════════════════════════════════════════════════════════════
# CSV support — POST /api/imports/batch/{program_id}
# ══════════════════════════════════════════════════════════════════

def test_import_batch_accepts_a_real_csv(client, program):
    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": ("asr.csv", _asr_csv_bytes("CSVASR001"), "text/csv")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["applicants_created"] == 1


def test_import_batch_csv_wins_even_with_xlsx_filename(client, program):
    """Content decides, not the filename — mirrors the marks-side test of the same name."""
    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": ("actually_a_csv.xlsx", _asr_csv_bytes("CSVASR002"), "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["applicants_created"] == 1


def test_import_batch_uct_marks_csv_also_works(client, program, make_applicant):
    """
    The bundled endpoint's CSV support isn't ASR-only — any of the four
    recognized shapes works, since detection is header-based like every
    other path in this file.
    """
    make_applicant("CSVUCT001")
    csv_bytes = b"Student ID,CSC2001F,CSC2002S\nCSVUCT001,72,68\n"
    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": ("marks.csv", csv_bytes, "text/csv")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["marks_created"] == 2


def test_import_batch_rejects_unrecognized_csv_cleanly(client, program):
    """
    A real, valid CSV — just not shaped like any of the four recognized
    types. Must be a clean rejection, not a false "success" with every
    count at zero (see _load_as_workbook's header-detection safeguard).
    """
    response = client.post(
        f"/api/imports/batch/{program.id}",
        files={"files": ("mystery.csv", b"foo,bar,baz\n1,2,3\n", "text/csv")},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# POST /api/imports/preview/{program_id} — same parsing, dry-run
# ══════════════════════════════════════════════════════════════════

def test_import_preview_accepts_a_real_xlsx(client, program):
    response = client.post(
        f"/api/imports/preview/{program.id}",
        files={"files": ("marks.xlsx", _valid_xlsx_bytes(),
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("key", list(BAD_FILES.keys()))
def test_import_preview_rejects_bad_files_cleanly(client, program, key):
    content, filename, content_type = BAD_FILES[key]
    response = client.post(
        f"/api/imports/preview/{program.id}",
        files={"files": (filename, content, content_type)},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# CSV support — POST /api/imports/preview/{program_id}
# ══════════════════════════════════════════════════════════════════

def test_import_preview_accepts_a_real_csv(client, program):
    response = client.post(
        f"/api/imports/preview/{program.id}",
        files={"files": ("asr.csv", _asr_csv_bytes("CSVASR003"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["sheets_detected"]) == 1
    assert body["sheets_detected"][0]["type"] == "asr"
    assert body["unrecognized_sheets"] == []


def test_import_preview_rejects_unrecognized_csv_cleanly(client, program):
    response = client.post(
        f"/api/imports/preview/{program.id}",
        files={"files": ("mystery.csv", b"foo,bar,baz\n1,2,3\n", "text/csv")},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# POST /api/marks/import/uct — standalone UCT marks
# ══════════════════════════════════════════════════════════════════

def test_marks_import_uct_accepts_a_real_xlsx(client, program, make_applicant):
    make_applicant("UPLOADTEST001")  # matches the student number in _valid_xlsx_bytes()

    response = client.post(
        "/api/marks/import/uct",
        files={"file": ("marks.xlsx", _valid_xlsx_bytes(),
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 2


@pytest.mark.parametrize("key", list(BAD_FILES.keys()))
def test_marks_import_uct_rejects_bad_files_cleanly(client, key):
    """
    The important architectural point this test class pins down: marks.py
    doesn't parse the file itself — mark_service.import_uct_marks() does,
    one layer down. Confirms the router's try/except still catches
    whatever that layer raises, same clean result as the imports.py path.
    """
    content, filename, content_type = BAD_FILES[key]
    response = client.post(
        "/api/marks/import/uct",
        files={"file": (filename, content, content_type)},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# CSV support — the standalone marks endpoints only. This is what
# actually makes true the claim both endpoint docstrings have always
# made ("CSV/XLSX").
# ══════════════════════════════════════════════════════════════════

def test_marks_import_uct_accepts_a_real_csv(client, make_applicant):
    make_applicant("CSVTEST001")

    csv_bytes = b"Student ID,CSC2001F,CSC2002S,CSC3002F,CSC3003S\nCSVTEST001,72,68,,\n"
    response = client.post(
        "/api/marks/import/uct",
        files={"file": ("marks.csv", csv_bytes, "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 2  # CSC2001F and CSC2002S


def test_marks_import_uct_csv_wins_even_with_xlsx_filename(client, make_applicant):
    """
    Content decides, not the filename — same principle the
    "lying_extension" bad-file case proves in reverse (garbage content
    named .xlsx must fail); this proves real CSV content named .xlsx
    must still succeed.
    """
    make_applicant("CSVTEST002")
    csv_bytes = b"Student ID,CSC2001F,CSC2002S,CSC3002F,CSC3003S\nCSVTEST002,80,,,\n"
    response = client.post(
        "/api/marks/import/uct",
        files={"file": ("actually_a_csv.xlsx", csv_bytes, "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1


def test_marks_import_uct_rejects_wrong_shaped_csv(client):
    """
    A real, valid CSV — just not the RIGHT shape for this endpoint (it's
    the external-marks format, missing the required "Student ID" column).
    Must still be a clean rejection, not a false "success" with 0 rows —
    that's exactly what the required_header safeguard in
    _read_marks_file exists to prevent.
    """
    external_shaped_csv = b"student_number,course_name,mapped_course,mark,institution,adjustment\nX001,Linear Algebra,CSC2001F,78,Test University,1.0\n"
    response = client.post(
        "/api/marks/import/uct",
        files={"file": ("wrong_shape.csv", external_shaped_csv, "text/csv")},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# POST /api/marks/import/external — standalone external marks
# ══════════════════════════════════════════════════════════════════

def test_marks_import_external_accepts_a_real_xlsx(client, program, make_applicant):
    from app.models import ApplicantPathway
    make_applicant("UPLOADTEST002", source=ApplicantPathway.CSC06)

    response = client.post(
        "/api/marks/import/external",
        files={"file": ("external.xlsx", _valid_external_xlsx_bytes(),
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1


@pytest.mark.parametrize("key", list(BAD_FILES.keys()))
def test_marks_import_external_rejects_bad_files_cleanly(client, key):
    content, filename, content_type = BAD_FILES[key]
    response = client.post(
        "/api/marks/import/external",
        files={"file": (filename, content, content_type)},
    )
    _assert_clean_failure(response)


def test_marks_import_external_accepts_a_real_csv(client, make_applicant):
    from app.models import ApplicantPathway
    make_applicant("CSVEXT001", source=ApplicantPathway.CSC06)

    csv_bytes = (
        b"student_number,course_name,mapped_course,mark,institution,adjustment\n"
        b"CSVEXT001,Linear Algebra,CSC2001F,78,Test University,0.95\n"
    )
    response = client.post(
        "/api/marks/import/external",
        files={"file": ("external.csv", csv_bytes, "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["created"] == 1


def test_marks_import_external_rejects_wrong_shaped_csv(client):
    """
    Mirror of the UCT-side test above — a real CSV, but UCT-shaped
    (missing "student_number"), must still be cleanly rejected here.
    """
    uct_shaped_csv = b"Student ID,CSC2001F,CSC2002S,CSC3002F,CSC3003S\nY001,72,68,,\n"
    response = client.post(
        "/api/marks/import/external",
        files={"file": ("wrong_shape.csv", uct_shaped_csv, "text/csv")},
    )
    _assert_clean_failure(response)


# ══════════════════════════════════════════════════════════════════
# Auth gate — confirms file-type handling doesn't accidentally bypass
# the permission check (a bad file reaching the parser at all would mean
# require_permission("import_data"/"import_marks") never ran).
# ══════════════════════════════════════════════════════════════════

def test_import_batch_requires_authentication(program):
    """No auth override at all — a real unauthenticated request."""
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app, base_url="http://localhost") as unauthenticated_client:
        response = unauthenticated_client.post(
            f"/api/imports/batch/{program.id}",
            files={"files": ("marks.xlsx", _valid_xlsx_bytes(), "application/octet-stream")},
        )
    assert response.status_code == 401
"""
tests/test_applicant_service.py

Tests for applicant_service — CRUD and search for the Applicant entity.

Why this file exists: applicant_service.get_applicant() shipped with a
genuine bug (wrong model, undefined variable — see MANUAL_TESTING_LOG.md
Test 19) that reached a running server before being caught, purely because
this service had zero test coverage at the time. This file closes that gap.
"""

import pytest

from app.models import ApplicantPathway
from app.services import applicant_service


# ══════════════════════════════════════════════════════════════════
# get_applicant — the function that broke (Test 19)
# ══════════════════════════════════════════════════════════════════

def test_get_applicant_returns_the_right_applicant(db, make_applicant):
    """
    The specific regression this file exists to prevent: get_applicant()
    once called db.get(Application, application_id) — wrong model, undefined
    variable, guaranteed NameError on every call. This asserts it actually
    returns the right Applicant, by identity, not just "something".
    """
    a1 = make_applicant("APP001", first_name="Alice")
    make_applicant("APP002", first_name="Bob")  # a second row the query must NOT return

    result = applicant_service.get_applicant(db, a1.id)

    assert result is not None
    assert result.id == a1.id
    assert result.first_name == "Alice"


def test_get_applicant_returns_none_for_nonexistent_id(db):
    """Must not raise — a missing applicant is a normal, checkable outcome."""
    assert applicant_service.get_applicant(db, 999999) is None


# ══════════════════════════════════════════════════════════════════
# create_applicant
# ══════════════════════════════════════════════════════════════════

def test_create_applicant_succeeds(db):
    applicant = applicant_service.create_applicant(
        db, student_number="NEW001", first_name="Test", last_name="Person",
        source=ApplicantPathway.CSC05, email="test@example.com", created_by=None,
    )
    assert applicant.id is not None
    assert applicant.student_number == "NEW001"
    assert applicant.source == ApplicantPathway.CSC05


def test_create_applicant_rejects_duplicate_student_number(db, make_applicant):
    """
    Raises ValueError (not a raw DB IntegrityError) on a duplicate — routers
    translate ValueError to a clean 400; an unhandled IntegrityError would
    surface to the user as a 500.
    """
    make_applicant("DUP001")

    with pytest.raises(ValueError):
        applicant_service.create_applicant(
            db, student_number="DUP001", first_name="Someone", last_name="Else",
            source=ApplicantPathway.CSC06, created_by=None,
        )


# ══════════════════════════════════════════════════════════════════
# update_applicant
# ══════════════════════════════════════════════════════════════════

def test_update_applicant_changes_editable_fields(db, make_applicant):
    applicant = make_applicant("UPD001", first_name="Old")

    updated = applicant_service.update_applicant(
        db, applicant.id, {"first_name": "New"}, updated_by=None,
    )

    assert updated.first_name == "New"


def test_update_nonexistent_applicant_raises_valueerror(db):
    with pytest.raises(ValueError):
        applicant_service.update_applicant(db, 999999, {"first_name": "X"}, updated_by=None)


def test_update_applicant_ignores_none_values(db, make_applicant):
    """
    A None in the updates dict means "not being changed" — matching the
    router's own behaviour (it strips None values from the request body
    before calling this function). Passing one through should leave the
    field untouched, not overwrite it with null.
    """
    applicant = make_applicant("UPD002", email="keep@example.com")

    applicant_service.update_applicant(db, applicant.id, {"email": None}, updated_by=None)

    assert applicant.email == "keep@example.com"

def test_update_applicant_logs_the_change(db, admin_user, make_applicant):
    from app.models import AuditLog

    applicant = make_applicant("AUDITUPD001", first_name="Old")
    applicant_service.update_applicant(db, applicant.id, {"first_name": "New"}, updated_by=admin_user.id)

    logs = db.query(AuditLog).filter_by(
        table_name="Applicant", record_id=applicant.id, field_changed="first_name",
    ).all()
    assert len(logs) == 1
    assert logs[0].old_value == "Old"
    assert logs[0].new_value == "New"


def test_resubmitting_an_unchanged_update_does_not_log_again(db, admin_user, make_applicant):
    from app.models import AuditLog

    applicant = make_applicant("AUDITUPD002", first_name="Same")
    applicant_service.update_applicant(db, applicant.id, {"first_name": "Same"}, updated_by=admin_user.id)

    logs = db.query(AuditLog).filter_by(table_name="Applicant", record_id=applicant.id).all()
    assert len(logs) == 0  # value unchanged — update_applicant's own `!=` check should skip logging


# ══════════════════════════════════════════════════════════════════
# search_applicants
# ══════════════════════════════════════════════════════════════════

def test_search_by_source(db, make_applicant):
    make_applicant("SRC001", source=ApplicantPathway.CSC05)
    make_applicant("SRC002", source=ApplicantPathway.CSC06)

    results = applicant_service.search_applicants(db, source=ApplicantPathway.CSC05)

    assert len(results) == 1
    assert results[0].student_number == "SRC001"


def test_search_by_name_query(db, make_applicant):
    make_applicant("QRY001", first_name="Themba", last_name="Shongwe")
    make_applicant("QRY002", first_name="Someone", last_name="Else")

    results = applicant_service.search_applicants(db, query="Themba")

    assert len(results) == 1
    assert results[0].student_number == "QRY001"


def test_search_with_no_filters_returns_everyone(db, make_applicant):
    make_applicant("ALL001")
    make_applicant("ALL002")

    assert len(applicant_service.search_applicants(db)) == 2\

def test_search_with_no_matches_returns_empty_not_error(db, make_applicant):
    make_applicant("EXIST001", first_name="Real", last_name="Person")

    results = applicant_service.search_applicants(db, query="NoSuchNameAtAll")

    assert results == []
"""
tests/test_audit_service.py

Tests for audit_service — closes the same class of gap that let
applicant_service.get_applicant() ship broken (Test 19 in the manual log):
a function with zero test coverage silently regressed.

get_user_activity_summary() previously opened with
`return db.get(Application, application_id)` — Application isn't imported
in audit_service.py and application_id doesn't exist in this function's
scope, so every call raised NameError before reaching any real logic. A
second bug sat right behind it: the return statement referenced an
undefined `user` variable that nothing in the function ever fetched.
Neither had a test, so neither was caught until this pass.
"""

import pytest

from app.models import UserRole, User
from app.services import audit_service


@pytest.fixture
def other_user(db):
    """A second user, distinct from admin_user, to prove filtering by
    user_id actually scopes the results rather than returning everyone's
    activity."""
    u = User(
        email="other@test.local", username="other_user",
        hashed_password="not-a-real-hash", full_name="Other User",
        role=UserRole.CONVENER, is_active=True,
    )
    db.add(u)
    db.flush()
    return u


def test_returns_correct_shape_and_counts(db, admin_user):
    """
    The specific regression this file exists to prevent: the function used
    to NameError on every call. This asserts it actually returns real data,
    not just "something".
    """
    audit_service.log_change(db, "Applicant", 1, "create", None, "SMTALI001", admin_user.id)
    audit_service.log_change(db, "Mark", 5, "verified", False, True, admin_user.id)

    result = audit_service.get_user_activity_summary(db, admin_user.id)

    assert result["user_id"] == admin_user.id
    assert result["user_name"] == admin_user.full_name
    assert result["total_changes"] == 2
    assert result["changes_by_table"] == {"Applicant": 1, "Mark": 1}
    assert result["changes_by_action"] == {"create": 1, "update": 1}


def test_user_name_resolves_from_the_real_user_row(db, admin_user):
    """
    Pins the second bug specifically: user_name must come from an actual
    fetched User, not an undefined variable that happened to not crash.
    """
    audit_service.log_change(db, "Program", 1, "create", None, "CSC3003S", admin_user.id)

    result = audit_service.get_user_activity_summary(db, admin_user.id)

    assert result["user_name"] == admin_user.full_name


def test_scoped_to_the_requested_user_only(db, admin_user, other_user):
    """A user's activity summary must not include another user's changes."""
    audit_service.log_change(db, "Applicant", 1, "create", None, "SMTALI001", admin_user.id)
    audit_service.log_change(db, "Criteria", 1, "create", None, "80.0", other_user.id)

    result = audit_service.get_user_activity_summary(db, admin_user.id)

    assert result["total_changes"] == 1
    assert result["changes_by_table"] == {"Applicant": 1}


def test_user_with_no_activity_returns_zero_not_error(db, admin_user):
    """No logged changes yet is a normal state, not a failure."""
    result = audit_service.get_user_activity_summary(db, admin_user.id)

    assert result["total_changes"] == 0
    assert result["changes_by_table"] == {}
    assert result["changes_by_action"] == {}

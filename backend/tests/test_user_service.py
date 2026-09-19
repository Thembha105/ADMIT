"""
tests/test_user_service.py

Tests for user_service — PERMISSIONS and check_permission().

PERMISSIONS is the single source of truth every require_permission(...) call
across every router depends on (see dependencies.py's own docstring), and
it had zero test coverage before this file. That gap is exactly the kind
that let the ADMIN/criteria and COMMITTEE/decision permission issues (see
routers-review-for-team.md, Test 17) go unnoticed until manual testing
caught them.

Specific focus here: CONVENER's export_decisions permission was
deliberately removed (the team decided export is admin-only, and
Decisions.tsx already hid the button — this pins the matching backend
change so a convener can't reach the export endpoint directly, bypassing
the UI, without this test failing loudly).
"""

from app.models import UserRole
from app.services import user_service


# ══════════════════════════════════════════════════════════════════
# export_decisions — admin-only (the specific change this file exists for)
# ══════════════════════════════════════════════════════════════════

def test_admin_can_export_decisions(db, admin_user):
    assert user_service.check_permission(db, admin_user.id, "export_decisions") is True


def test_convener_cannot_export_decisions(db):
    """
    The regression this test guards against: CONVENER used to hold
    export_decisions too, which meant a convener could call
    POST /api/decisions/export/{program_id} directly (curl/Postman/
    devtools) even though Decisions.tsx never showed them the button.
    Admin-only export is only real if it's enforced here, not just hidden
    in the UI.
    """
    from app.models import User

    convener = User(
        email="convener@test.local", username="test_convener",
        hashed_password="not-a-real-hash", full_name="Test Convener",
        role=UserRole.CONVENER, is_active=True,
    )
    db.add(convener)
    db.flush()

    assert user_service.check_permission(db, convener.id, "export_decisions") is False


def test_committee_member_cannot_export_decisions(db):
    from app.models import User

    member = User(
        email="committee@test.local", username="test_committee",
        hashed_password="not-a-real-hash", full_name="Test Committee",
        role=UserRole.COMMITTEE_MEMBER, is_active=True,
    )
    db.add(member)
    db.flush()

    assert user_service.check_permission(db, member.id, "export_decisions") is False


# ══════════════════════════════════════════════════════════════════
# check_permission — general behaviour
# ══════════════════════════════════════════════════════════════════

def test_check_permission_false_for_unknown_action(db, admin_user):
    """A typo'd or made-up permission string must fail closed, not raise."""
    assert user_service.check_permission(db, admin_user.id, "not_a_real_permission") is False


def test_check_permission_false_for_inactive_user(db):
    """
    A deactivated account must lose every permission immediately, even
    ones their role would otherwise grant — is_active is checked here,
    not just at login (see get_current_user's own reasoning for the same
    rule in dependencies.py).
    """
    from app.models import User

    inactive_admin = User(
        email="gone@test.local", username="deactivated_admin",
        hashed_password="not-a-real-hash", full_name="Deactivated Admin",
        role=UserRole.ADMIN, is_active=False,
    )
    db.add(inactive_admin)
    db.flush()

    assert user_service.check_permission(db, inactive_admin.id, "export_decisions") is False


def test_check_permission_false_for_nonexistent_user(db):
    assert user_service.check_permission(db, 999999, "export_decisions") is False


# ══════════════════════════════════════════════════════════════════
# Role separation — spot-check the other roles hold what they should
# ══════════════════════════════════════════════════════════════════

def test_committee_member_can_cast_vote_but_not_record_decision(db):
    """
    Pins the deliberate CHANGED behaviour noted in user_service.py's own
    comment: committee members vote (cast_vote), they don't record a
    decision directly (that would bypass quorum).
    """
    from app.models import User

    member = User(
        email="voter@test.local", username="voter",
        hashed_password="not-a-real-hash", full_name="Voter",
        role=UserRole.COMMITTEE_MEMBER, is_active=True,
    )
    db.add(member)
    db.flush()

    assert user_service.check_permission(db, member.id, "cast_vote") is True
    assert user_service.check_permission(db, member.id, "record_decision") is False


def test_convener_can_record_decision(db):
    from app.models import User

    convener = User(
        email="convener2@test.local", username="test_convener2",
        hashed_password="not-a-real-hash", full_name="Test Convener 2",
        role=UserRole.CONVENER, is_active=True,
    )
    db.add(convener)
    db.flush()

    assert user_service.check_permission(db, convener.id, "record_decision") is True

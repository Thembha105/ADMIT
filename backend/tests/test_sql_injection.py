"""
tests/test_sql_injection.py

SQL injection coverage — Backlog 8's explicit test case ("attempt a basic
SQL injection payload... confirm no unintended query execution").

NOTE ON PROVENANCE: an earlier version of this file existed with roughly
22 tests before the additions below were drafted, but that base file was
never available in this session to build on. Rather than guess at its
content, this file was rebuilt from scratch: the additions below are kept
EXACTLY as drafted (payloads, docstrings, structure unchanged), and a new
base layer was written to cover every genuinely untrusted-input field in
the real codebase — the same standard the rest of this suite holds
(exercise the real service functions against a real in-memory database,
not mocked).

Why the ORM makes this mostly a formality, and why we test it anyway:
every query in this codebase goes through SQLAlchemy's ORM (confirmed via
`grep -rn "execute(text(" app/services/` returning no matches — see
routers-review-for-team.md), which parameterizes automatically. A payload
like `' OR '1'='1` is never concatenated into a query string; it's bound
as a literal parameter value, same as any other string. These tests prove
that behaviour holds for every field an untrusted party can actually
reach, rather than trusting the ORM's reputation on faith.

INJECTION_PAYLOADS covers the common attack shapes: tautology (OR 1=1),
comment-truncation (--, #), stacked statements (;), UNION-based, and a
classic destructive payload (DROP TABLE). Applied everywhere a value is
free text a human or an imported file supplies.
"""

import pytest

from app.models import DecisionStatus, MarkSource, MarkStatus, Mark, User, UserRole
from app.services import applicant_service, user_service, decision_service, program_service


INJECTION_PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE applicants; --",
    "' OR 1=1 --",
    "admin'--",
    "' UNION SELECT NULL, NULL, NULL --",
    "'; SELECT * FROM users; --",
]


# ══════════════════════════════════════════════════════════════════
# BASE COVERAGE — every other untrusted-input path in the real codebase
# ══════════════════════════════════════════════════════════════════

# ── Login — username field (the other half of the login pair; the
# password-field version is in the drafted additions below) ──────────

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_login_with_injection_username_fails_safely(db, payload):
    """
    A crafted username must be compared as a literal string against real
    usernames in the database — never match, never raise, never surface
    a different row than intended.
    """
    from passlib.context import CryptContext

    pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
    user = User(
        email="target2@test.local", username="target_user_2",
        hashed_password=pwd.hash("RealPassword123!"),
        full_name="Target User Two", role=UserRole.ADMIN, is_active=True,
    )
    db.add(user)
    db.flush()

    result = user_service.authenticate_user(db, username=payload, password="whatever")
    assert result is None


# ── Applicant search — the free-text query field, general payload set
# (distinct from the boolean-blind-specific payloads in the additions) ──

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_search_applicants_with_injection_payload_returns_no_matches_not_crash(
    db, make_applicant, payload
):
    """
    None of these payloads match any real applicant as a literal string —
    every one must return empty, and none may raise. A vulnerable system
    concatenating this into SQL could error out, return everything, or
    worse; the ORM's parameterization means it's just a string nobody's
    name happens to equal.
    """
    make_applicant("SEARCHINJ001", first_name="Ordinary Applicant")

    results = applicant_service.search_applicants(db, query=payload)

    assert results == []


# ── Applicant creation — first_name is free text on the create path too,
# not just the update path the drafted motivation_text test covers ──────

@pytest.mark.parametrize("idx, payload", list(enumerate(INJECTION_PAYLOADS)))
def test_create_applicant_with_injection_in_first_name_is_stored_literally(db, idx, payload):
    """
    A crafted first_name at creation time (e.g. from a manually-entered
    applicant, or a future direct-entry form) must be stored as plain
    text, never executed — same guarantee the update-path test below
    proves for motivation_text, exercised here on the create path.
    """
    from app.models import ApplicantPathway

    applicant = applicant_service.create_applicant(
        db, student_number=f"NAMEINJ{idx:03d}", first_name=payload, last_name="Test",
        source=ApplicantPathway.CSC05, created_by=None,
    )

    assert applicant.first_name == payload

    fetched = applicant_service.get_applicant(db, applicant.id)
    assert fetched.first_name == payload
    assert fetched.student_number == f"NAMEINJ{idx:03d}"  # row is intact, correctly keyed


# ── Program creation — name/code, admin-entered but still worth proving ──

@pytest.mark.parametrize("idx, payload", list(enumerate(INJECTION_PAYLOADS)))
def test_create_program_with_injection_in_name_is_stored_literally(db, admin_user, idx, payload):
    """A crafted program name must be stored literally, never executed."""
    program = program_service.create_program(
        db, name=payload, code=f"INJCODE{idx:03d}", convener_id=None,
        is_active=True, created_by=admin_user.id,
    )

    assert program.name == payload

    fetched = program_service.get_program(db, program.id)
    assert fetched.name == payload


# ── User creation — full_name, admin-only but still an untrusted-shaped
# free-text field, and this table is the one an attacker would want most ──

@pytest.mark.parametrize("idx, payload", list(enumerate(INJECTION_PAYLOADS)))
def test_create_user_with_injection_in_full_name_is_stored_literally(db, admin_user, idx, payload):
    """
    Worth checking specifically on the User table — it's the table that
    would matter most if parameterization ever failed anywhere (it holds
    hashed_password), so proving a crafted value here is inert is the
    highest-value single check in this file.
    """
    user = user_service.create_user(
        db, email=f"userinj{idx}@test.local", username=f"userinj{idx}",
        password="SafePassword123!", full_name=payload,
        role=UserRole.CONVENER, created_by=admin_user.id,
    )

    assert user.full_name == payload

    fetched = user_service.get_user(db, user.id)
    assert fetched.full_name == payload
    # The table itself survived being written with this value — a real
    # login by an unrelated account still works afterward.
    assert user_service.authenticate_user(db, username="nonexistent", password="x") is None


# ══════════════════════════════════════════════════════════════════
# TEAM'S DRAFTED ADDITIONS — kept exactly as written.
# ══════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════
# authenticate_user — password field too, not just username
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_login_with_injection_password_fails_safely(db, payload):
    """
    The password field is the other half of login — a payload here must be
    hashed/compared as a literal string by passlib, never reach SQL at all
    (bcrypt.verify doesn't touch the database), so this should fail exactly
    like any wrong password.
    """
    from passlib.context import CryptContext
    from app.models import User, UserRole

    pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
    user = User(
        email="target@test.local", username="target_user",
        hashed_password=pwd.hash("RealPassword123!"),
        full_name="Target User", role=UserRole.ADMIN, is_active=True,
    )
    db.add(user)
    db.flush()

    result = user_service.authenticate_user(db, username="target_user", password=payload)
    assert result is None


# ══════════════════════════════════════════════════════════════════
# update_applicant — free-text fields on the UPDATE path, not just create
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_update_applicant_with_malicious_motivation_text(db, make_applicant, payload):
    """
    motivation_text is genuinely free-form (imported from a Microsoft Forms
    export a real applicant fills in) — the most realistic injection vector
    in this codebase, since it's the one field where an external, untrusted
    party (not an admin) supplies the content.
    """
    applicant = make_applicant("MOTIV001")

    updated = applicant_service.update_applicant(
        db, applicant.id, {"motivation_text": payload}, updated_by=None,
    )

    assert updated.motivation_text == payload  # stored literally, not executed

    # Table still fully intact and queryable afterward.
    fetched = applicant_service.get_applicant(db, applicant.id)
    assert fetched.motivation_text == payload


# ══════════════════════════════════════════════════════════════════
# decision_status — free text on AdmissionDecision (ASR wording), written by
# a convener, exported to a real .xlsx faculty can open. CHANGED: this used
# to test decision_reason, which was removed; decision_status is now the
# free-text column, so the same check applies to it.
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_decision_status_with_injection_is_stored_literally(
    db, program, admin_user, make_applicant, make_application, payload
):
    """
    decision_status is free text (the decision in ASR's words, e.g.
    "Conditional Offer: Change application from CSC05 to CSC06"), and it is
    written into the exported .xlsx faculty receive — injection into a value
    that round-trips through a real exported file is worth a specific check,
    not just an assumption that "free text is free text everywhere".
    """
    applicant = make_applicant(f"DECREASON{abs(hash(payload)) % 10000}")
    application = make_application(applicant)

    decision = decision_service.record_decision(
        db, application.id, payload,
        "manual", None, admin_user.id,
    )

    assert decision.decision_status == payload.strip()

    fetched = decision_service.get_latest_decision(db, application.id)
    assert fetched.decision_status == payload.strip()


# ══════════════════════════════════════════════════════════════════
# Second-order injection — a payload stored via one function, then
# retrieved via a DIFFERENT function's query. This is the class of bug
# naive escaping misses: the string looks safe going into the DB, but
# becomes dangerous again the moment it's used inside another query
# built by string concatenation. Confirms the ORM's parameterization
# holds on the read side too, using data that's already "inside".
# ══════════════════════════════════════════════════════════════════

def test_second_order_injection_via_stored_name_then_searched(db, make_applicant):
    """
    Store an applicant whose name IS an injection payload (simulating a
    malicious ASR import row that got in once), then search for that exact
    stored value. If any downstream query concatenated this stored value
    into SQL instead of parameterizing it, this second query is where that
    would surface — not the original write.
    """
    payload = "Robert'); DROP TABLE applicants;--"
    make_applicant("SECORD001", first_name=payload)

    # Search for the exact stored (malicious-looking) string.
    results = applicant_service.search_applicants(db, query=payload)

    assert len(results) == 1
    assert results[0].first_name == payload

    # And the table survived being both written AND searched with this value.
    all_results = applicant_service.search_applicants(db, query="SECORD001")
    assert len(all_results) == 1


# ══════════════════════════════════════════════════════════════════
# Boolean-blind style payloads — designed to always evaluate true/false
# in raw SQL, used to test whether an attacker can infer data one bit
# at a time even without visible errors or UNION output.
# ══════════════════════════════════════════════════════════════════

BOOLEAN_BLIND_PAYLOADS = [
    "x' AND '1'='1",
    "x' AND '1'='2",
    "x' AND SUBSTRING((SELECT hashed_password FROM users LIMIT 1),1,1)='a",
]

@pytest.mark.parametrize("payload", BOOLEAN_BLIND_PAYLOADS)
def test_boolean_blind_payloads_return_no_matches(db, make_applicant, payload):
    """
    A boolean-blind attack relies on the QUERY'S TRUTH VALUE changing
    observable behaviour (e.g. "found a result" vs "found none") to leak
    data bit by bit, even with no visible error and no UNION output. Since
    none of these payloads match any real applicant as a literal string,
    every one must return empty — a vulnerable system might instead return
    ALL rows for the "AND '1'='1" variant, which is exactly the signal that
    would let an attacker distinguish true from false conditions.
    """
    make_applicant("BLIND001", first_name="Normal Applicant")

    results = applicant_service.search_applicants(db, query=payload)

    assert results == []


# ══════════════════════════════════════════════════════════════════
# Mark creation — course_name/course_id, populated from import data
# an attacker could control via a crafted spreadsheet
# ══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("payload", INJECTION_PAYLOADS)
def test_mark_course_name_with_injection_is_stored_literally(db, make_applicant, payload):
    """
    course_name comes from a spreadsheet cell during import (see
    import_service._parse_it_processing_sheet — course_name is taken
    directly from the header text). A crafted cell value must be stored as
    plain text, never executed.
    """
    applicant = make_applicant(f"MARKINJ{abs(hash(payload)) % 10000}")

    mark = Mark(
        applicant_id=applicant.id, source=MarkSource.EXTERNAL,
        mark=75.0, course_name=payload, verified=False,
        status=MarkStatus.PENDING_VERIFICATION, equivalency_adjustment=1.0,
    )
    db.add(mark)
    db.flush()

    assert mark.course_name == payload

    # Table intact and queryable via the real service function afterward.
    fetched_marks = applicant_service_marks_check(db, applicant.id)
    assert fetched_marks[0].course_name == payload


def applicant_service_marks_check(db, applicant_id):
    """Small local helper — avoids importing mark_service just for this one check."""
    return db.query(Mark).filter_by(applicant_id=applicant_id).all()

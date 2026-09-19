"""
tests/test_decision_service.py

Tests for decision_service — previously zero coverage, same gap class as
every other bug found this session (audit_service, user_service's
PERMISSIONS, mark_service's _upsert_mark call sites).

Primary focus: get_ranked_applicants_for_decision() had a genuine N+1
query bug — db.get(Applicant, ...) and get_latest_decision(db, ...)
(itself a query) were both called INSIDE the per-applicant loop, i.e. two
database round trips per applicant instead of two total for the whole
call. Confirmed with a 150-applicant cohort: 305 SQL statements before
the fix, 7 after — at ~200ms/query against real Supabase (see
latency_test.py), that's the difference between ~61 seconds and instant.
This is exactly the endpoint ApplicantDetails.tsx was wired to for its
real classification, so this bug is why the page never finished loading
against any real-sized programme.

The query-count assertions below are what actually catch a regression
back to the N+1 pattern — a correctness-only test could still pass with
the old broken code, since both versions return the same data, just at
wildly different speeds.
"""

import pytest

from app.models import ApplicantPathway, ApplicationStatus, MarkStatus, DecisionStatus
from app.services import decision_service


@pytest.fixture
def ranked_cohort(db, program, admin_user, make_applicant, make_application, make_mark):
    """
    A small cohort (5 applicants) with marks, one recorded decision, and
    one applicant with no application at all — exercises every branch
    get_ranked_applicants_for_decision needs to handle correctly.
    """
    applicants = []
    for i in range(5):
        applicant = make_applicant(f"RANKDEC{i:03d}", source=ApplicantPathway.CSC05)
        application = make_application(applicant, status=ApplicationStatus.APPLIED)
        make_mark(applicant, 60.0 + i * 5, status=MarkStatus.VERIFIED)
        applicants.append((applicant, application))

    # Give exactly one applicant a recorded decision, so decision_reason
    # is exercised for both the "has one" and "has none" cases.
    decided_applicant, decided_application = applicants[0]
    decision_service.record_decision(
        db, decided_application.id, DecisionStatus.ACCEPTED,
        "automated", "ranked #1, strong average", None, admin_user.id,
    )

    return applicants


# ══════════════════════════════════════════════════════════════════
# Correctness
# ══════════════════════════════════════════════════════════════════

def test_returns_one_entry_per_applicant(db, program, ranked_cohort):
    results = decision_service.get_ranked_applicants_for_decision(db, program.id)
    assert len(results) == 5


def test_includes_name_average_and_rank(db, program, ranked_cohort):
    applicant, _ = ranked_cohort[0]
    results = decision_service.get_ranked_applicants_for_decision(db, program.id)

    entry = next(r for r in results if r["applicant_id"] == applicant.id)
    assert entry["name"] == f"{applicant.first_name} {applicant.last_name}"
    assert entry["average"] == 60.0
    assert isinstance(entry["rank"], int)


def test_decision_reason_present_for_applicant_with_a_decision(db, program, ranked_cohort):
    applicant, _ = ranked_cohort[0]  # the one record_decision was called for
    results = decision_service.get_ranked_applicants_for_decision(db, program.id)

    entry = next(r for r in results if r["applicant_id"] == applicant.id)
    assert entry["decision_reason"] == "ranked #1, strong average"


def test_decision_reason_none_for_applicant_without_a_decision(db, program, ranked_cohort):
    applicant, _ = ranked_cohort[1]  # never had record_decision called
    results = decision_service.get_ranked_applicants_for_decision(db, program.id)

    entry = next(r for r in results if r["applicant_id"] == applicant.id)
    assert entry["decision_reason"] is None


def test_empty_program_returns_empty_list_not_error(db, program):
    """No applications for this programme yet — a normal state, not a crash."""
    assert decision_service.get_ranked_applicants_for_decision(db, program.id) == []


# ══════════════════════════════════════════════════════════════════
# The N+1 regression — pins the actual bug that caused ApplicantDetails.tsx
# to hang. A correctness-only test suite would not catch a regression back
# to the old per-applicant-query pattern, since both versions return
# identical data — only the query count tells them apart.
# ══════════════════════════════════════════════════════════════════

def test_query_count_does_not_scale_with_applicant_count(
    db, program, admin_user, make_applicant, make_application, make_mark
):
    """
    The specific regression this test exists to prevent: the old
    implementation did 2 queries PER applicant inside its loop (db.get for
    the applicant, get_latest_decision for their decision) — confirmed at
    305 SQL statements for 150 applicants during manual verification. The
    fixed version bulk-fetches both up front, so query count should stay
    small and roughly constant regardless of how many applicants exist.
    """
    from sqlalchemy import event

    applicants = []
    for i in range(40):
        applicant = make_applicant(f"QCOUNT{i:03d}", source=ApplicantPathway.CSC05)
        make_application(applicant, status=ApplicationStatus.APPLIED)
        make_mark(applicant, 65.0, status=MarkStatus.VERIFIED)
        applicants.append(applicant)

    engine = db.get_bind()
    query_count = 0

    def count_queries(*args, **kwargs):
        nonlocal query_count
        query_count += 1

    event.listen(engine, "before_cursor_execute", count_queries)
    try:
        results = decision_service.get_ranked_applicants_for_decision(db, program.id)
    finally:
        event.remove(engine, "before_cursor_execute", count_queries)

    assert len(results) == 40
    # A handful of bulk queries total, not 2 per applicant (which would be
    # 80+ for this cohort size) — generous upper bound so this doesn't
    # become flaky against minor internal query-count changes, while still
    # catching the real regression (a return to O(N) queries).
    assert query_count < 15, (
        f"Expected a small, roughly-constant query count, got {query_count} "
        f"for 40 applicants — looks like the N+1 pattern is back"
    )

def test_record_decision_logs_the_status_change(db, admin_user, make_applicant, make_application):
    from app.models import AuditLog, DecisionStatus

    applicant = make_applicant("AUDITDEC001")
    application = make_application(applicant)

    decision_service.record_decision(
        db, application.id, DecisionStatus.ACCEPTED,
        "automated", "strong average", None, admin_user.id,
    )

    logs = db.query(AuditLog).filter_by(table_name="AdmissionDecision").all()
    assert any(l.field_changed == "create" and l.new_value == "DecisionStatus.ACCEPTED" for l in logs)


def test_export_to_asr_marks_decisions_exported(
    db, program, admin_user, make_applicant, make_application, make_mark
):
    from app.models import DecisionStatus

    applicant = make_applicant("EXPORT001")
    application = make_application(applicant)
    decision_service.record_decision(
        db, application.id, DecisionStatus.ACCEPTED, "automated", "test", None, admin_user.id,
    )

    result = decision_service.export_to_asr(db, program.id, admin_user.id)

    assert result["exported_count"] == 1
    decision = decision_service.get_latest_decision(db, application.id)
    assert decision.exported_at is not None
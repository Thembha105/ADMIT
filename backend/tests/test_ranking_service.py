"""
tests/test_ranking_service.py

Tests for ranking_service — the accept/reject/borderline classification that
every admission decision (automated or committee) is ultimately built on.

Despite being exercised indirectly by test_criteria_service.py and
test_committee_vote_service.py (both call decision_service.record_decision
directly, bypassing classification), classify_applicant() itself had no
dedicated tests until this file — a real gap given it's the single function
most decisions trace back to.
"""

import pytest

from app.models import ApplicantPathway, MarkStatus
from app.services import ranking_service, criteria_service


# ══════════════════════════════════════════════════════════════════
# classify_applicant — the three real outcomes
# ══════════════════════════════════════════════════════════════════

def test_average_above_accept_threshold_classifies_accept(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK001", source=ApplicantPathway.CSC05)
    make_uct_marks(applicant, 80.0)

    result = ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria)

    assert result == "accept"


def test_average_at_exactly_accept_threshold_classifies_accept(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    """Boundary case: >= accept, not strictly greater — exactly on the line counts."""
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK002", source=ApplicantPathway.CSC05)
    make_uct_marks(applicant, 75.0)

    assert ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria) == "accept"


def test_average_below_reject_threshold_classifies_reject(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK003", source=ApplicantPathway.CSC05)
    make_uct_marks(applicant, 45.0)

    assert ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria) == "reject"


def test_average_at_exactly_reject_threshold_classifies_reject(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    """Boundary case: <= reject, exactly on the line counts as reject, not borderline."""
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK004", source=ApplicantPathway.CSC05)
    make_uct_marks(applicant, 60.0)

    assert ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria) == "reject"


def test_average_between_thresholds_classifies_borderline(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    """The whole reason committee review exists — the gap between the two thresholds."""
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK005", source=ApplicantPathway.CSC05)
    make_uct_marks(applicant, 67.0)

    assert ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria) == "borderline"


# ══════════════════════════════════════════════════════════════════
# classify_applicant — the two non-outcomes
# ══════════════════════════════════════════════════════════════════

def test_no_criteria_returns_no_criteria(db, program, make_applicant):
    """A pathway with no criteria set yet must not crash — it's a normal state."""
    applicant = make_applicant("RANK006", source=ApplicantPathway.CSC06)
    # No criteria created for program/CSC06 at all.
    assert ranking_service.classify_applicant(db, applicant.id, program.id, criteria=None) == "no_criteria"


def test_no_verified_marks_returns_no_verified_marks(
    db, program, admin_user, make_applicant, make_mark
):
    """
    Distinct from "reject" — an applicant with no verified marks hasn't
    failed, they simply haven't been evaluated yet. Conflating the two would
    auto-reject applicants awaiting mark verification.
    """
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK007", source=ApplicantPathway.CSC05)
    make_mark(applicant, 80.0, status=MarkStatus.PENDING_VERIFICATION)

    result = ranking_service.classify_applicant(db, applicant.id, program.id, criteria=criteria)

    assert result == "no_verified_marks"


# ══════════════════════════════════════════════════════════════════
# The "unset" sentinel — precomputed_average
# ══════════════════════════════════════════════════════════════════

def test_precomputed_average_is_used_instead_of_recalculating(
    db, program, admin_user, make_applicant, make_mark
):
    """
    Passing a precomputed average must be trusted, not silently ignored in
    favour of a fresh calculation — this is what lets rank_applicants avoid
    querying marks twice per applicant.
    """
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK008", source=ApplicantPathway.CSC05)
    make_mark(applicant, 40.0)  # real marks say reject...

    # ...but a precomputed average of 90 is passed in and must be trusted.
    result = ranking_service.classify_applicant(
        db, applicant.id, program.id, precomputed_average=90.0, criteria=criteria,
    )

    assert result == "accept"


def test_precomputed_none_is_distinct_from_unset(
    db, program, admin_user, make_applicant
):
    """
    The whole reason "unset" exists as a sentinel rather than defaulting to
    None: None is a legitimate answer ("no verified marks"), so it must be
    distinguishable from "the caller didn't provide one at all".
    """
    criteria = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK009", source=ApplicantPathway.CSC05)
    # No marks at all — but precomputed_average=None is explicitly passed,
    # not the default "unset", so calculate_average must NOT be re-triggered.

    result = ranking_service.classify_applicant(
        db, applicant.id, program.id, precomputed_average=None, criteria=criteria,
    )

    assert result == "no_verified_marks"


# ══════════════════════════════════════════════════════════════════
# classify_applicant — the criteria=None fallback path
# ══════════════════════════════════════════════════════════════════

def test_no_criteria_argument_looks_up_by_applicants_own_pathway(
    db, program, admin_user, make_applicant, make_mark
):
    """
    When criteria isn't passed in, the function must resolve it itself using
    the APPLICANT'S OWN pathway — not the caller's assumption of one. Set
    deliberately different CSC05/CSC06 thresholds and confirm a CSC06
    applicant is judged by CSC06's numbers even though no criteria object
    was handed in.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=90.0, threshold_reject=80.0,  # very strict
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=60.0, threshold_reject=50.0,  # lenient, within MIN_REJECT_THRESHOLD (50)
        weighting_rules=None, created_by=admin_user.id,
    )
    applicant = make_applicant("RANK010", source=ApplicantPathway.CSC06)
    make_mark(applicant, 60.0)  # rejects under CSC05's rules, accepts under CSC06's

    result = ranking_service.classify_applicant(db, applicant.id, program.id)  # criteria omitted

    assert result == "accept"  # correctly used CSC06's lenient thresholds


# ══════════════════════════════════════════════════════════════════
# rank_applicants — ordering and mixed-pathway correctness
# ══════════════════════════════════════════════════════════════════

def test_rank_applicants_orders_by_average_descending(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    a1 = make_applicant("RANK011", source=ApplicantPathway.CSC05)
    a2 = make_applicant("RANK012", source=ApplicantPathway.CSC05)
    a3 = make_applicant("RANK013", source=ApplicantPathway.CSC05)
    make_uct_marks(a1, 50.0)
    make_uct_marks(a2, 90.0)
    make_uct_marks(a3, 70.0)

    ranked = ranking_service.rank_applicants(db, program.id, [a1.id, a2.id, a3.id])

    assert [r["applicant_id"] for r in ranked] == [a2.id, a3.id, a1.id]


def test_rank_applicants_sorts_no_marks_last_regardless_of_direction(
    db, program, admin_user, make_applicant, make_mark
):
    """
    An applicant with no verified marks isn't "worse than zero" — they're
    unranked. Must sort last, not first (which a naive descending sort on
    None would do by accident in some comparison schemes).
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=75.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    a1 = make_applicant("RANK014", source=ApplicantPathway.CSC05)
    a2 = make_applicant("RANK015", source=ApplicantPathway.CSC05)  # no marks at all
    make_mark(a1, 50.0)

    ranked = ranking_service.rank_applicants(db, program.id, [a1.id, a2.id])

    assert ranked[-1]["applicant_id"] == a2.id
    assert ranked[-1]["average"] is None


def test_rank_applicants_uses_each_applicants_own_pathway_criteria(
    db, program, admin_user, make_applicant, make_mark
, make_uct_marks):
    """
    The scenario rank_applicants was specifically restructured for during
    Change B (see MANUAL_TESTING_LOG.md Test 16): a mixed CSC05/CSC06 cohort
    ranked together must classify each applicant against THEIR OWN
    pathway's criteria, not a single shared set.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=90.0, threshold_reject=80.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=60.0, threshold_reject=50.0,  # lenient, within MIN_REJECT_THRESHOLD (50)
        weighting_rules=None, created_by=admin_user.id,
    )
    csc05_applicant = make_applicant("RANK016", source=ApplicantPathway.CSC05)
    csc06_applicant = make_applicant("RANK017", source=ApplicantPathway.CSC06)
    make_uct_marks(csc05_applicant, 60.0)  # rejects under CSC05's strict rules
    make_uct_marks(csc06_applicant, 60.0)  # SAME average, accepts under CSC06's lenient rules

    ranked = ranking_service.rank_applicants(
        db, program.id, [csc05_applicant.id, csc06_applicant.id],
    )

    by_id = {r["applicant_id"]: r for r in ranked}
    assert by_id[csc05_applicant.id]["classification"] == "reject"
    assert by_id[csc06_applicant.id]["classification"] == "accept"


def test_rank_applicants_with_empty_list_returns_empty(db, program):
    assert ranking_service.rank_applicants(db, program.id, []) == []


# ══════════════════════════════════════════════════════════════════
# rank_applicants — the N+1 regression when criteria isn't configured yet
# ══════════════════════════════════════════════════════════════════

def test_rank_applicants_with_no_criteria_does_not_query_per_applicant(
    db, program, make_applicant, make_mark
):
    """
    The specific bug this test exists to prevent: rank_applicants used to
    pass criteria=None straight into classify_applicant() whenever a
    pathway had no Criteria row yet — a completely normal state (right
    after an import, before a convener has set thresholds), not a rare
    edge case. classify_applicant's own docstring warns against exactly
    this: criteria=None triggers its single-applicant fallback (a fresh
    Applicant fetch + a fresh Criteria lookup) which is "query-heavy...
    never inside a loop" — but that's exactly where rank_applicants was
    calling it. Confirmed during manual verification: 87 SQL statements
    for 40 applicants with no criteria configured, vs 7 once fixed — this
    is what made ApplicantDetails.tsx and Decisions.tsx hang against any
    real programme before a convener had configured that pathway's
    thresholds.
    """
    from sqlalchemy import event

    applicants = []
    for i in range(30):
        applicant = make_applicant(f"NOCRIT{i:03d}", source=ApplicantPathway.CSC05)
        make_mark(applicant, 65.0)
        applicants.append(applicant)
    # Deliberately no criteria_service.create_criteria call — this pathway
    # has no Criteria row at all, the exact state that triggered the bug.

    engine = db.get_bind()
    query_count = 0

    def count_queries(*args, **kwargs):
        nonlocal query_count
        query_count += 1

    event.listen(engine, "before_cursor_execute", count_queries)
    try:
        ranked = ranking_service.rank_applicants(db, program.id, [a.id for a in applicants])
    finally:
        event.remove(engine, "before_cursor_execute", count_queries)

    assert len(ranked) == 30
    assert all(r["classification"] == "no_criteria" for r in ranked)
    # A handful of bulk queries, not 2+ per applicant (which would be 60+
    # for this cohort) — generous bound to avoid flakiness while still
    # catching a real regression back to the per-applicant pattern.
    assert query_count < 15, (
        f"Expected a small, roughly-constant query count, got {query_count} "
        f"for 30 applicants with no criteria configured — looks like the "
        f"N+1 fallback is back"
    )
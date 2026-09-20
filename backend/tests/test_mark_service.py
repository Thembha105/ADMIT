"""
tests/test_mark_service.py

Tests for mark_service — average calculation and the verification rule.

Why this service first: calculate_average() feeds ranking_service, which
feeds every accept/reject classification the system makes. A silent error
here would propagate to real admission outcomes without any visible symptom,
which makes it the highest-consequence arithmetic in the codebase.
"""

import pytest

from app.models import MarkStatus, MarkSource
from app.services import mark_service
from app.models import MarkStatus, MarkSource, ApplicantPathway

# ══════════════════════════════════════════════════════════════════
# calculate_average — the verification rule
# ══════════════════════════════════════════════════════════════════

def test_average_of_verified_marks(db, make_applicant, make_mark):
    """Baseline: a plain unweighted mean of verified marks."""
    applicant = make_applicant("AVG001")
    make_mark(applicant, 60.0, course_id="CSC2001F")
    make_mark(applicant, 70.0, course_id="CSC2002S")
    make_mark(applicant, 80.0, course_id="CSC3002F")

    assert mark_service.calculate_average(db, applicant.id) == 70.0


def test_unverified_marks_are_excluded(db, make_applicant, make_mark):
    """
    The core safety rule: a mark nobody has verified must not influence an
    average, and therefore cannot influence an admission decision.

    This is the single most important assertion in this file. Imports create
    every mark as PENDING_VERIFICATION, so if this rule broke, unreviewed
    data would silently start driving real outcomes.
    """
    applicant = make_applicant("AVG002", source=ApplicantPathway.CSC06)
    make_mark(applicant, 90.0, course_id="CSC2001F", status=MarkStatus.VERIFIED)
    make_mark(applicant, 10.0, course_id="CSC2002S", status=MarkStatus.PENDING_VERIFICATION)

    # 90 only — the 10 must be ignored entirely, not averaged in as 50.0
    assert mark_service.calculate_average(db, applicant.id) == 90.0


def test_rejected_marks_are_also_excluded(db, make_applicant, make_mark):
    """
    REJECTED is a distinct third state, not just "not verified". A mark a
    reviewer actively rejected must be excluded just as firmly as one nobody
    has looked at yet.
    """
    applicant = make_applicant("AVG003", source=ApplicantPathway.CSC06)
    make_mark(applicant, 80.0, course_id="CSC2001F", status=MarkStatus.VERIFIED)
    make_mark(applicant, 20.0, course_id="CSC2002S", status=MarkStatus.REJECTED)

    assert mark_service.calculate_average(db, applicant.id) == 80.0


def test_no_verified_marks_returns_none_not_zero(db, make_applicant, make_mark):
    """
    "No verified marks" and "scored zero" are genuinely different states and
    must not be conflated.

    Returning 0.0 here would be actively harmful: an applicant awaiting
    verification would be ranked as having failed everything, and could be
    auto-rejected on data nobody has reviewed.
    """
    applicant = make_applicant("AVG004")
    make_mark(applicant, 75.0, course_id="CSC2001F", status=MarkStatus.PENDING_VERIFICATION)

    assert mark_service.calculate_average(db, applicant.id) is None


def test_applicant_with_no_marks_at_all_returns_none(db, make_applicant):
    """An applicant with no mark rows whatsoever — must not raise."""
    applicant = make_applicant("AVG005")
    assert mark_service.calculate_average(db, applicant.id) is None


# ══════════════════════════════════════════════════════════════════
# calculate_average — equivalency adjustment
# ══════════════════════════════════════════════════════════════════

def test_equivalency_adjustment_is_applied(db, make_applicant, make_mark):
    """
    External (CSC06) marks carry an institution equivalency factor, and the
    average must apply it — an 80 from an institution graded at 0.9 is not
    equivalent to an 80 from UCT.

    This behaviour was silently broken for a period during development:
    the import pipeline discarded equivalency_adjustment entirely, so every
    external institution was treated as equivalent to UCT (see
    MANUAL_TESTING_LOG.md Test 4). This test exists so that regression
    cannot recur unnoticed.
    """
    applicant = make_applicant("ADJ001", source=ApplicantPathway.CSC06)
    make_mark(
        applicant, 80.0, course_id="EXT101",
        source=MarkSource.EXTERNAL, equivalency_adjustment=0.9,
    )

    assert mark_service.calculate_average(db, applicant.id) == pytest.approx(72.0)


def test_mixed_uct_and_external_marks(db, make_applicant, make_mark):
    """
    A realistic case: an applicant with both UCT marks (adjustment 1.0) and
    external marks (adjusted). Both count, each with its own factor.
    """
    applicant = make_applicant("ADJ002", source=ApplicantPathway.CSC06)
    make_mark(applicant, 70.0, course_id="CSC2001F", source=MarkSource.UCT,
              equivalency_adjustment=1.0)
    make_mark(applicant, 80.0, course_id="EXT101", source=MarkSource.EXTERNAL,
              equivalency_adjustment=0.5)

    # (70*1.0 + 80*0.5) / 2 = (70 + 40) / 2 = 55.0
    assert mark_service.calculate_average(db, applicant.id) == pytest.approx(55.0)


# ══════════════════════════════════════════════════════════════════
# verify_mark — the state transition
# ══════════════════════════════════════════════════════════════════

def test_verify_mark_sets_both_status_and_flag(db, make_applicant, make_mark, admin_user):
    """
    Mark carries BOTH a status enum and a boolean `verified` flag. They must
    move together — if they diverged, different parts of the system reading
    different fields would disagree about the same mark.
    """
    applicant = make_applicant("VER001")
    mark = make_mark(applicant, 65.0, status=MarkStatus.PENDING_VERIFICATION)

    mark_service.verify_mark(db, mark.id, MarkStatus.VERIFIED, verified_by=admin_user.id)

    assert mark.status == MarkStatus.VERIFIED
    assert mark.verified is True


def test_rejecting_a_mark_leaves_verified_false(db, make_applicant, make_mark, admin_user):
    """
    Rejecting sets status to REJECTED while `verified` stays False — the
    boolean means "counts toward rankings", which a rejected mark must not.
    """
    applicant = make_applicant("VER002")
    mark = make_mark(applicant, 65.0, status=MarkStatus.PENDING_VERIFICATION)

    mark_service.verify_mark(db, mark.id, MarkStatus.REJECTED, verified_by=admin_user.id)

    assert mark.status == MarkStatus.REJECTED
    assert mark.verified is False


def test_verifying_a_mark_makes_it_count_toward_the_average(db, make_applicant, make_mark, admin_user):
    """
    End-to-end of the rule: a mark excluded from the average before
    verification is included after. Ties the two halves of this file
    together rather than testing each in isolation.
    """
    applicant = make_applicant("VER003", source=ApplicantPathway.CSC06)
    mark = make_mark(applicant, 88.0, status=MarkStatus.PENDING_VERIFICATION)

    assert mark_service.calculate_average(db, applicant.id) is None

    mark_service.verify_mark(db, mark.id, MarkStatus.VERIFIED, verified_by=admin_user.id)

    assert mark_service.calculate_average(db, applicant.id) == 88.0


def test_verify_nonexistent_mark_raises_valueerror(db, admin_user):
    """
    Services raise ValueError for bad input, which routers translate to a
    400 (see the architecture conventions in the README). A different
    exception type here would surface to the user as a 500 instead.
    """
    with pytest.raises(ValueError):
        mark_service.verify_mark(db, 99999, MarkStatus.VERIFIED, verified_by=admin_user.id)


# ══════════════════════════════════════════════════════════════════
# get_marks_by_source
# ══════════════════════════════════════════════════════════════════

def test_marks_filtered_by_source(db, make_applicant, make_mark):
    """UCT and external marks are stored in one table and separated by source."""
    applicant = make_applicant("SRC001")
    make_mark(applicant, 70.0, course_id="CSC2001F", source=MarkSource.UCT)
    make_mark(applicant, 60.0, course_id="EXT101", source=MarkSource.EXTERNAL)

    uct = mark_service.get_marks_by_source(db, applicant.id, MarkSource.UCT)
    external = mark_service.get_marks_by_source(db, applicant.id, MarkSource.EXTERNAL)

    assert len(uct) == 1
    assert len(external) == 1
    assert uct[0].mark == 70.0
    assert external[0].mark == 60.0


def test_get_applicant_marks_returns_all_regardless_of_status(db, make_applicant, make_mark):
    """
    Distinct from get_verified_marks: the Applicant Details page needs to
    show pending marks precisely so a reviewer can act on them, so this read
    path must NOT filter by status.
    """
    applicant = make_applicant("SRC002")
    make_mark(applicant, 70.0, course_id="CSC2001F", status=MarkStatus.VERIFIED)
    make_mark(applicant, 60.0, course_id="CSC2002S", status=MarkStatus.PENDING_VERIFICATION)
    make_mark(applicant, 50.0, course_id="CSC3002F", status=MarkStatus.REJECTED)

    assert len(mark_service.get_applicant_marks(db, applicant.id)) == 3
    assert len(mark_service.get_verified_marks(db, applicant.id)) == 1


# ══════════════════════════════════════════════════════════════════
# Course inclusion (Criteria.weighting_rules)
# ══════════════════════════════════════════════════════════════════
#
# The client brief specifies that admissions criteria include "which courses
# count toward an average". Per the team decision, courses are either
# included or not — there is no per-course weighting, so included courses
# count equally. Criteria.weighting_rules holds the list.


def test_none_included_courses_counts_every_mark(db, make_applicant, make_mark):
    """
    Passing None means "no course rule configured" — every verified mark
    counts. This is both the previous behaviour and the correct behaviour
    for a programme whose convener hasn't set a course list, so existing
    programmes keep working unchanged.
    """
    applicant = make_applicant("INC001", source=ApplicantPathway.CSC06)
    make_mark(applicant, 60.0, course_id="CSC2001F")
    make_mark(applicant, 80.0, course_id="MAM1000W")  # not a CS course

    assert mark_service.calculate_average(db, applicant.id, included_courses=None) == 70.0


def test_only_included_courses_count(db, make_applicant, make_mark):
    """The core rule: marks outside the included set are excluded entirely."""
    applicant = make_applicant("INC002", source=ApplicantPathway.CSC06)
    make_mark(applicant, 60.0, course_id="CSC2001F")
    make_mark(applicant, 80.0, course_id="CSC2002S")
    make_mark(applicant, 10.0, course_id="MAM1000W")  # excluded

    average = mark_service.calculate_average(
        db, applicant.id, included_courses={"CSC2001F", "CSC2002S"},
    )

    # (60 + 80) / 2 = 70 — the 10 must not drag it down to 50
    assert average == 70.0


def test_external_marks_match_on_course_name(db, make_applicant, make_mark):
    """
    UCT marks populate course_id; external marks populate course_name and
    leave course_id null. Course inclusion must match on whichever field is
    actually populated.

    Matching on course_id alone would silently exclude EVERY external mark,
    giving all CSC06 applicants an average of None — a failure that would
    look like missing data rather than a bug.
    """
    from app.models import Mark

    applicant = make_applicant("INC003", source=ApplicantPathway.CSC06)
    # Built directly rather than via make_mark, because this needs course_name
    # set with course_id left null — exactly how import_service stores
    # external marks.
    external = Mark(
        applicant_id=applicant.id,
        source=MarkSource.EXTERNAL,
        mark=75.0,
        course_id=None,
        course_name="CSC2001F",
        verified=True,
        status=MarkStatus.VERIFIED,
        equivalency_adjustment=1.0,
    )
    db.add(external)
    db.flush()

    average = mark_service.calculate_average(
        db, applicant.id, included_courses={"CSC2001F"},
    )

    assert average == 75.0


def test_no_marks_in_included_set_returns_none(db, make_applicant, make_mark):
    """
    An applicant whose every mark falls outside the included set has nothing
    to be ranked on — None, not 0.0. Same reasoning as having no verified
    marks at all: "not rankable" is not "scored zero".
    """
    applicant = make_applicant("INC004")
    make_mark(applicant, 90.0, course_id="MAM1000W")
    make_mark(applicant, 85.0, course_id="PHY1004W")

    average = mark_service.calculate_average(
        db, applicant.id, included_courses={"CSC2001F", "CSC2002S"},
    )

    assert average is None


def test_inclusion_and_verification_both_apply(db, make_applicant, make_mark):
    """
    The two filters compose: a mark must be BOTH verified AND in the
    included set. Neither rule overrides the other.
    """
    applicant = make_applicant("INC005", source=ApplicantPathway.CSC06)
    make_mark(applicant, 60.0, course_id="CSC2001F", status=MarkStatus.VERIFIED)
    make_mark(applicant, 90.0, course_id="CSC2002S", status=MarkStatus.PENDING_VERIFICATION)
    make_mark(applicant, 10.0, course_id="MAM1000W", status=MarkStatus.VERIFIED)

    average = mark_service.calculate_average(
        db, applicant.id, included_courses={"CSC2001F", "CSC2002S"},
    )

    # Only CSC2001F qualifies: CSC2002S is unverified, MAM1000W is excluded
    assert average == 60.0


def test_equivalency_still_applies_within_included_courses(db, make_applicant, make_mark):
    """
    Course inclusion filters WHICH marks count; it must not interfere with
    how each counted mark is adjusted.
    """
    applicant = make_applicant("INC006", source=ApplicantPathway.CSC06)
    make_mark(applicant, 80.0, course_id="CSC2001F",
              source=MarkSource.EXTERNAL, equivalency_adjustment=0.5)

    average = mark_service.calculate_average(
        db, applicant.id, included_courses={"CSC2001F"},
    )

    assert average == pytest.approx(40.0)


# ══════════════════════════════════════════════════════════════════
# get_included_courses — reading the rule out of Criteria
# ══════════════════════════════════════════════════════════════════

def test_get_included_courses_reads_the_list():
    rules = {"included_courses": ["CSC2001F", "CSC2002S"]}
    assert mark_service.get_included_courses(rules) == {"CSC2001F", "CSC2002S"}


def test_get_included_courses_returns_none_when_unset():
    """
    Three ways a programme can have no course rule, all meaning the same
    thing — "count everything". Handled explicitly so a half-configured
    Criteria row can't accidentally exclude every mark.
    """
    assert mark_service.get_included_courses(None) is None            # field null
    assert mark_service.get_included_courses({}) is None              # no key
    assert mark_service.get_included_courses({"included_courses": []}) is None  # empty list


# ══════════════════════════════════════════════════════════════════
# ADDED: top-3 average for UCT (CSC05) applicants — the spec's rule:
# average of the best 3 of the 4 CS course marks; with exactly 3, all 3;
# with fewer than 3, no decision can be made yet.
# ══════════════════════════════════════════════════════════════════

def test_uct_average_uses_best_three_of_four(db, make_applicant, make_mark):
    applicant = make_applicant("TOP3001", source=ApplicantPathway.CSC05)
    for course, value in [("CSC2001F", 80.0), ("CSC2002S", 70.0), ("CSC3002F", 60.0), ("CSC3003S", 40.0)]:
        make_mark(applicant, value, course_id=course)

    # (80 + 70 + 60) / 3 = 70 — the 40 is dropped
    assert mark_service.calculate_average(db, applicant.id) == pytest.approx(70.0)


def test_uct_average_with_exactly_three_marks_uses_all_three(db, make_applicant, make_mark):
    applicant = make_applicant("TOP3002", source=ApplicantPathway.CSC05)
    for course, value in [("CSC2001F", 90.0), ("CSC2002S", 60.0), ("CSC3002F", 60.0)]:
        make_mark(applicant, value, course_id=course)

    assert mark_service.calculate_average(db, applicant.id) == pytest.approx(70.0)


def test_uct_applicant_with_fewer_than_three_marks_has_no_average(db, make_applicant, make_mark):
    applicant = make_applicant("TOP3003", source=ApplicantPathway.CSC05)
    make_mark(applicant, 95.0, course_id="CSC2001F")
    make_mark(applicant, 95.0, course_id="CSC2002S")

    # Only 2 courses completed — cannot decide yet, so no average (not 95)
    assert mark_service.calculate_average(db, applicant.id) is None


def test_external_applicant_keeps_plain_average(db, make_applicant, make_mark):
    applicant = make_applicant("TOP3004", source=ApplicantPathway.CSC06)
    make_mark(applicant, 80.0, course_id="CSC2001F")
    make_mark(applicant, 60.0, course_id="CSC2002S")

    assert mark_service.calculate_average(db, applicant.id) == pytest.approx(70.0)


def test_bulk_average_matches_single_for_top_three(db, make_applicant, make_mark):
    uct = make_applicant("TOP3005", source=ApplicantPathway.CSC05)
    for course, value in [("CSC2001F", 80.0), ("CSC2002S", 70.0), ("CSC3002F", 60.0), ("CSC3003S", 40.0)]:
        make_mark(uct, value, course_id=course)
    short = make_applicant("TOP3006", source=ApplicantPathway.CSC05)
    make_mark(short, 99.0, course_id="CSC2001F")

    bulk = mark_service.calculate_averages_bulk(db, [uct.id, short.id])
    assert bulk[uct.id] == pytest.approx(mark_service.calculate_average(db, uct.id))
    assert bulk[short.id] is None

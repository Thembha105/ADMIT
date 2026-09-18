"""
tests/test_committee_vote_service.py

Tests for committee_vote_service — structured per-member voting, quorum,
and the convener-decision priority rule.

Built against a finalised written spec (see MANUAL_TESTING_LOG.md Test 18):
votes are permanent once cast, the outcome is calculated automatically once
every active committee member has voted, and a convener's direct decision
is authoritative — closing voting whenever it happens, before or after.
"""

import pytest

from app.models import CommitteeVoteChoice, DecisionStatus, UserRole, User, ApplicationStatus
from app.services import committee_vote_service


# ══════════════════════════════════════════════════════════════════
# Fixtures local to this file — three committee members and an
# application to vote on. Not added to conftest.py since no other
# test file needs three committee accounts.
# ══════════════════════════════════════════════════════════════════

@pytest.fixture
def committee_members(db):
    """Three active committee_member accounts — a full voting body."""
    members = []
    for i in range(1, 4):
        m = User(
            email=f"committee{i}@test.local", username=f"committee{i}",
            hashed_password="not-a-real-hash", full_name=f"Committee {i}",
            role=UserRole.COMMITTEE_MEMBER, is_active=True,
        )
        db.add(m)
        members.append(m)
    db.flush()
    return members


@pytest.fixture
def application_to_vote_on(db, make_applicant, make_application):
    applicant = make_applicant("VOTE001")
    return make_application(applicant, status=ApplicationStatus.APPLIED)


# ══════════════════════════════════════════════════════════════════
# cast_vote — the lock rule
# ══════════════════════════════════════════════════════════════════

def test_cast_vote_succeeds(db, committee_members, application_to_vote_on):
    vote = committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )
    assert vote.vote == CommitteeVoteChoice.ACCEPT


def test_voting_twice_is_rejected(db, committee_members, application_to_vote_on):
    """
    The core rule of the spec: "once submitted... they cannot vote again."
    Enforced in the service, not just hidden in the UI, per point 6
    ("the backend should be responsible for recording votes").
    """
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )

    with pytest.raises(ValueError):
        committee_vote_service.cast_vote(
            db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.REJECT,
        )


def test_different_members_can_all_vote(db, committee_members, application_to_vote_on):
    for member in committee_members:
        committee_vote_service.cast_vote(
            db, application_to_vote_on.id, member.id, CommitteeVoteChoice.ACCEPT,
        )
    votes = committee_vote_service.get_votes_for_application(db, application_to_vote_on.id)
    assert len(votes) == 3


# ══════════════════════════════════════════════════════════════════
# check_and_record_outcome — the quorum rule
# ══════════════════════════════════════════════════════════════════

def test_no_outcome_before_quorum(db, committee_members, application_to_vote_on):
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[1].id, CommitteeVoteChoice.ACCEPT,
    )

    result = committee_vote_service.check_and_record_outcome(db, application_to_vote_on.id)

    assert result is None  # 2 of 3 — not enough yet


def test_outcome_recorded_once_all_members_have_voted(db, committee_members, application_to_vote_on):
    """
    The completing vote is the one that triggers the decision — mirrors
    Test 18's real API sequence, reproduced here as a fast repeatable test.
    """
    for member in committee_members:
        committee_vote_service.cast_vote(
            db, application_to_vote_on.id, member.id, CommitteeVoteChoice.ACCEPT,
        )

    decision = committee_vote_service.check_and_record_outcome(db, application_to_vote_on.id)

    assert decision is not None
    assert decision.decision_status == DecisionStatus.ACCEPTED
    assert decision.decision_type == "committee_vote"


def test_majority_rule_reject(db, committee_members, application_to_vote_on):
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.REJECT,
    )
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[1].id, CommitteeVoteChoice.REJECT,
    )
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[2].id, CommitteeVoteChoice.ACCEPT,
    )

    decision = committee_vote_service.check_and_record_outcome(db, application_to_vote_on.id)

    assert decision.decision_status == DecisionStatus.REJECTED


def test_tie_with_four_members_records_under_review(db, application_to_vote_on):
    """
    An even number of active members can tie. No tiebreak rule was
    specified, so the honest outcome is UNDER_REVIEW — a human still needs
    to decide — rather than guessing which side wins.
    """
    members = []
    for i in range(4, 8):
        m = User(
            email=f"committee{i}@test.local", username=f"committee{i}",
            hashed_password="x", full_name=f"Committee {i}",
            role=UserRole.COMMITTEE_MEMBER, is_active=True,
        )
        db.add(m)
        members.append(m)
    db.flush()

    committee_vote_service.cast_vote(db, application_to_vote_on.id, members[0].id, CommitteeVoteChoice.ACCEPT)
    committee_vote_service.cast_vote(db, application_to_vote_on.id, members[1].id, CommitteeVoteChoice.ACCEPT)
    committee_vote_service.cast_vote(db, application_to_vote_on.id, members[2].id, CommitteeVoteChoice.REJECT)
    committee_vote_service.cast_vote(db, application_to_vote_on.id, members[3].id, CommitteeVoteChoice.REJECT)

    decision = committee_vote_service.check_and_record_outcome(db, application_to_vote_on.id)

    assert decision.decision_status == DecisionStatus.UNDER_REVIEW


def test_only_active_committee_members_count_toward_quorum(db, committee_members, application_to_vote_on):
    """
    An inactive account must not sit in the quorum forever waiting for a
    vote nobody can cast. Deactivating a member should shrink the quorum,
    not leave it permanently unreachable.
    """
    committee_members[2].is_active = False
    db.flush()

    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )
    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[1].id, CommitteeVoteChoice.ACCEPT,
    )

    decision = committee_vote_service.check_and_record_outcome(db, application_to_vote_on.id)

    # Only 2 active members now — quorum met with 2 votes, not stuck at "needs 3".
    assert decision is not None
    assert decision.decision_status == DecisionStatus.ACCEPTED


# ══════════════════════════════════════════════════════════════════
# Convener priority — closes voting whenever it happens
# ══════════════════════════════════════════════════════════════════

def test_convener_decision_closes_voting_before_any_votes(
    db, committee_members, application_to_vote_on, admin_user
):
    """
    Reproduces Test 21's API-level confirmation: a convener can decide
    FIRST, with zero votes cast, and that immediately closes voting.
    """
    from app.services import decision_service

    decision_service.record_decision(
        db, application_to_vote_on.id, DecisionStatus.ACCEPTED,
        "convener_decision", "Decided before any votes", None, admin_user.id,
    )

    with pytest.raises(ValueError):
        committee_vote_service.cast_vote(
            db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
        )


def test_convener_decision_closes_voting_after_some_votes(
    db, committee_members, application_to_vote_on, admin_user
):
    """A convener can also step in mid-vote, before quorum is reached."""
    from app.services import decision_service

    committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )

    decision_service.record_decision(
        db, application_to_vote_on.id, DecisionStatus.REJECTED,
        "convener_decision", "Convener overrides mid-vote", None, admin_user.id,
    )

    with pytest.raises(ValueError):
        committee_vote_service.cast_vote(
            db, application_to_vote_on.id, committee_members[1].id, CommitteeVoteChoice.ACCEPT,
        )


def test_under_review_decision_does_not_close_voting(
    db, committee_members, application_to_vote_on, admin_user
):
    """
    UNDER_REVIEW is not a final outcome — it means "a human decision is
    still needed", which voting itself produces. It must NOT be treated as
    already-closed, or an automated recalculation could permanently lock
    out voting on an application nobody has actually decided.
    """
    from app.services import decision_service

    decision_service.record_decision(
        db, application_to_vote_on.id, DecisionStatus.UNDER_REVIEW,
        "automated", "recalculated after criteria change", None, admin_user.id,
    )

    # Should NOT raise — UNDER_REVIEW leaves voting open.
    vote = committee_vote_service.cast_vote(
        db, application_to_vote_on.id, committee_members[0].id, CommitteeVoteChoice.ACCEPT,
    )
    assert vote is not None
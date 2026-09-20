#Themba Shongwe
#SHNTHE021

"""
committee_vote_service.py

Structured committee voting — one accept/reject vote per (application, voter),
locked permanently once cast.

Per the finalised committee-review spec:
  1. Applicant's average comes from the backend (mark_service).
  2. Criteria come from the Criteria page/database, not hardcoded.
  3. Only applications classified "borderline" need committee review at all —
     above accept-threshold or below reject-threshold skip review entirely.
  4. Each committee member votes on their own authenticated account.
  5. Once submitted, a vote is PERMANENT — the member cannot vote again.
  6. The backend records votes, not React state.
  7. Once every active committee member has voted, the outcome is calculated
     automatically and an AdmissionDecision is recorded.
  8/9. That decision is stored and used by the existing export path
       (decision_service.export_to_asr) unchanged.

A convener can also decide directly, at any time — including before committee
voting starts. That decision is authoritative: it closes voting immediately
(see cast_vote), and if a completed committee vote already produced a
decision, a later convener decision replaces it (each application has one
decision row, updated in place; the change is audit-logged).

This service owns points 4-7. Points 1-3 are read paths that
applicant_service/mark_service/criteria_service/ranking_service already
provide — this file composes them, it doesn't duplicate their logic.
"""

from datetime import datetime, timezone
from app.models import CommitteeVote, CommitteeVoteChoice, User, UserRole, DecisionStatus
from app.services import audit_service


def get_votes_for_application(db, application_id: int) -> list[CommitteeVote]:
    """All votes cast on one application so far."""
    return db.query(CommitteeVote).filter_by(application_id=application_id).all()


def has_voted(db, application_id: int, voter_id: int) -> bool:
    """
    Whether this specific member has already voted on this application.
    Used to render the UI correctly (their own vote locked/hidden) and to
    reject a resubmission before it reaches the database.
    """
    return (
        db.query(CommitteeVote)
        .filter_by(application_id=application_id, voter_id=voter_id)
        .first()
        is not None
    )


def _active_committee_member_count(db) -> int:
    """
    How many active committee_member accounts currently exist.

    Deliberately counts active members generically rather than hardcoding a
    number. The spec says the system calculates the committee outcome once
    enough votes are in — using the real account count means the rule stays
    correct as committee membership changes, without a code edit each time.
    """
    return db.query(User).filter_by(role=UserRole.COMMITTEE_MEMBER, is_active=True).count()


def cast_vote(db, application_id: int, voter_id: int, vote: CommitteeVoteChoice) -> CommitteeVote:
    """
    Records one member's vote. Raises ValueError if voting is closed for this
    application, or if this member has already voted — votes are permanent,
    not editable, per the finalised spec ("their vote becomes locked; they
    cannot vote again").

    Both checks happen here, in the service, not just in the frontend UI —
    point 6 of the spec ("the backend should be responsible for recording
    votes, not just React state") means the backend must be the actual
    source of truth for whether a vote can still be cast, not merely a
    passive recipient of whatever the UI allows.
    """
    from app.services import decision_service

    # A convener can decide at any time, including before committee voting
    # has started. If they have, voting is closed — enforced here rather
    # than only in the UI, since hiding a button does not stop a direct API
    # call. UNDER_REVIEW does NOT close voting: it means "a human decision
    # is still needed", which is exactly what voting produces.
    latest_decision = decision_service.get_latest_decision(db, application_id)
    if latest_decision is not None and latest_decision.decision_status != DecisionStatus.UNDER_REVIEW:
        raise ValueError(
            "A final decision has already been recorded for this application. Voting is closed."
        )

    if has_voted(db, application_id, voter_id):
        raise ValueError("You have already voted on this application. Votes cannot be changed.")

    committee_vote = CommitteeVote(
        application_id=application_id,
        voter_id=voter_id,
        vote=vote,
        voted_at=datetime.now(timezone.utc),
    )
    db.add(committee_vote)
    db.flush()
    audit_service.log_change(
        db, "CommitteeVote", committee_vote.id, "create", None, vote.value, voter_id,
    )

    # ADDED: a first vote moves the Status column from Applied to Reviewed.
    from app.services import application_service
    application_service.sync_status(db, application_id, voter_id)

    return committee_vote


def check_and_record_outcome(db, application_id: int, recorded_by: int | None = None):
    """
    Once enough votes are in, the outcome is calculated automatically, not
    by a convener manually clicking a button afterward.

    "Enough" means every currently-active committee member has voted (see
    _active_committee_member_count). Deliberately re-checked from the real
    account count each time this runs, rather than cached, so a member
    deactivated mid-review doesn't leave a vote permanently waiting on
    someone who can no longer participate.

    Called by the router immediately after cast_vote() succeeds — so the
    LAST vote to complete the quorum is also the one that triggers this.
    Returns the AdmissionDecision if the outcome was just decided, or
    None if still waiting on more votes.

    Majority rule: simple majority of votes cast (accept > reject → accept;
    reject > accept → reject). With an even number of active members, a tie
    is possible — recorded as UNDER_REVIEW rather than guessing, since the
    system has no tiebreak rule specified.
    """
    from app.services import decision_service

    # CHANGED: only votes from members who are still active count. Before,
    # a vote from a member deactivated since voting still counted toward
    # the (smaller) quorum, so the outcome could be decided with a member's
    # vote missing.
    active_ids = {
        user_id for (user_id,) in
        db.query(User.id).filter_by(role=UserRole.COMMITTEE_MEMBER, is_active=True)
    }
    votes = [v for v in get_votes_for_application(db, application_id) if v.voter_id in active_ids]
    required = len(active_ids)

    if len(votes) < required:
        return None  # still waiting on more members

    accept_count = sum(1 for v in votes if v.vote == CommitteeVoteChoice.ACCEPT)
    reject_count = sum(1 for v in votes if v.vote == CommitteeVoteChoice.REJECT)

    if accept_count > reject_count:
        outcome = DecisionStatus.ACCEPTED
    elif reject_count > accept_count:
        outcome = DecisionStatus.REJECTED
    else:
        outcome = DecisionStatus.UNDER_REVIEW  # tie — no tiebreak rule specified

    return decision_service.record_decision(
        db, application_id, outcome, "committee_vote", None, recorded_by,
    )
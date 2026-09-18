"""
app/routers/committee_votes.py

Committee voting endpoints. Only committee members can vote; conveners and
admins can view the vote tally.

See committee_vote_service.py for the full rules this implements (vote
locking, quorum-based outcome calculation).
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import CommitteeVoteChoice
from app.services import committee_vote_service

router = APIRouter(prefix="/api/committee-votes", tags=["committee-votes"])


@router.get("/application/{application_id}")
def get_votes(
    application_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    All votes cast on an application so far, plus whether the CURRENT user
    has already voted — the frontend needs this to lock its own vote UI
    without a second call.

    No response_model: this is a composite dict (votes + a per-user flag),
    not a single ORM object.
    """
    votes = committee_vote_service.get_votes_for_application(db, application_id)
    return {
        "application_id": application_id,
        "votes": [
            {
                "voter_id": v.voter_id,
                "voter_name": v.voter.full_name,
                "vote": v.vote.value,
                "voted_at": v.voted_at,
            }
            for v in votes
        ],
        "current_user_has_voted": committee_vote_service.has_voted(
            db, application_id, current_user.id
        ),
    }


# FIXED: this decorator was duplicated, registering the same route twice and
# producing a "Duplicate Operation ID cast_vote" warning in the OpenAPI schema
# (and two identical entries in /api/docs).
@router.post("/application/{application_id}", status_code=status.HTTP_201_CREATED)
def cast_vote(
    application_id: int,
    vote: CommitteeVoteChoice,
    db: Session = Depends(get_db),
    # CHANGED: was require_permission("record_decision") — that permission
    # now belongs only to conveners/admins for direct decisions. Voting has
    # its own dedicated permission, held by committee_member.
    current_user=Depends(require_permission("cast_vote")),
):
    """
    Cast a vote on an application. Permanent once submitted — a second call
    from the same member on the same application is rejected (see
    committee_vote_service.cast_vote).

    Gated on "record_decision" (per user_service.PERMISSIONS, held by
    committee_member, convener, and admin) rather than a vote-specific
    permission — committee members already hold this permission for
    recording decisions directly, and a vote is a step toward exactly that.

    If this vote completes the quorum (every active committee member has now
    voted), an AdmissionDecision is recorded automatically in the same
    request — the caller doesn't need a second call to find out the outcome,
    it comes back in this response when applicable.
    """
    try:
        committee_vote = committee_vote_service.cast_vote(
            db, application_id, current_user.id, vote,
        )

        decision = committee_vote_service.check_and_record_outcome(
            db, application_id, recorded_by=current_user.id,
        )

        db.commit()

        return {
            "vote_recorded": True,
            "vote": committee_vote.vote.value,
            "outcome_decided": decision is not None,
            "decision_status": decision.decision_status.value if decision else None,
        }
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not record your vote. Please try again.",
        )
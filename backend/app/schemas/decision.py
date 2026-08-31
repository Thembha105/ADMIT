#Themba Shongwe
#SHNTHE021

"""
schemas/decision.py
 
Pydantic schemas for AdmissionDecision — used by the Decisions page.
 
Note: an Application can have multiple decisions over time (see AdmissionDecision's
docstring in models.py — e.g. a decision gets revisited when new marks arrive or
criteria change). So "create" here always means "record a new decision," never
"update an existing one" — there's no DecisionUpdate, decisions aren't edited in place.
"""
 
from datetime import datetime
from pydantic import BaseModel
from app.models import DecisionStatus
 
 
class DecisionBase(BaseModel):
    """
    Shared fields between create and response — everything a convener/admin
    actually provides when recording a decision, and everything shown back later.
    Named DecisionBase (not Decision/AdmissionDecision) to avoid colliding with
    the SQLAlchemy class of the same name in models.py.
    """
    application_id: int  # FK to Application — which application this decision is for
 
    decision_status: DecisionStatus  # under_review / conditionally_accepted / accepted / rejected
 
    # Optional context fields — not every decision needs all of these filled in
    decision_type: str | None = None  # e.g. "automated", "manual", "committee_vote" (free text, not an enum in models.py)
    decision_reason: str | None = None  # e.g. "ranked #3, average 75.67" — can also hold a
    # free-text committee vote summary like "2-1 majority to accept" (see committee-voting
    # scope decision: votes aren't stored as structured per-member data, just this field)
    condition_text: str | None = None  # e.g. "conditional on final transcript"
 
 
class DecisionCreate(DecisionBase):
    """
    What gets sent to record a new decision.
    Identical to DecisionBase — no extra fields, because decision_date and
    exported_at are both server-controlled, not client-set:
      - decision_date defaults to "now" the moment the row is created
      - exported_at only gets set later, when the Decisions export actually runs —
        never at the point the decision itself is recorded
    """
    pass
 
 
class DecisionResponse(DecisionBase):
    """
    What the API sends back when reading a decision.
    Adds the two server-controlled timestamp fields on top of DecisionBase.
    """
    id: int  # server-assigned, never sent by the client
 
    decision_date: datetime  # when this decision was made
    exported_at: datetime | None = None  # when (if ever) this was included in an export to ASR — null until export runs
 
    class Config:
        from_attributes = True  # lets this be built straight from a SQLAlchemy AdmissionDecision row
 
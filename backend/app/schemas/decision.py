#Themba Shongwe
#SHNTHE021

"""
schemas/decision.py
 
Pydantic schemas for AdmissionDecision — used by the Decisions page.
 
Each application has one decision, recorded (or replaced) with DecisionCreate
— POST /api/decisions/ — so there is no separate DecisionUpdate schema.
"""
 
from datetime import datetime
from pydantic import BaseModel
 
 
class DecisionBase(BaseModel):
    """
    Shared fields between create and response — everything a convener/admin
    actually provides when recording a decision, and everything shown back later.
    Named DecisionBase (not Decision/AdmissionDecision) to avoid colliding with
    the SQLAlchemy class of the same name in models.py.
    """
    application_id: int  # FK to Application — which application this decision is for
 
    # CHANGED: the decision in ASR's own words, e.g. "Firm Offer" or
    # "Conditional Offer: Change application from CSC05 to CSC06" — stored as
    # sent and exported unchanged.
    decision_status: str
 
    # Optional context fields — not every decision needs all of these filled in
    decision_type: str | None = None  # e.g. "automated", "manual", "committee_vote" (free text, not an enum in models.py)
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
 
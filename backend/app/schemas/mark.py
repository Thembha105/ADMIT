#Themba Shongwe
#SHNTHE021

"""
schemas/mark.py
 
Pydantic schemas for Mark — used by Applicant Details (view/verify marks) and
Import (creating marks in bulk via import_service).
 
Mark is a consolidated table for both UCT and external sources (see models.py
docstring on Mark for why). That's why several fields below are nullable:
UCT marks populate course_id, external marks populate course_name/
prev_institution/equivalency_adjustment, and neither pathway populates both.
"""

from app.models import MarkSource,MarkStatus
from pydantic import BaseModel, Field

class MarkBase(BaseModel):
    """
    Shared fields between create and response. Everything here is needed in
    BOTH directions — created by a client/import AND shown back in a response —
    which is why none of this is split off into MarkCreate only.
    """

    applicant_id : int
    source : MarkSource # "uct" or "external"
    course_id : str | None = None # UCT-only field. Optional because external marks never populate this.
    mark : float

     # External-only fields. Optional because UCT marks never populate these.
    course_name : str | None = None # student's course name from their transcript
    prev_institution : str | None = None   
    equivalency_adjustment : float | None = None 

class MarkCreate(MarkBase):
    """
    What gets sent to create a mark (manually, or via import_service).
    `verified` and `status` are deliberately NOT settable by the client — the
    service decides them (typed-in marks are stored as verified, see
    mark_service.add_mark).

    CHANGED: the mark must be a percentage from 0 to 100, and an equivalency
    factor must be positive — a typo like 750 is refused with a 422 instead
    of being stored and averaged.
    """
    mark: float = Field(ge=0, le=100)
    equivalency_adjustment: float | None = Field(default=None, gt=0)

class MarkResponse(MarkBase):
    """
    What the API sends back when reading a mark.
    Adds the two fields the client is NOT allowed to set (id, verified, status)
    but DOES need to see when displaying a mark's current state.
    """
    id : int #identifier
    verified : bool
    status : MarkStatus | None = None 


    class Config:
        from_attributes = True


class CourseMarkEntry(BaseModel):
    """
    ADDED: body for entering one course mark on the Marks screen.
    null clears the mark. Range-checked here so a typo like 750 is refused
    before it reaches the database.
    """
    mark: float | None = Field(default=None, ge=0, le=100)

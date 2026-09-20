#Themba Shongwe
#SHNTHE021

"""
schemas/program.py
 
Pydantic schemas for Program — needed by Criteria (which program these
thresholds belong to), Applicants list (program filter), and Dashboard.
 
Note: Program-Convener is 1:M (one convener per program — see models.py),
so convener_id is a single nullable FK here, not a list.
"""
 
from datetime import datetime
from pydantic import BaseModel
 
 
class ProgramBase(BaseModel):
    """Shared fields between create and response."""
    name: str  # e.g. "CS Honours"
    code: str  # e.g. "CSC3003S" — unique per program
    convener_id: int | None = None  # nullable in models.py — a program can exist before a convener is assigned
    is_active: bool = True  # is admission currently open for this program?
 
 
class ProgramCreate(ProgramBase):
    """
    What gets sent to create a new program. Identical to ProgramBase — no extra
    fields, since id/created_at are both server-controlled.
 
    Note: given the project is currently scoped to a single active programme
    (CS Honours), this may end up rarely/never called in practice — flagged
    as an open question earlier (does program_service need full CRUD, or
    should it stay read-only for now?).
    """
    pass
 
 
class ProgramUpdate(BaseModel):
    """
    ADDED: body for PATCH /api/programs/{id}. Every field is optional and only
    the fields actually sent are changed — so renaming a programme no longer
    needs its code too, and can't silently switch is_active back to True.
    """
    name: str | None = None
    code: str | None = None
    convener_id: int | None = None
    is_active: bool | None = None


class ProgramResponse(ProgramBase):
    """What the API sends back when reading a program."""
    id: int  # server-assigned, never sent by the client
    created_at: datetime
 
    class Config:
        from_attributes = True  # lets this be built straight from a SQLAlchemy Program row
 
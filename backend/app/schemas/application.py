#Themba Shongwe
#SHNTHE021

"""
schemas/application.py
 
Pydantic schemas for Application — the link between Applicant and Program,
carrying its own lifecycle (status, is_late) separate from the applicant's
identity. Needed by Applicants list, Applicant Details, and Decisions
(AdmissionDecision.application_id points here, not directly at Applicant —
because one applicant can have multiple applications across programs).
"""
 
from datetime import datetime
from pydantic import BaseModel
from app.models import ApplicationStatus
 
 
class ApplicationBase(BaseModel):
    """
    Shared identity fields — who applied, to which program.
    Deliberately does NOT include status or is_late here: those are not
    something a client sets when creating an application. status starts at
    APPLIED automatically (see models.py default), and is_late must be
    computed by service logic (Application Date vs. a cutoff), never
    client-supplied — same reasoning as verified/status on Mark.
    """
    applicant_id: int  # FK to Applicant
    program_id: int  # FK to Program
 
 
class ApplicationCreate(ApplicationBase):
    """
    What gets sent to create a new application (e.g. during import_service's
    ASR processing, or a manual application entry). Identical to
    ApplicationBase — status/is_late are set by the service, not the client.
    """
    pass
 
 
class ApplicationResponse(ApplicationBase):
    """What the API sends back when reading an application."""
    id: int  # server-assigned, never sent by the client
 
    status: ApplicationStatus  # applied / reviewed / ready_to_register
    is_late: bool  # computed by service logic, not raw import data — see models.py comment on this field
 
    created_at: datetime
    updated_at: datetime | None = None  # null until the first update after creation
 
    class Config:
        from_attributes = True  # lets this be built straight from a SQLAlchemy Application row
 
 
class ApplicationStatusUpdate(BaseModel):
    """
    Minimal schema for advancing an application's status (e.g. applied -> reviewed).
    Kept separate from ApplicationCreate/Response for the same reason mark
    verification got its own action instead of living in MarkCreate: a status
    change is a distinct, deliberate action, not something bundled into a
    general update.
    """
    status: ApplicationStatus
 
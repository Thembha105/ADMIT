#Themba Shongwe
#SHNTHE021

"""
schemas/applicant.py

Pydantic schemas for Applicant — used by the Applicants list, Applicant
Details, and Import pages. This file was referenced by app/routers/applicants.py
but never built in any prior session; written here directly against the real
Applicant model in models.py (not the router's docstring examples, which are
illustrative, not authoritative).
"""

from datetime import datetime
from pydantic import BaseModel
from app.models import ApplicantPathway


class ApplicantBase(BaseModel):
    """Shared identity fields between create and response."""
    student_number: str
    first_name: str
    last_name: str
    email: str | None = None
    source: ApplicantPathway
    institution: str | None = None  # CSC06 (external) applicants only


class ApplicantCreate(ApplicantBase):
    """
    What gets sent to manually register a new applicant.
    Identical to ApplicantBase — screening fields (has_min_viable_marks etc.)
    and motivation fields are NOT settable at creation; they're populated
    later by import_service (screening, from ITApplicationProcessing) or by
    the Motivations bulk import — never by hand at creation time.
    """
    pass


class ApplicantUpdate(BaseModel):
    """
    Partial update for editable fields only.
    Deliberately excludes student_number and source — both come from import
    data and are never client-editable (see applicant_service.update_applicant's
    docstring, which enforces this same rule at the service layer; this schema
    is the first line of enforcement, at the API boundary).
    """
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    institution: str | None = None
    motivation_text: str | None = None
    motivation_included_in_review: bool | None = None


class ApplicantResponse(ApplicantBase):
    """What the API sends back when reading an applicant (lightweight — no marks/applications)."""
    id: int

    has_min_viable_marks: bool | None = None
    correct_prev_degree: bool | None = None
    degree_completed: bool | None = None

    motivation_text: str | None = None
    motivation_submitted_at: datetime | None = None
    motivation_included_in_review: bool = False

    created_at: datetime

    class Config:
        from_attributes = True
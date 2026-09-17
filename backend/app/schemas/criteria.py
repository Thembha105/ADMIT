#Themba Shongwe
#SHNTHE021

"""
schemas/criteria.py

Pydantic schemas for Criteria — used by the Criteria page.

CHANGED: Criteria is now scoped per (program_id, source), not per program_id
alone. CSC05 (internal) and CSC06 (external/IT) are two pathways into the same
programme and are held to different admission standards, per the client brief
("criteria vary by applicant institution and programme"). So every schema here
carries the pathway, and a programme has TWO criteria rows rather than one.
"""

from pydantic import BaseModel
from app.models import ApplicantPathway


class CriteriaBase(BaseModel):
    """
    Fields shared by both the request (Create) and response (Response) shapes.

    Named CriteriaBase, not Criteria — models.py already has a SQLAlchemy class
    called Criteria, so reusing that name here would collide on import.
    """

    program_id: int
    # ADDED: which applicant pathway these thresholds apply to. Required —
    # there is no longer a programme-wide default, so a client must say which
    # pathway it means (see the criteria-per-pathway migration).
    source: ApplicantPathway
    threshold_accept: float  # minimum average to automatically accept
    threshold_reject: float  # maximum average below which to automatically reject
    # Course-inclusion rule, e.g. {"included_courses": ["CSC2001F", "CSC2002S"]}.
    # Courses are either included or not — there is no per-course weighting, so
    # included courses count equally (see mark_service.get_included_courses).
    # null means "count every verified mark".
    weighting_rules: dict | None = None


class CriteriaCreate(CriteriaBase):
    """
    What a convener sends to set criteria for one pathway of their programme.
    Identical to CriteriaBase — the client should never set `id` (server-
    assigned) or the audit fields (set_by_id, created_at, updated_at), which
    come from the authenticated user and the database.
    """
    pass


class CriteriaUpdate(BaseModel):
    """
    ADDED: a proper partial-update schema.

    The PATCH endpoint previously reused CriteriaCreate, which forced a client
    to resend every field on every update — a convener changing only
    threshold_accept still had to supply threshold_reject and weighting_rules,
    or Pydantic rejected the request. criteria_service.update_criteria() has
    always supported partial updates internally; this schema is what finally
    exposes that over HTTP.

    program_id and source are deliberately absent: both are path parameters
    identifying WHICH criteria row to update, not values that can be changed.
    Allowing them in the body would let a client move a row to another
    programme or pathway mid-update.
    """
    threshold_accept: float | None = None
    threshold_reject: float | None = None
    weighting_rules: dict | None = None


class CriteriaResponse(CriteriaBase):
    """What the API sends back when reading criteria."""
    id: int

    class Config:
        from_attributes = True  # build directly from a SQLAlchemy Criteria row
#Themba Shongwe
#SHNTHE021

"""
schemas/criteria.py
 
Pydantic schemas for Criteria — used by the Criteria page.
 
Note: Criteria has a unique constraint per program (one row per program_id) in
models.py, so in practice CriteriaCreate is really "set thresholds for a program
that doesn't have any yet" and would usually only be hit once per program.
"""

from pydantic import BaseModel


class CriteriaBase(BaseModel):
    """
    Fields shared by both the request (Create) and response (Response) shapes.
    Named CriteriaBase, not Criteria — models.py already has a SQLAlchemy class
    called Criteria, so reusing that name here would collide on import. This is only done
    if the applicant has the Minimum viable marks
    """

    program_id: int 
    threshold_accept: float #Minimum average to automatically accept a student
    threshold_reject: float #Maximum average to automatically reject a student
    weighting_rules: dict | None = None

class CriteriaCreate(CriteriaBase):
    """
    This is what a convener sends to set/update criteria for their program.
    Currently identical to CriteriaBase — no extra fields needed yet, since the
    client should never set `id` (server-assigned) or any audit fields
    (set_by_id, created_at, updated_at — those come from the request's
    authenticated user + the DB, not the request body).
    """
    pass


class CriteriaResponse(CriteriaBase):
    """
    What the API sends back when reading criteria.
    id` is the only field added beyond CriteriaBase, since program_id/
    thresholds/weighting_rules are the same in both directions.
    """
    id : int

    class Config: 
        from_attributes = True # lets this be built straight from a SQLAlchemy Criteria row
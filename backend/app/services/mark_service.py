

"""
mark_service.py
 
Mark CRUD + verification workflow. Used by Applicant Details (view/verify
individual marks) and indirectly by ranking_engine — per the original doc's
own design note: "the ranking engine only calls mark_service.get_verified_marks()
— this guarantees an unverified mark never influences a ranking decision, even
if the UI gets out of sync." That guarantee is why get_verified_marks() filters
strictly on status == VERIFIED, not on the boolean `verified` flag alone —
status is the more complete signal (rejected marks have verified=False too,
but so does a mark nobody's looked at yet; status distinguishes the two).
 
Note: import_service has its own _upsert_mark() helper that duplicates some
of add_mark()'s upsert logic, for the same reason applicant_service flagged —
known overlap between bulk-import and manual-entry paths, not resolved here.
"""
 
from app.models import Mark, MarkSource, MarkStatus
from app.services import audit_service
 
 
def add_mark(
    db,
    applicant_id: int,
    source: MarkSource,
    mark: float,
    course_id: str | None = None,
    course_name: str | None = None,
    prev_institution: str | None = None,
    equivalency_adjustment: float | None = None,
    created_by: int | None = None,
) -> Mark:
    """
    Adds a mark manually (e.g. an admin correcting/entering one from Applicant
    Details, as opposed to bulk import). Always starts at PENDING_VERIFICATION
    — a mark can never be created already verified, matching the same rule
    enforced in schemas/mark.py (verified/status excluded from MarkCreate).
    """
    new_mark = Mark(
        applicant_id=applicant_id,
        source=source,
        mark=mark,
        course_id=course_id,
        course_name=course_name,
        prev_institution=prev_institution,
        equivalency_adjustment=equivalency_adjustment if equivalency_adjustment is not None else 1.0,
        verified=False,
        status=MarkStatus.PENDING_VERIFICATION,
    )
    db.add(new_mark)
    db.flush()
    audit_service.log_change(db, "Mark", new_mark.id, "create", None, mark, created_by)
    return new_mark
 
 
def verify_mark(db, mark_id: int, new_status: MarkStatus, verified_by: int) -> Mark:
    """
    Moves a mark from pending_verification to verified or rejected.
    This is the ONLY function that should ever change verified/status —
    add_mark() always starts a mark unverified, on purpose (see above).
    """
    mark = db.query(Mark).get(mark_id)
    if mark is None:
        raise ValueError(f"No mark found with id {mark_id}")
 
    old_status = mark.status
    mark.status = new_status
    mark.verified = new_status == MarkStatus.VERIFIED
 
    audit_service.log_change(db, "Mark", mark.id, "status", old_status, new_status, verified_by)
    return mark
 
 
def get_verified_marks(db, applicant_id: int) -> list[Mark]:
    """
    Returns only marks with status == VERIFIED for this applicant.
    This is the sole read path ranking_engine should use — see module
    docstring for why status (not just the verified boolean) is the filter.
    """
    return db.query(Mark).filter_by(applicant_id=applicant_id, status=MarkStatus.VERIFIED).all()
 
 
def calculate_average(db, applicant_id: int) -> float | None:
    """
    Simple unweighted average of this applicant's verified marks.
    Returns None if there are no verified marks yet (not 0 — an applicant
    with zero verified marks isn't the same as one who scored zero).
 
    Note: Criteria.weighting_rules exists for a WEIGHTED average, but its
    shape isn't defined yet (see schemas/criteria.py — kept as a loose dict
    until ranking_engine specifies what it actually needs). This function
    deliberately does the simple unweighted version for now; ranking_engine
    is the natural place to apply weighting_rules on top of this, once that's
    decided, rather than baking a guessed-at weighting scheme in here.
    """
    verified = get_verified_marks(db, applicant_id)
    if not verified:
        return None
    return sum(m.mark * m.equivalency_adjustment for m in verified) / len(verified)
 













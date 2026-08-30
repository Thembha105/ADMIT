"""
criteria_service.py
 
Manages admission thresholds per program. Convener-only (enforced by the
router via user_service.check_permission — this service doesn't check
permissions itself, matching the pattern where auth is the router's job).
 
Note: the original doc's example for this service referenced an
applicant_source parameter on Criteria — that's stale. The settled Criteria
model has ONE row per program_id (unique constraint), not split by CSC05/
CSC06 pathway. Built against the real model here, not the doc's example.
 
audit_service.log_change() signature used throughout:
    log_change(db, table_name, record_id, field_changed, old_value, new_value, changed_by)
"""
 
from app.models import Criteria
from app.services import audit_service
 
 
def get_criteria(db, program_id: int) -> Criteria | None:
    """Fetch the (single) criteria row for a program, or None if not yet set."""
    return db.query(Criteria).filter_by(program_id=program_id).first()
 
 
def validate_criteria(threshold_accept: float, threshold_reject: float) -> None:
    """
    Raises ValueError if the thresholds don't make sense together.
    Called by both create_criteria and update_criteria so the same rule
    can't be bypassed by going through one path but not the other.
    """
    if threshold_reject >= threshold_accept:
        raise ValueError(
            f"threshold_reject ({threshold_reject}) must be lower than "
            f"threshold_accept ({threshold_accept}) — otherwise nothing falls "
            f"into the 'borderline, needs committee review' range."
        )
 
 
def create_criteria(
    db,
    program_id: int,
    threshold_accept: float,
    threshold_reject: float,
    weighting_rules: dict | None,
    created_by: int,
) -> Criteria:
    """
    Creates the criteria row for a program. Raises ValueError (not a raw DB
    constraint error) if criteria already exists for this program — the
    unique constraint on Criteria.program_id would catch it anyway, but
    checking here first gives a clean, catchable error instead of an
    IntegrityError leaking up to the router.
    """
    validate_criteria(threshold_accept, threshold_reject)
 
    if get_criteria(db, program_id) is not None:
        raise ValueError(f"Criteria already exists for program {program_id} — use update_criteria instead.")
 
    criteria = Criteria(
        program_id=program_id,
        threshold_accept=threshold_accept,
        threshold_reject=threshold_reject,
        weighting_rules=weighting_rules,
        set_by_id=created_by,
    )
    db.add(criteria)
    db.flush()  # get criteria.id without committing — router commits
 
    for field_name, value in {
        "threshold_accept": threshold_accept,
        "threshold_reject": threshold_reject,
        "weighting_rules": weighting_rules,
    }.items():
        audit_service.log_change(db, "Criteria", criteria.id, field_name, None, value, created_by)
 
    return criteria
 
 
def update_criteria(
    db,
    program_id: int,
    threshold_accept: float | None = None,
    threshold_reject: float | None = None,
    weighting_rules: dict | None = None,
    updated_by: int = None,
) -> Criteria:
    """
    Partial update — only fields actually passed get changed. Each changed
    field is logged individually (not "criteria was updated" as one vague
    entry), so the audit trail shows exactly what a convener changed.
    """
    criteria = get_criteria(db, program_id)
    if criteria is None:
        raise ValueError(f"No criteria exists yet for program {program_id} — use create_criteria instead.")
 
    # Validate using whichever values will be in effect after this update —
    # not just the ones being changed, since a partial update to only one
    # threshold could still create an invalid accept/reject pair.
    new_accept = threshold_accept if threshold_accept is not None else criteria.threshold_accept
    new_reject = threshold_reject if threshold_reject is not None else criteria.threshold_reject
    validate_criteria(new_accept, new_reject)
 
    updates = {
        "threshold_accept": threshold_accept,
        "threshold_reject": threshold_reject,
        "weighting_rules": weighting_rules,
    }
    for field_name, new_value in updates.items():
        if new_value is not None and getattr(criteria, field_name) != new_value:
            audit_service.log_change(
                db, "Criteria", criteria.id, field_name, getattr(criteria, field_name), new_value, updated_by,
            )
            setattr(criteria, field_name, new_value)
 
    return criteria
 
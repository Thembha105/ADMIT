#Themba Shongwe
#SHNTHE021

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


def recalculate_all_decisions(db, program_id: int, triggered_by: int | None = None) -> list:
    """
    Re-runs classification for every application in this program against the
    (just-updated) criteria, and records a new AdmissionDecision wherever the
    classification changed. Called by the criteria router right after
    update_criteria() — changing a threshold can silently invalidate every
    prior "accepted"/"rejected" call, so this makes that re-evaluation
    automatic rather than relying on someone remembering to re-run it by hand.

    Only ADDS a decision when the classification differs from the current
    latest one — an application whose average was never close to the old
    threshold and isn't close to the new one either gets no new decision
    row, keeping the AdmissionDecision history meaningful rather than one
    new entry per application on every threshold tweak.

    Local imports (not at module top) because ranking_service and
    decision_service both import criteria_service already — importing them
    back at module load time would be a circular import. Deferring the
    import to call time breaks the cycle since by then all modules have
    finished loading.
    """
    from app.services import application_service, decision_service, ranking_service
    from app.models import DecisionStatus

    applications = application_service.list_applications(db, program_id=program_id)
    updated = []

    classification_to_status = {
        "accept": DecisionStatus.ACCEPTED,
        "reject": DecisionStatus.REJECTED,
        "borderline": DecisionStatus.UNDER_REVIEW,
    }

    for application in applications:
        classification = ranking_service.classify_applicant(db, application.applicant_id, program_id)
        new_status = classification_to_status.get(classification)
        if new_status is None:
            continue  # no_criteria / no_verified_marks — nothing to record yet

        latest = decision_service.get_latest_decision(db, application.id)
        if latest is not None and latest.decision_status == new_status:
            continue  # unchanged — don't add a redundant decision row

        decision = decision_service.record_decision(
            db, application.id, new_status, "automated",
            f"recalculated after criteria change (classification: {classification})",
            None, triggered_by,
        )
        updated.append(decision)

    return updated


def get_ranking_preview(db, program_id: int) -> dict:
    """
    Shows a convener what different thresholds WOULD do, before committing to
    one — backs the "ranking preview" panel on the Criteria page. Sweeps a
    fixed set of candidate thresholds rather than every possible value; a
    convener picking a threshold cares about a handful of round numbers
    (70, 72, 75...), not a continuous curve.
    """
    from app.services import application_service, mark_service

    applications = application_service.list_applications(db, program_id=program_id)
    applicant_ids = [a.applicant_id for a in applications]

    averages = [
        avg for avg in (mark_service.calculate_average(db, aid) for aid in applicant_ids)
        if avg is not None
    ]

    if not averages:
        return {
            "average_min": None, "average_max": None,
            "applicants_total": len(applicant_ids), "thresholds": [],
        }

    candidate_thresholds = sorted({round(t, 1) for t in
        [min(averages), 60, 65, 70, 72, 75, 80, max(averages)] if min(averages) <= t <= max(averages)})

    threshold_rows = []
    for accept_t in candidate_thresholds:
        reject_t = accept_t - 15  # mirrors the typical accept/reject gap conveners use; adjustable per-program via Criteria itself
        accept_count = sum(1 for a in averages if a >= accept_t)
        reject_count = sum(1 for a in averages if a <= reject_t)
        borderline_count = len(averages) - accept_count - reject_count
        threshold_rows.append({
            "threshold": accept_t,
            "accept_count": accept_count,
            "borderline_count": borderline_count,
            "reject_count": reject_count,
        })

    return {
        "average_min": min(averages),
        "average_max": max(averages),
        "applicants_total": len(applicant_ids),
        "thresholds": threshold_rows,
    }


def get_qualification_summary(db, program_id: int) -> dict | None:
    """
    Counts how many of this program's applicants fall into each
    classification (accept / borderline / reject / not yet rankable) right
    now, against the criteria thresholds actually saved for this program —
    distinct from get_ranking_preview above, which sweeps a set of candidate
    thresholds a convener hasn't committed to yet. This backs the Criteria
    page's "X of Y applicants qualify" summary for the threshold that's
    actually in effect.

    Returns None if no criteria has been set for this program yet — there's
    nothing to summarize an applicant pool against.
    """
    from app.services import application_service, ranking_service

    criteria = get_criteria(db, program_id)
    if criteria is None:
        return None

    applications = application_service.list_applications(db, program_id=program_id)
    applicant_ids = [a.applicant_id for a in applications]
    ranked = ranking_service.rank_applicants(db, program_id, applicant_ids)

    accept_count = sum(1 for r in ranked if r["classification"] == "accept")
    borderline_count = sum(1 for r in ranked if r["classification"] == "borderline")
    reject_count = sum(1 for r in ranked if r["classification"] == "reject")
    not_yet_ranked_count = sum(1 for r in ranked if r["classification"] == "no_verified_marks")

    return {
        "program_id": program_id,
        "threshold_accept": criteria.threshold_accept,
        "threshold_reject": criteria.threshold_reject,
        "applicants_total": len(applicant_ids),
        "accept_count": accept_count,
        "borderline_count": borderline_count,
        "reject_count": reject_count,
        "not_yet_ranked_count": not_yet_ranked_count,
    }
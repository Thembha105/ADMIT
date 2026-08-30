"""
decision_service.py
 
Records AdmissionDecision entries. An Application can have multiple decisions
over time (see AdmissionDecision's docstring in models.py — decisions get
revisited as new marks arrive or criteria change), so there's deliberately no
"update a decision" function here — recording a decision always means adding
a new one, matching schemas/decision.py's design (no DecisionUpdate schema).
"""
 
from datetime import datetime, timezone
from app.models import AdmissionDecision, DecisionStatus
from app.services import audit_service
 
 
def record_decision(
    db,
    application_id: int,
    decision_status: DecisionStatus,
    decision_type: str | None,
    decision_reason: str | None,
    condition_text: str | None,
    created_by: int,
) -> AdmissionDecision:
    """
    Records a new decision for an application. decision_reason is where a
    committee vote summary lives as free text (e.g. "2-1 majority to accept")
    — per the settled committee-voting scope decision, there's no structured
    per-member vote data, just this field.
    """
    decision = AdmissionDecision(
        application_id=application_id,
        decision_status=decision_status,
        decision_type=decision_type,
        decision_reason=decision_reason,
        condition_text=condition_text,
        decision_date=datetime.now(timezone.utc),
    )
    db.add(decision)
    db.flush()
    audit_service.log_change(db, "AdmissionDecision", decision.id, "create", None, decision_status, created_by)
    return decision
 
 
def get_decisions_for_application(db, application_id: int) -> list[AdmissionDecision]:
    """All decisions for an application, oldest first — shows the full history of re-evaluation."""
    return (
        db.query(AdmissionDecision)
        .filter_by(application_id=application_id)
        .order_by(AdmissionDecision.decision_date.asc())
        .all()
    )
 
 
def get_latest_decision(db, application_id: int) -> AdmissionDecision | None:
    """The most recent decision — what application_service.export_decision_list() uses."""
    decisions = get_decisions_for_application(db, application_id)
    return decisions[-1] if decisions else None
 
 
def mark_exported(db, decision_id: int, exported_by: int) -> AdmissionDecision:
    """
    Sets exported_at when a decision is actually included in a Decisions
    export run. Kept separate from record_decision — exporting happens later,
    as its own deliberate action, not at the moment a decision is first made.
    """
    decision = db.query(AdmissionDecision).get(decision_id)
    if decision is None:
        raise ValueError(f"No decision found with id {decision_id}")
 
    old_exported_at = decision.exported_at
    decision.exported_at = datetime.now(timezone.utc)
    audit_service.log_change(
        db, "AdmissionDecision", decision.id, "exported_at", old_exported_at, decision.exported_at, exported_by,
    )
    return decision
 
#Themba Shongwe
#SHNTHE021

"""
stats_service.py

ADDED: aggregate counts backing the Dashboard page.

Why a separate service rather than adding to an existing one: these stats
span Applicant, Application, and AdmissionDecision, so they don't belong to
any single existing service's table. applicant_service is about one
applicant's CRUD, application_service about one application's lifecycle —
neither owns "counts across the whole programme."

Deliberately uses SQL-level aggregation (COUNT + GROUP BY) rather than
fetching rows and counting in Python. See MANUAL_TESTING_LOG.md Test 12: the
fetch-then-count pattern is what made imports take 25 minutes. A dashboard
that loads on every login is exactly where that mistake would hurt most.
"""

from sqlalchemy import func
from app.models import (
    Applicant,
    Application,
    AdmissionDecision,
    ApplicantPathway,
    ApplicationStatus,
    DecisionStatus,
)


def get_program_stats(db, program_id: int) -> dict:
    """
    Aggregate counts for one programme's admissions cycle.

    Decision counts reflect the LATEST decision per application only. An
    application can accumulate several decisions over time (see
    AdmissionDecision's docstring in models.py — decisions get revisited as
    marks arrive or criteria change), so counting decision rows directly
    would count the same applicant multiple times and inflate every total.
    """
    # Query 1 — applications grouped by lifecycle status.
    status_rows = (
        db.query(Application.status, func.count(Application.id))
        .filter(Application.program_id == program_id)
        .group_by(Application.status)
        .all()
    )
    status_counts = {status: count for status, count in status_rows}
    total = sum(status_counts.values())

    # Query 2 — applicants grouped by pathway (CSC05 internal vs CSC06
    # external). Joined through Application, since pathway lives on Applicant
    # but "which applicants are in this programme" is an Application fact.
    pathway_rows = (
        db.query(Applicant.source, func.count(Applicant.id))
        .join(Application, Application.applicant_id == Applicant.id)
        .filter(Application.program_id == program_id)
        .group_by(Applicant.source)
        .all()
    )
    pathway_counts = {source: count for source, count in pathway_rows}

    # Query 3 — every decision for this programme, newest first. Reduced to
    # one-per-application in memory (see docstring above). Fetching and
    # deduping is correct here rather than aggregating in SQL: "latest row
    # per group" needs a window function or correlated subquery, which is
    # more complexity than this volume justifies.
    decisions = (
        db.query(AdmissionDecision.application_id, AdmissionDecision.decision_status)
        .join(Application, Application.id == AdmissionDecision.application_id)
        .filter(Application.program_id == program_id)
        .order_by(AdmissionDecision.decision_date.desc())
        .all()
    )
    latest_by_application: dict[int, DecisionStatus] = {}
    for application_id, decision_status in decisions:
        latest_by_application.setdefault(application_id, decision_status)

    decision_counts: dict[DecisionStatus, int] = {}
    for decision_status in latest_by_application.values():
        decision_counts[decision_status] = decision_counts.get(decision_status, 0) + 1

    return {
        "total": total,
        "internal": pathway_counts.get(ApplicantPathway.CSC05, 0),
        "external": pathway_counts.get(ApplicantPathway.CSC06, 0),
        "applied": status_counts.get(ApplicationStatus.APPLIED, 0),
        "reviewed": status_counts.get(ApplicationStatus.REVIEWED, 0),
        "decision_pending": status_counts.get(ApplicationStatus.DECISION_PENDING, 0),
        "under_review": decision_counts.get(DecisionStatus.UNDER_REVIEW, 0),
        "conditional_offers": decision_counts.get(DecisionStatus.CONDITIONALLY_ACCEPTED, 0),
        "firm_offers": decision_counts.get(DecisionStatus.ACCEPTED, 0),
        "rejected": decision_counts.get(DecisionStatus.REJECTED, 0),
        # Applications with no decision recorded yet — the dashboard's most
        # actionable number ("how much work is left"), and not derivable from
        # the other counts without knowing they're mutually exclusive.
        "no_decision_yet": total - len(latest_by_application),
    }
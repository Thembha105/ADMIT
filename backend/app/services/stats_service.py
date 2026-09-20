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
    CommitteeVote,
)


def get_program_stats(db, program_id: int) -> dict:
    """
    Aggregate counts for one programme's admissions cycle.

    Keys:
      total, internal (CSC05), external (CSC06)
      applied, ready_to_register   — the lifecycle Status column
      reviewed                     — at least one committee vote, but no
                                     decision from the convener yet
      under_review, conditional_offers, firm_offers, rejected
                                   — the Decision column, grouped by how the
                                     ASR wording starts
      no_decision_yet              — no decision recorded at all

    Each application has one decision row (updated in place); the query
    still takes the newest per application, so old data with several rows
    is counted once.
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
        db.query(
            AdmissionDecision.application_id,
            AdmissionDecision.decision_status,
            AdmissionDecision.decision_type,
        )
        .join(Application, Application.id == AdmissionDecision.application_id)
        .filter(Application.program_id == program_id)
        .order_by(AdmissionDecision.decision_date.desc())
        .all()
    )
    latest_by_application: dict[int, str] = {}
    latest_type_by_application: dict[int, str | None] = {}
    for application_id, decision_status, decision_type in decisions:
        latest_by_application.setdefault(application_id, decision_status)
        latest_type_by_application.setdefault(application_id, decision_type)

    # Query 4 — applications in this programme with at least one committee
    # vote. "Reviewed" = voted on by the committee, but the convener has not
    # recorded a final decision yet.
    voted_application_ids = {
        application_id
        for (application_id,) in (
            db.query(CommitteeVote.application_id)
            .join(Application, Application.id == CommitteeVote.application_id)
            .filter(Application.program_id == program_id)
            .distinct()
            .all()
        )
    }
    reviewed = sum(
        1 for application_id in voted_application_ids
        if latest_type_by_application.get(application_id) != "convener_decision"
    )

    # CHANGED: decision_status is ASR wording, which can carry detail after
    # the decision ("Conditional Offer: Change application from CSC05 to
    # CSC06"), so each decision is counted by how its wording starts.
    decision_counts = {"under_review": 0, "conditional_offers": 0, "firm_offers": 0, "rejected": 0}
    for decision_status in latest_by_application.values():
        text = (decision_status or "").strip().lower()
        if text.startswith("firm offer"):
            decision_counts["firm_offers"] += 1
        elif text.startswith("conditional offer"):
            decision_counts["conditional_offers"] += 1
        elif text.startswith("deny"):
            decision_counts["rejected"] += 1
        elif text.startswith("under review"):
            decision_counts["under_review"] += 1

    return {
        "total": total,
        "internal": pathway_counts.get(ApplicantPathway.CSC05, 0),
        "external": pathway_counts.get(ApplicantPathway.CSC06, 0),
        "applied": status_counts.get(ApplicationStatus.APPLIED, 0),
        # CHANGED: applications with at least one committee vote and no final
        # decision from the convener yet (see Query 4).
        "reviewed": reviewed,
        # CHANGED: replaces "decision_pending", which nothing sets any more
        "ready_to_register": status_counts.get(ApplicationStatus.READY_TO_REGISTER, 0),
        "under_review": decision_counts["under_review"],
        "conditional_offers": decision_counts["conditional_offers"],
        "firm_offers": decision_counts["firm_offers"],
        "rejected": decision_counts["rejected"],
        # Applications with no decision recorded yet — the dashboard's most
        # actionable number ("how much work is left"), and not derivable from
        # the other counts without knowing they're mutually exclusive.
        "no_decision_yet": total - len(latest_by_application),
    }
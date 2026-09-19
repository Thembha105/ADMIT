"""
app/routers/stats.py

ADDED: dashboard statistics endpoint.

Why its own router rather than an addition to an existing one: these counts
span Applicant, Application, and AdmissionDecision, so they don't belong
under /api/applicants or /api/decisions — neither owns the whole picture.
Matches stats_service.py's own reasoning for being a separate service.

Read-only. Gated on "view_all", which every role holds — the dashboard is
the landing page after login for admin, convener, and committee alike.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.services import stats_service

# ADDED: matches the pattern already in imports.py — see the except block
# below for why raw exception text no longer reaches the client.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/program/{program_id}")
def get_program_stats(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    """
    Aggregate counts for one programme, backing the Dashboard page.

    Returns:
    {
      "total": 275,
      "internal": 180, "external": 95,
      "applied": 275, "reviewed": 0, "decision_pending": 0,
      "under_review": 0, "conditional_offers": 0,
      "firm_offers": 0, "rejected": 0,
      "no_decision_yet": 275
    }

    No response_model: this is a computed aggregate dict, not an ORM object,
    so there's no schema to map it to. The service returns exactly these
    keys and nothing else, so there's no risk of leaking internal fields.

    Decision counts use the LATEST decision per application only — see
    stats_service.get_program_stats's docstring for why counting raw
    decision rows would double-count.
    """
    try:
        return stats_service.get_program_stats(db, program_id)
    except Exception:
        logger.exception("Dashboard statistics query failed (program_id=%s)", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not load statistics. Please try again.",
        )
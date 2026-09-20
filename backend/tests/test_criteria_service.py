"""
tests/test_criteria_service.py

Tests for criteria_service — per-pathway admission thresholds.

Criteria moved from one row per programme to one row per (programme,
pathway) during this project (see MANUAL_TESTING_LOG.md Test 16) — CSC05
and CSC06 applicants are held to different standards, per the client brief.
These tests exist to lock in the pathway isolation the migration was for:
changing one pathway's criteria must never affect the other's.
"""

import pytest

from app.models import ApplicantPathway
from app.services import criteria_service


# ══════════════════════════════════════════════════════════════════
# validate_criteria — the shared rule both create and update enforce
# ══════════════════════════════════════════════════════════════════

def test_valid_thresholds_pass():
    criteria_service.validate_criteria(threshold_accept=75.0, threshold_reject=60.0)  # no raise


def test_reject_equal_to_accept_is_invalid():
    """
    reject >= accept leaves nothing in the borderline band — no applicant
    could ever need committee review, defeating the whole review workflow.
    """
    with pytest.raises(ValueError):
        criteria_service.validate_criteria(threshold_accept=70.0, threshold_reject=70.0)


def test_reject_above_accept_is_invalid():
    with pytest.raises(ValueError):
        criteria_service.validate_criteria(threshold_accept=60.0, threshold_reject=70.0)


# ══════════════════════════════════════════════════════════════════
# create_criteria / get_criteria
# ══════════════════════════════════════════════════════════════════

def test_create_and_get_criteria(db, program, admin_user):
    created = criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=80.0, threshold_reject=65.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    fetched = criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC05)

    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.threshold_accept == 80.0


def test_get_criteria_returns_none_for_unset_pathway(db, program):
    """A pathway with no criteria yet is a normal state, not an error."""
    assert criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC06) is None


def test_two_pathways_coexist_independently(db, program, admin_user):
    """
    The core guarantee the migration exists for: CSC05 and CSC06 criteria
    for the SAME programme are two separate rows with independent values.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=82.0, threshold_reject=70.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=75.0, threshold_reject=65.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    csc05 = criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC05)
    csc06 = criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC06)

    assert csc05.threshold_accept == 82.0
    assert csc06.threshold_accept == 75.0


def test_create_criteria_rejects_duplicate_for_same_pathway(db, program, admin_user):
    """
    A programme legitimately has TWO criteria rows (one per pathway) — that
    is not a duplicate. A second row for the SAME pathway is.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=80.0, threshold_reject=65.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    with pytest.raises(ValueError):
        criteria_service.create_criteria(
            db, program_id=program.id, source=ApplicantPathway.CSC05,
            threshold_accept=85.0, threshold_reject=60.0,
            weighting_rules=None, created_by=admin_user.id,
        )


def test_get_all_criteria_returns_both_pathways(db, program, admin_user):
    """
    What the Criteria page actually calls — both rows in one query, so the
    page doesn't need two requests to render its two sections.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=82.0, threshold_reject=70.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=75.0, threshold_reject=65.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    rows = criteria_service.get_all_criteria(db, program.id)

    assert len(rows) == 2
    assert {r.source for r in rows} == {ApplicantPathway.CSC05, ApplicantPathway.CSC06}


# ══════════════════════════════════════════════════════════════════
# update_criteria — pathway isolation on write, not just read
# ══════════════════════════════════════════════════════════════════

def test_update_one_pathway_does_not_affect_the_other(db, program, admin_user):
    """
    The scenario actually verified manually in Test 16 (PATCH csc06, csc05
    unchanged) — reproduced here as a fast, repeatable test rather than
    something that only exists as a PowerShell transcript.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=80.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=80.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    criteria_service.update_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC06,
        threshold_accept=70.0, updated_by=admin_user.id,
    )

    csc05 = criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC05)
    csc06 = criteria_service.get_criteria(db, program.id, ApplicantPathway.CSC06)

    assert csc05.threshold_accept == 80.0  # untouched
    assert csc06.threshold_accept == 70.0  # changed


def test_update_criteria_is_a_true_partial_update(db, program, admin_user):
    """
    CriteriaUpdate has all-optional fields specifically so a client can
    change one threshold without resending the other (see schemas/criteria.py
    — this closed a real gap where PATCH used to require every field).
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=80.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    updated = criteria_service.update_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=85.0,  # threshold_reject and weighting_rules omitted
        updated_by=admin_user.id,
    )

    assert updated.threshold_accept == 85.0
    assert updated.threshold_reject == 60.0  # unchanged, not wiped


def test_update_validates_the_resulting_pair_not_just_the_changed_field(db, program, admin_user):
    """
    A partial update that only changes threshold_accept could still produce
    an invalid pair against the EXISTING threshold_reject — validation must
    check the combination that will actually be in effect, not just whether
    the one field being changed looks sane on its own.
    """
    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=80.0, threshold_reject=60.0,
        weighting_rules=None, created_by=admin_user.id,
    )

    with pytest.raises(ValueError):
        # Only lowering accept, but 55 < existing reject (60) — invalid pair.
        criteria_service.update_criteria(
            db, program_id=program.id, source=ApplicantPathway.CSC05,
            threshold_accept=55.0, updated_by=admin_user.id,
        )


def test_update_nonexistent_pathway_raises_valueerror(db, program, admin_user):
    with pytest.raises(ValueError):
        criteria_service.update_criteria(
            db, program_id=program.id, source=ApplicantPathway.CSC06,
            threshold_accept=75.0, updated_by=admin_user.id,
        )


# ══════════════════════════════════════════════════════════════════
# recalculate_all_decisions — a threshold change must re-evaluate
# existing applications, not just apply to future ones
# ══════════════════════════════════════════════════════════════════

def test_updating_threshold_reclassifies_existing_applications(
    db, program, admin_user, make_applicant, make_application, make_mark
, make_uct_marks):
    """
    Confirmed via a debug trace (not just asserted blind): a 65.0 average
    against 70/55 thresholds classifies "borderline" -> DecisionStatus.
    UNDER_REVIEW; lowering the accept bar to 60 then reclassifies the same
    applicant "accept" -> DecisionStatus.ACCEPTED.

    Snapshots before.decision_status as a plain enum VALUE right after the
    first recalculation, not the live ORM object. recalculate_all_decisions
    updates the SAME AdmissionDecision row in place (one row per
    application, by design — see its own docstring) rather than inserting
    a new row each time. Holding onto the object itself would mean `before`
    and `after` end up being the identical SQLAlchemy-identity-mapped
    instance, so reading before.decision_status after the second
    recalculation would silently reflect the row's CURRENT state, not what
    it was when captured — which is exactly what caused this test to fail
    the first time it was written.
    """
    from app.models import DecisionStatus
    from app.services import decision_service

    applicant = make_applicant("RECALC001", source=ApplicantPathway.CSC05)
    application = make_application(applicant)
    make_uct_marks(applicant, 65.0)  # borderline under a 70/55 band

    criteria_service.create_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=70.0, threshold_reject=55.0,
        weighting_rules=None, created_by=admin_user.id,
    )
    criteria_service.recalculate_all_decisions(db, program.id, ApplicantPathway.CSC05, admin_user.id)
    before = decision_service.get_latest_decision(db, application.id)
    before_status = before.decision_status if before is not None else None

    # Lower the accept bar to 60 — 65.0 should now clear it.
    criteria_service.update_criteria(
        db, program_id=program.id, source=ApplicantPathway.CSC05,
        threshold_accept=60.0, updated_by=admin_user.id,
    )
    criteria_service.recalculate_all_decisions(db, program.id, ApplicantPathway.CSC05, admin_user.id)
    after = decision_service.get_latest_decision(db, application.id)

    assert after.decision_status == DecisionStatus.ACCEPTED
    assert before_status == DecisionStatus.UNDER_REVIEW
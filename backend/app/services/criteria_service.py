#Themba Shongwe
#SHNTHE021

"""
criteria_service.py
 
Manages admission thresholds per program. Convener-only (enforced by the
router via user_service.check_permission — this service doesn't check
permissions itself, matching the pattern where auth is the router's job).
 
Criteria are per (programme, pathway): CSC05 (internal) and CSC06 (external)
applicants are held to different standards, so each has its own row and its
own thresholds. Every function here that reads or writes criteria therefore
takes a pathway.

audit_service.log_change() signature used throughout:
    log_change(db, table_name, record_id, field_changed, old_value, new_value, changed_by)
"""

from app.models import Criteria, ApplicantPathway
from app.services import audit_service
 
 
def get_criteria(db, program_id: int, source: ApplicantPathway) -> Criteria | None:
    """
    Fetch the criteria row for one pathway of a programme.

    CHANGED: now takes a pathway. Criteria used to be one row per programme;
    it is now one row per (programme, pathway), since CSC05 (internal) and
    CSC06 (external/IT) applicants are held to different standards — see the
    criteria-per-pathway migration and the client brief.
    """
    return db.query(Criteria).filter_by(program_id=program_id, source=source).first()


def get_all_criteria(db, program_id: int) -> list[Criteria]:
    """
    ADDED: every criteria row for a programme — one per pathway.

    This is what the Criteria page needs: it renders a CSC05 section and a
    CSC06 section together, so fetching them one at a time would mean two
    requests for one screen.
    """
    return db.query(Criteria).filter_by(program_id=program_id).order_by(Criteria.source).all()


# ADDED: the allowed threshold range. An accept threshold above 100% can never
# be reached, and a reject threshold below 50% is outside what the programme
# will set. Mirrored as constants on the Criteria page, which checks the same
# limits before saving — enforcing them here too means a request made straight
# to the API can't bypass them.
MAX_ACCEPT_THRESHOLD = 100.0
MIN_REJECT_THRESHOLD = 50.0


# ADDED: the courses a course list may contain — the four CS courses in the
# UCT marks sheet and the ITApplicationProcessing sheet.
COUNTABLE_COURSES = ("CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S")


def validate_weighting_rules(source: ApplicantPathway, weighting_rules: dict | None) -> None:
    """
    ADDED: checks a course list ({"included_courses": [...]}) before saving.
    Only the four CS courses are allowed, at least one must be chosen, and a
    UCT (CSC05) list needs at least 3 — UCT applicants are ranked on their
    best 3 courses, so with fewer none of them could ever be ranked.
    """
    if not weighting_rules:
        return
    courses = weighting_rules.get("included_courses")
    if courses is None:
        return
    unknown = [c for c in courses if c not in COUNTABLE_COURSES]
    if unknown:
        raise ValueError(f"Unknown course(s): {', '.join(unknown)}. Allowed: {', '.join(COUNTABLE_COURSES)}.")
    if len(set(courses)) < 1:
        raise ValueError("Choose at least one course to count.")
    if source == ApplicantPathway.CSC05 and len(set(courses)) < 3:
        raise ValueError("UCT (CSC05) applicants are ranked on their best 3 courses, so choose at least 3.")


def validate_criteria(threshold_accept: float, threshold_reject: float) -> None:
    """
    Raises ValueError if the thresholds don't make sense together.
    Called by both create_criteria and update_criteria so the same rule
    can't be bypassed by going through one path but not the other.
    """
    if threshold_accept > MAX_ACCEPT_THRESHOLD:
        raise ValueError(
            f"threshold_accept ({threshold_accept}) cannot be more than {MAX_ACCEPT_THRESHOLD:g}."
        )
    if threshold_reject < MIN_REJECT_THRESHOLD:
        raise ValueError(
            f"threshold_reject ({threshold_reject}) cannot be lower than {MIN_REJECT_THRESHOLD:g}."
        )
    if threshold_reject >= threshold_accept:
        raise ValueError(
            f"threshold_reject ({threshold_reject}) must be lower than "
            f"threshold_accept ({threshold_accept}) — otherwise nothing falls "
            f"into the 'borderline, needs committee review' range."
        )


def create_criteria(
    db,
    program_id: int,
    source: ApplicantPathway,
    threshold_accept: float,
    threshold_reject: float,
    weighting_rules: dict | None,
    created_by: int,
) -> Criteria:
    """
    Creates the criteria row for one pathway of a programme.

    CHANGED: takes a pathway, and the duplicate check is now per-pathway —
    a programme legitimately has two criteria rows, so "criteria already
    exists for this programme" is no longer an error; "criteria already
    exists for this programme AND pathway" is.
    """
    validate_criteria(threshold_accept, threshold_reject)
    validate_weighting_rules(source, weighting_rules)

    if get_criteria(db, program_id, source) is not None:
        raise ValueError(
            f"Criteria already exists for program {program_id}, pathway "
            f"{source.value} — use update_criteria instead."
        )

    criteria = Criteria(
        program_id=program_id,
        source=source,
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
    source: ApplicantPathway,
    threshold_accept: float | None = None,
    threshold_reject: float | None = None,
    weighting_rules: dict | None = None,
    updated_by: int = None,
) -> Criteria:
    """
    Partial update of one pathway's criteria — only fields actually passed
    get changed. Each changed field is logged individually (not "criteria was
    updated" as one vague entry), so the audit trail shows exactly what a
    convener changed.

    CHANGED: scoped to a pathway, so updating CSC06 thresholds leaves CSC05
    untouched.
    """
    criteria = get_criteria(db, program_id, source)
    if criteria is None:
        raise ValueError(
            f"No criteria exists yet for program {program_id}, pathway "
            f"{source.value} — use create_criteria instead."
        )

    # Validate using whichever values will be in effect AFTER this update —
    # not just the ones being changed, since a partial update to only one
    # threshold could still create an invalid accept/reject pair.
    new_accept = threshold_accept if threshold_accept is not None else criteria.threshold_accept
    new_reject = threshold_reject if threshold_reject is not None else criteria.threshold_reject
    validate_criteria(new_accept, new_reject)
    validate_weighting_rules(source, weighting_rules)

    updates = {
        "threshold_accept": threshold_accept,
        "threshold_reject": threshold_reject,
        "weighting_rules": weighting_rules,
    }
    for field_name, new_value in updates.items():
        if new_value is not None and getattr(criteria, field_name) != new_value:
            audit_service.log_change(
                db, "Criteria", criteria.id, field_name,
                getattr(criteria, field_name), new_value, updated_by,
            )
            setattr(criteria, field_name, new_value)

    return criteria

def recalculate_all_decisions(db, program_id: int, source: ApplicantPathway,
                              triggered_by: int | None = None) -> list:
    """
    Re-runs classification for every application in this programme belonging
    to the given pathway, against the current criteria, and writes the
    automated decision ("Firm Offer" / "Deny: Not competitive" /
    "Under Review") wherever the classification changed.

    Called whenever something that affects it changes: criteria created or
    edited (criteria router), and marks typed in, imported or verified (via
    recalculate_program / recalculate_for_applicant below).

    Each application keeps ONE decision row, updated in place, and only when
    the classification actually changed; every change is audit-logged.
    Decisions made by people (convener_decision, committee_vote) are never
    overwritten.

    CHANGED: now scoped to a pathway. Criteria are per-pathway, so changing
    the CSC06 thresholds must not re-evaluate CSC05 applicants — their
    criteria didn't change, and re-classifying them against thresholds that
    don't apply to them would be wrong.

    Applicant pathways are fetched in ONE bulk query up front rather than
    per applicant. See MANUAL_TESTING_LOG.md Test 12: at ~200ms latency, a
    per-applicant lookup here would add a query for every person in the
    programme, on an operation a convener triggers by editing one number.

    Local imports (not at module top) because ranking_service and
    decision_service both import criteria_service already — importing them
    back at module load time would be a circular import. Deferring to call
    time breaks the cycle since by then all modules have finished loading.
    """
    from datetime import datetime, timezone
    from app.services import application_service, decision_service, ranking_service, mark_service
    from app.models import AdmissionDecision, DecisionStatus, Applicant

    applications = application_service.list_applications(db, program_id=program_id)
    if not applications:
        return []

    # ADDED: one bulk query mapping applicant_id -> pathway, so the loop can
    # filter to this pathway without querying per applicant.
    applicant_ids = [a.applicant_id for a in applications]
    pathway_rows = (
        db.query(Applicant.id, Applicant.source)
        .filter(Applicant.id.in_(applicant_ids))
        .all()
    )
    pathway_by_applicant = {applicant_id: pathway for applicant_id, pathway in pathway_rows}

    criteria = get_criteria(db, program_id, source)
    if criteria is None:
        return []  # nothing to recalculate against

    # CHANGED: the remaining two per-application queries are now bulk too —
    # the average and the current decision. With these, plus the pathway map
    # above, the loop below touches the network zero times, so this whole
    # function is a handful of round-trips regardless of cohort size rather
    # than ~3 per applicant (MANUAL_TESTING_LOG Test 12).
    #
    # The averages respect this pathway's course-inclusion rule, exactly as
    # classify_applicant would have done per applicant.
    included_courses = mark_service.get_included_courses(criteria.weighting_rules)
    pathway_applicant_ids = [
        a.applicant_id for a in applications
        if pathway_by_applicant.get(a.applicant_id) == source
    ]
    averages = mark_service.calculate_averages_bulk(
        db, pathway_applicant_ids, included_courses=included_courses,
    )
    latest_by_application = decision_service.get_latest_decisions_bulk(
        db, [a.id for a in applications],
    )

    updated = []

    classification_to_status = {
        "accept": DecisionStatus.ACCEPTED,
        "reject": DecisionStatus.REJECTED,
        "borderline": DecisionStatus.UNDER_REVIEW,
    }

    # CHANGED: an application keeps exactly ONE decision row, so a changed
    # classification overwrites the existing row instead of inserting another.
    # Re-evaluations used to append, which left a single student with a dozen
    # rows after a few threshold edits.
    now = datetime.now(timezone.utc)
    new_decisions = []
    audit_entries = []

    for application in applications:
        # ADDED: skip applicants on the other pathway — their criteria are
        # unchanged, so re-classifying them here would be incorrect.
        if pathway_by_applicant.get(application.applicant_id) != source:
            continue

        classification = ranking_service.classify_applicant(
            db, application.applicant_id, program_id, criteria=criteria,
            precomputed_average=averages.get(application.applicant_id),
        )
        new_status = classification_to_status.get(classification)
        if new_status is None:
            continue  # no_criteria / no_verified_marks — nothing to record yet

        latest = latest_by_application.get(application.id)

        # ADDED: never overturn a human decision. Recalculation exists to
        # re-apply automated classification after a threshold change — it
        # must not silently supersede a completed committee vote or a
        # convener's direct decision, both of which are authoritative.
        # Without this, changing any threshold would quietly revert every
        # human decision on that pathway back to an automated one.
        #
        # This guard matters MORE now that decisions are updated in place:
        # overwriting a committee vote would destroy it outright, where
        # appending a row at least left the vote recoverable underneath.
        if latest is not None and latest.decision_type in ("committee_vote", "convener_decision"):
            continue

        if latest is not None and latest.decision_status == new_status:
            continue  # unchanged — leave the row (and its export state) alone

        if latest is None:
            decision = AdmissionDecision(
                application_id=application.id,
                decision_status=new_status,
                decision_type="automated",
                condition_text=None,
                decision_date=now,
            )
            db.add(decision)
            new_decisions.append(decision)
            continue

        audit_entries.append({
            "table_name": "AdmissionDecision",
            "record_id": latest.id,
            "field_changed": "decision_status",
            "old_value": latest.decision_status,
            "new_value": new_status,
            "changed_by": triggered_by,
        })
        latest.decision_status = new_status
        latest.decision_type = "automated"
        latest.decision_date = now
        # The exported file no longer reflects this decision, so it must not
        # keep claiming it was already sent to ASR.
        latest.exported_at = None
        updated.append(latest)

    # One flush for the whole batch — the audit entries for newly created
    # rows need their server-assigned ids, and a single flush assigns them all.
    if new_decisions:
        db.flush()
        audit_entries.extend({
            "table_name": "AdmissionDecision",
            "record_id": decision.id,
            "field_changed": "create",
            "old_value": None,
            "new_value": decision.decision_status,
            "changed_by": triggered_by,
        } for decision in new_decisions)
        updated.extend(new_decisions)

    # ADDED: keep the Status column in step with the changed decisions (see
    # application_service.lifecycle_status — an automated decision on its
    # own leaves an applicant "applied"). Votes are looked up once for the
    # whole batch rather than per application.
    if updated:
        from app.models import CommitteeVote
        changed_ids = {d.application_id for d in updated}
        voted_ids = {
            application_id for (application_id,) in
            db.query(CommitteeVote.application_id)
            .filter(CommitteeVote.application_id.in_(changed_ids))
            .distinct()
            .all()
        }
        application_by_id = {a.id: a for a in applications}
        for decision in updated:
            application = application_by_id.get(decision.application_id)
            if application is None:
                continue
            new_app_status = application_service.lifecycle_status(
                decision, decision.application_id in voted_ids,
            )
            if application.status != new_app_status:
                audit_entries.append({
                    "table_name": "Application",
                    "record_id": application.id,
                    "field_changed": "status",
                    "old_value": getattr(application.status, "value", application.status),
                    "new_value": new_app_status.value,
                    "changed_by": triggered_by,
                })
                application.status = new_app_status

    # One statement for every audit entry rather than one insert each.
    audit_service.log_changes_bulk(db, audit_entries)

    return updated


def get_ranking_preview(db, program_id: int, source: ApplicantPathway) -> dict:
    """
    Shows a convener what different thresholds WOULD do, before committing to
    one — backs the "ranking preview" panel on the Criteria page. Sweeps a
    fixed set of candidate thresholds rather than every possible value; a
    convener picking a threshold cares about a handful of round numbers
    (70, 72, 75...), not a continuous curve.

    CHANGED: scoped to a pathway. Since CSC05 and CSC06 have separate
    thresholds, a combined preview would be meaningless — it would show
    counts across a cohort that will be judged by two different rules.

    Also now applies the pathway's course-inclusion rule when computing
    averages, so the preview reflects the same numbers real ranking will use.
    A preview computed from a different set of marks than the actual decisions
    would actively mislead the convener it exists to inform.
    """
    from app.services import application_service, mark_service
    from app.models import Applicant

    applications = application_service.list_applications(db, program_id=program_id)
    if not applications:
        return {"average_min": None, "average_max": None, "applicants_total": 0, "thresholds": []}

    # ADDED: bulk pathway lookup, then filter to this pathway only.
    all_applicant_ids = [a.applicant_id for a in applications]
    pathway_rows = (
        db.query(Applicant.id)
        .filter(Applicant.id.in_(all_applicant_ids), Applicant.source == source)
        .all()
    )
    applicant_ids = [row[0] for row in pathway_rows]

    criteria = get_criteria(db, program_id, source)
    included_courses = mark_service.get_included_courses(criteria.weighting_rules) if criteria else None

    # CHANGED: was one query per applicant; now a single bulk fetch, still
    # respecting this pathway's course-inclusion rule. The threshold sweep
    # below is unchanged.
    averages_by_applicant = mark_service.calculate_averages_bulk(
        db, applicant_ids, included_courses=included_courses,
    )
    averages = [avg for avg in averages_by_applicant.values() if avg is not None]

    if not averages:
        return {
            "average_min": None, "average_max": None,
            "applicants_total": len(applicant_ids), "thresholds": [],
        }

    candidate_thresholds = sorted({round(t, 1) for t in
        [min(averages), 60, 65, 70, 72, 75, 80, max(averages)] if min(averages) <= t <= max(averages)})

    threshold_rows = []
    for accept_t in candidate_thresholds:
        reject_t = accept_t - 15  # mirrors the typical accept/reject gap conveners use; adjustable per-pathway via Criteria itself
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

def get_qualification_summary(db, program_id: int, source: ApplicantPathway) -> dict | None:
    """
    ADDED: how many of THIS pathway's applicants qualify to accept, sit
    borderline, or qualify to reject against the thresholds actually saved
    right now — the counts shown under "Current Criteria" on the Criteria page.

    Distinct from get_ranking_preview above, which sweeps candidate thresholds
    a convener hasn't committed to yet; this reports the threshold in effect.

    Scoped to one pathway, like everything else that touches criteria: CSC05
    and CSC06 have their own thresholds, so a combined count would be
    meaningless. Averages respect this pathway's course-inclusion rule.

    Returns None when this pathway has no criteria set yet — there is nothing
    to count an applicant pool against, which the page shows as "not saved
    yet" rather than as zero qualifying applicants.
    """
    from app.services import application_service, mark_service, ranking_service
    from app.models import Applicant

    criteria = get_criteria(db, program_id, source)
    if criteria is None:
        return None

    applications = application_service.list_applications(db, program_id=program_id)
    all_applicant_ids = [a.applicant_id for a in applications]

    # One bulk query for this pathway's applicants, mirroring the pattern in
    # recalculate_all_decisions rather than filtering in Python after loading
    # every applicant row.
    applicant_ids = []
    if all_applicant_ids:
        applicant_ids = [
            row[0] for row in (
                db.query(Applicant.id)
                .filter(Applicant.id.in_(all_applicant_ids), Applicant.source == source)
                .all()
            )
        ]

    included_courses = mark_service.get_included_courses(criteria.weighting_rules)
    averages = mark_service.calculate_averages_bulk(
        db, applicant_ids, included_courses=included_courses,
    )

    counts = {"accept": 0, "borderline": 0, "reject": 0, "no_verified_marks": 0}
    for applicant_id in applicant_ids:
        classification = ranking_service.classify_applicant(
            db, applicant_id, program_id, criteria=criteria,
            precomputed_average=averages.get(applicant_id),
        )
        if classification in counts:
            counts[classification] += 1

    return {
        "program_id": program_id,
        "source": source.value,
        "threshold_accept": criteria.threshold_accept,
        "threshold_reject": criteria.threshold_reject,
        "applicants_total": len(applicant_ids),
        "accept_count": counts["accept"],
        "borderline_count": counts["borderline"],
        "reject_count": counts["reject"],
        "not_yet_ranked_count": counts["no_verified_marks"],
    }


def recalculate_program(db, program_id: int, triggered_by: int | None = None) -> list:
    """
    ADDED: re-applies the thresholds for every pathway of a programme that
    has criteria. Called after marks change (typed in on the Marks screen,
    imported, or verified), so an applicant's automated decision follows
    their marks instead of waiting for the next threshold edit. Human
    decisions are never touched — recalculate_all_decisions skips them.
    """
    updated = []
    for criteria in get_all_criteria(db, program_id):
        updated.extend(recalculate_all_decisions(db, program_id, criteria.source, triggered_by))
    return updated


def recalculate_for_applicant(db, applicant_id: int, triggered_by: int | None = None) -> None:
    """ADDED: recalculate every programme this applicant has applied to."""
    from app.models import Application

    program_ids = {
        program_id for (program_id,) in
        db.query(Application.program_id).filter(Application.applicant_id == applicant_id).distinct()
    }
    for program_id in program_ids:
        recalculate_program(db, program_id, triggered_by)


def recalculate_every_program(db, triggered_by: int | None = None) -> None:
    """ADDED: for mark imports that aren't tied to one programme."""
    from app.models import Program

    for (program_id,) in db.query(Program.id):
        recalculate_program(db, program_id, triggered_by)

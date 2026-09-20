#Themba Shongwe
#SHNTHE021

"""
ranking_engine.py
 
Classifies and ranks applicants against a program's Criteria thresholds.
Only ever reads marks via mark_service.get_verified_marks() — never queries
Mark directly — so an unverified mark can never influence a ranking decision,
even if the UI/data gets out of sync (this guarantee is stated in mark_service's
own docstring too; repeated here because it's the reason ranking_engine has no
direct Mark import at all).
 
Oversubscription handling (what happens when more applicants clear
threshold_accept than there are spaces) is explicitly OUT of scope here —
this was flagged as TBD with the client in the original project notes and
still hasn't been resolved. rank_applicants() below returns a full ranked
list; it does NOT cut off at any capacity number, since no capacity field
exists on Program/Criteria yet and no policy (top-N accept + waitlist? some
other rule?) has been confirmed. Building that in now would mean guessing at
an unconfirmed policy — deferred on purpose, not an oversight.
"""
 
from app.services import mark_service, criteria_service
 
 
def classify_applicant(db, applicant_id: int, program_id: int,
                       precomputed_average: float | None = "unset",
                       criteria=None) -> str:
    """
    Returns "accept", "reject", or "borderline" for one applicant against
    their pathway's criteria. "borderline" is the committee-review zone —
    between threshold_reject and threshold_accept (see criteria_service's
    validate_criteria, which is what guarantees this range isn't empty).

    CHANGED: criteria is now passed IN rather than looked up here.

    Criteria are per-(programme, pathway), so finding the right row requires
    knowing the applicant's pathway — which this function doesn't have, since
    it never loads the Applicant. Fetching the applicant AND their criteria
    here would mean two extra queries per person, i.e. ~550 extra round-trips
    when ranking a full cohort (see MANUAL_TESTING_LOG.md Test 12 for why
    that matters at ~200ms latency).

    So callers, which already hold or can bulk-fetch both, pass the criteria
    down. When criteria is None the applicant's pathway is looked up and the
    matching row fetched — correct but query-heavy, so acceptable only for
    one-off single-applicant calls, never inside a loop.

    precomputed_average lets a caller that already fetched the average (e.g.
    rank_applicants) pass it straight in instead of triggering a second
    identical query. The "unset" sentinel (rather than defaulting to None) is
    what makes that distinction possible: None is a legitimate "this applicant
    has no verified marks" result, so it can't also mean "not provided."

    Returns "no_criteria" if the pathway has no Criteria set yet, and
    "no_verified_marks" if the applicant has no verified marks to rank on —
    both are distinct from "reject", since neither means the applicant was
    actually evaluated and found wanting.
    """
    from app.models import Applicant

    if criteria is None:
        # Single-applicant fallback — see docstring. Two queries, so never
        # call this branch from inside a loop.
        applicant = db.get(Applicant, applicant_id)
        if applicant is None:
            return "no_criteria"
        criteria = criteria_service.get_criteria(db, program_id, applicant.source)

    if criteria is None:
        return "no_criteria"

    average = precomputed_average
    if average == "unset":
        # CHANGED: respects the pathway's course-inclusion rule. criteria is
        # already in hand here, so this costs no extra query.
        average = mark_service.calculate_average(
            db, applicant_id,
            included_courses=mark_service.get_included_courses(criteria.weighting_rules),
        )
    if average is None:
        return "no_verified_marks"

    if average >= criteria.threshold_accept:
        return "accept"
    if average <= criteria.threshold_reject:
        return "reject"
    return "borderline"


def rank_applicants(db, program_id: int, applicant_ids: list[int]) -> list[dict]:
    """
    Ranks a given set of applicants by verified-mark average, descending.
    Each entry also carries its classification, so the Decisions page can show
    the full ranked list with accept/reject/borderline already labeled, rather
    than the frontend re-deriving it.

    applicant_ids is passed in rather than queried here, since "which
    applicants belong to this programme" is application_service's concern (via
    Application.program_id), not ranking's — keeps this function from needing
    to know about Application at all.

    CHANGED: applicants can now be on different pathways with different
    criteria, so this fetches BOTH criteria rows and every applicant's pathway
    in two bulk queries up front, then hands the right criteria to each
    applicant. Doing it per applicant would be two extra queries per person.

    Note the ranking mixes pathways in one ordered list — each applicant is
    CLASSIFIED against their own pathway's thresholds, but the list is ordered
    by raw average across everyone. That matches how a combined ranked view is
    actually read: one list, with each person's accept/reject status already
    correct for their own rules.
    """
    from app.models import Applicant

    if not applicant_ids:
        return []

    # Bulk query 1 — every applicant's pathway.
    pathway_rows = (
        db.query(Applicant.id, Applicant.source)
        .filter(Applicant.id.in_(applicant_ids))
        .all()
    )
    pathway_by_applicant = {applicant_id: pathway for applicant_id, pathway in pathway_rows}

    # Bulk query 2 — every criteria row for this programme, keyed by pathway.
    all_criteria = criteria_service.get_all_criteria(db, program_id)
    criteria_by_pathway = {c.source: c for c in all_criteria}

    # Bulk query 3 (one per pathway) — every average.
    #
    # CHANGED: was calculate_average() per applicant, which is the one
    # remaining per-person round-trip in this function. It has to be grouped
    # by pathway rather than done in a single call, because each pathway can
    # configure a different course-inclusion list and the average must respect
    # its own pathway's rule. That makes this one query per pathway (two),
    # not one per applicant.
    ids_by_pathway: dict = {}
    for applicant_id in applicant_ids:
        ids_by_pathway.setdefault(pathway_by_applicant.get(applicant_id), []).append(applicant_id)

    averages: dict[int, float | None] = {}
    for pathway, ids in ids_by_pathway.items():
        criteria = criteria_by_pathway.get(pathway)
        included_courses = (
            mark_service.get_included_courses(criteria.weighting_rules) if criteria else None
        )
        averages.update(
            mark_service.calculate_averages_bulk(db, ids, included_courses=included_courses)
        )

    ranked = []
    for applicant_id in applicant_ids:
        pathway = pathway_by_applicant.get(applicant_id)
        criteria = criteria_by_pathway.get(pathway)
        average = averages.get(applicant_id)

        # FIXED: this used to call classify_applicant(..., criteria=None)
        # every time a pathway had no criteria row yet — a completely
        # normal state (right after import, before a convener has set
        # thresholds), not a rare edge case. classify_applicant's OWN
        # docstring warns against exactly this: passing criteria=None
        # triggers its single-applicant fallback (a fresh Applicant fetch
        # + a fresh Criteria lookup), which is "correct but query-heavy...
        # never inside a loop." That's exactly what this loop was doing,
        # once per applicant, turning this function's carefully
        # bulk-fetched design back into an N+1 query pattern the moment
        # criteria wasn't configured. rank_applicants already knows the
        # answer here — criteria_by_pathway already looked this up in bulk
        # a few lines up — so it can skip straight to "no_criteria" with
        # zero extra queries instead of asking classify_applicant to
        # re-derive something already known.
        if criteria is None:
            classification = "no_criteria"
        else:
            classification = classify_applicant(
                db, applicant_id, program_id,
                precomputed_average=average, criteria=criteria,
            )
        ranked.append({
            "applicant_id": applicant_id,
            "average": average,
            "classification": classification,
        })

    # None averages (no verified marks yet) sort last, not first/crash —
    # treating "not yet rankable" as the lowest priority, not highest.
    ranked.sort(key=lambda r: (r["average"] is None, -(r["average"] or 0)))
    return ranked
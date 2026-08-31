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
 
 
def classify_applicant(db, applicant_id: int, program_id: int, precomputed_average: float | None = "unset") -> str:
    """
    Returns "accept", "reject", or "borderline" for one applicant against
    their program's criteria. "borderline" is the committee-review zone —
    between threshold_reject and threshold_accept (see criteria_service's
    validate_criteria, which is what guarantees this range isn't empty).

    precomputed_average lets a caller that already fetched the average (e.g.
    rank_applicants, below) pass it straight in instead of triggering a
    second identical query — the average is only computed here when the
    caller hasn't already done so. The "unset" sentinel (rather than
    defaulting to None) is what makes that distinction possible: None is a
    legitimate "this applicant has no verified marks" result, so it can't
    also mean "not provided."

    Returns "no_criteria" if the program has no Criteria set yet, and
    "no_verified_marks" if the applicant has no verified marks to rank on —
    both are distinct from "reject", since neither means the applicant was
    actually evaluated and found wanting.
    """
    criteria = criteria_service.get_criteria(db, program_id)
    if criteria is None:
        return "no_criteria"

    average = precomputed_average
    if average == "unset":
        average = mark_service.calculate_average(db, applicant_id)
    if average is None:
        return "no_verified_marks"
 
    if average >= criteria.threshold_accept:
        return "accept"
    if average <= criteria.threshold_reject:
        return "reject"
    return "borderline"
 
 
def rank_applicants(db, program_id: int, applicant_ids: list[int]) -> list[dict]:
    """
    Ranks a given set of applicants (typically: everyone with an Application
    to this program) by verified-mark average, descending. Each entry also
    carries its classification, so the Decisions page can show the full
    ranked list with accept/reject/borderline already labeled, rather than
    the frontend re-deriving it.
 
    applicant_ids is passed in rather than queried here, since "which
    applicants belong to this program" is application_service's concern
    (via Application.program_id), not ranking_engine's — keeps this function
    from needing to know about Application at all.
    """
    ranked = []
    for applicant_id in applicant_ids:
        average = mark_service.calculate_average(db, applicant_id)
        classification = classify_applicant(db, applicant_id, program_id, precomputed_average=average)
        ranked.append({
            "applicant_id": applicant_id,
            "average": average,
            "classification": classification,
        })
 
    # None averages (no verified marks yet) sort last, not first/crash —
    # treating "not yet rankable" as the lowest priority, not highest.
    ranked.sort(key=lambda r: (r["average"] is None, -(r["average"] or 0)))
    return ranked
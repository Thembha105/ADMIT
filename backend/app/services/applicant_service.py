"""
app/services/applicant_service.py
 
CRUD + search for Applicant (the person entity — see models.py for why this
is split from Application). Used by the Applicants list and Applicant Details
pages.
 
Note: the original doc listed a link_applicant_to_marks() method. Under the
current schema, Mark.applicant_id already links directly to Applicant — there's
no separate linking step needed, so that method is intentionally omitted here.
 
Note: student_number and source are NOT editable via update_applicant() —
those come from import data (see schemas/applicant.py's ApplicantUpdate,
which excludes them for the same reason).
"""
 
from app.models import Applicant, Application, ApplicantPathway
from app.services import audit_service
 
 
def create_applicant(
    db,
    student_number: str,
    first_name: str,
    last_name: str,
    source: ApplicantPathway,
    email: str | None = None,
    institution: str | None = None,
    created_by: int | None = None,
) -> Applicant:
    """
    Creates a new applicant. Raises ValueError on duplicate student_number
    rather than letting the unique constraint throw a raw IntegrityError —
    matches the pattern used in criteria_service.create_criteria.
 
    (Bulk imports create applicants in import_service._import_asr_rows,
    which does the same duplicate check in bulk.)
    """
    if db.query(Applicant).filter_by(student_number=student_number).first() is not None:
        raise ValueError(f"Applicant with student_number {student_number} already exists.")
 
    applicant = Applicant(
        student_number=student_number,
        first_name=first_name,
        last_name=last_name,
        email=email,
        source=source,
        institution=institution,
    )
    db.add(applicant)
    db.flush()
    audit_service.log_change(db, "Applicant", applicant.id, "create", None, student_number, created_by)
    return applicant
 
 
def get_applicant(db, applicant_id: int) -> Applicant | None:
    # FIXED: was `db.get(Application, application_id)` — wrong model
    # (Application instead of Applicant) and a variable that doesn't exist
    # in this function's scope at all (application_id vs the real parameter
    # applicant_id). This slipped in during the SQLAlchemy 2.0 db.get()
    # cleanup — almost certainly a copy/paste mix-up between this function
    # and application_service.py's very similarly named get_application().
    return db.get(Applicant, applicant_id)

def search_applicants(
    db,
    program_id: int | None = None,
    source: ApplicantPathway | None = None,
    status: str | None = None,
    query: str | None = None,
) -> list[Applicant]:
    """
    Filtered search backing the Applicants list page.
 
    program_id and status filter through Application (an applicant's status
    is per-application, not stored on Applicant itself) — hence the join.
    query does a simple case-insensitive match on name or student_number.
    """
    q = db.query(Applicant)
 
    if program_id is not None or status is not None:
        q = q.join(Application, Application.applicant_id == Applicant.id)
        if program_id is not None:
            q = q.filter(Application.program_id == program_id)
        if status is not None:
            q = q.filter(Application.status == status)
 
    if source is not None:
        q = q.filter(Applicant.source == source)
 
    if query:
        like = f"%{query}%"
        q = q.filter(
            (Applicant.first_name.ilike(like))
            | (Applicant.last_name.ilike(like))
            | (Applicant.student_number.ilike(like))
        )
 
    return q.all()
 
 
def update_applicant(db, applicant_id: int, updates: dict, updated_by: int) -> Applicant:
    """
    Partial update for editable fields only. `updates` is expected to already
    be filtered to allowed fields by the router/schema layer (see
    schemas/applicant.py::ApplicantUpdate) — this function doesn't re-check
    that student_number/source aren't in `updates`, so the router's schema
    is the actual enforcement point, not this function.
    """
    applicant = get_applicant(db, applicant_id)
    if applicant is None:
        raise ValueError(f"No applicant found with id {applicant_id}")
 
    for field_name, new_value in updates.items():
        if new_value is not None and getattr(applicant, field_name, None) != new_value:
            audit_service.log_change(
                db, "Applicant", applicant.id, field_name, getattr(applicant, field_name), new_value, updated_by,
            )
            setattr(applicant, field_name, new_value)
 
    return applicant
 

def list_applicants_for_program(db, program_id: int) -> list[dict]:
    """
    ADDED: composite list view backing the Applicants page.

    The page needs data spanning four tables — Applicant (identity, pathway),
    Application (lifecycle status), AdmissionDecision (latest decision), and
    Mark (computed average). The existing search_applicants() returns only
    Applicant rows, so this assembles the rest.

    Deliberately built with bulk queries (5 total, regardless of applicant
    count) rather than per-applicant lookups — see MANUAL_TESTING_LOG.md
    Test 12: the per-row query pattern is what made imports take 25 minutes
    against a remote database, and the same mistake here would make this page
    unusable at 300+ applicants.

    `average` follows mark_service.average_of_marks — UCT (CSC05) applicants
    need at least 3 verified marks on the four CS courses (top-3 average),
    CSC06 applicants a plain average — and counts only the courses the
    pathway's criteria include. None means "can't be ranked yet"; the
    frontend shows it as "—", not 0.
    """
    from app.models import Application, AdmissionDecision, Mark, MarkStatus
    from app.services import application_service

    # Query 1 — applications for this program (defines who's on the page).
    applications = db.query(Application).filter_by(program_id=program_id).all()
    if not applications:
        return []

    applicant_ids = [a.applicant_id for a in applications]
    application_by_applicant = {a.applicant_id: a for a in applications}

    # Query 2 — the applicants themselves.
    applicants = db.query(Applicant).filter(Applicant.id.in_(applicant_ids)).all()

    # Query 3 — every decision for those applications, newest first. Grouped
    # in memory so only the latest per application is kept, rather than
    # running a separate "latest decision" query per applicant.
    application_ids = [a.id for a in applications]
    decisions = (
        db.query(AdmissionDecision)
        .filter(AdmissionDecision.application_id.in_(application_ids))
        .order_by(AdmissionDecision.decision_date.desc())
        .all()
    )
    latest_decision_by_application: dict[int, AdmissionDecision] = {}
    for decision in decisions:
        # First one seen per application wins — the query is already sorted newest-first.
        latest_decision_by_application.setdefault(decision.application_id, decision)

    # ADDED: each pathway's course list from its criteria (one small query)
    from app.services import criteria_service, mark_service
    included_by_source = {
        c.source: mark_service.get_included_courses(c.weighting_rules)
        for c in criteria_service.get_all_criteria(db, program_id)
    }

    # Query 4 — all VERIFIED marks for these applicants, averaged in memory.
    verified_marks = (
        db.query(Mark)
        .filter(Mark.applicant_id.in_(applicant_ids), Mark.status == MarkStatus.VERIFIED)
        .all()
    )
    marks_by_applicant: dict[int, list] = {}
    for mark in verified_marks:
        marks_by_applicant.setdefault(mark.applicant_id, []).append(mark)

    rows = []
    for applicant in applicants:
        application = application_by_applicant.get(applicant.id)
        decision = latest_decision_by_application.get(application.id) if application else None

        applicant_marks = marks_by_applicant.get(applicant.id, [])
        # ADDED: count only the courses this pathway's criteria include, the
        # same as the ranking does — otherwise, once a course list is set,
        # this page and the backend could disagree about who is borderline.
        included = included_by_source.get(applicant.source)
        counted_marks = (
            [m for m in applicant_marks if mark_service._mark_matches_included_courses(m, included)]
            if included is not None else applicant_marks
        )
        # CHANGED: uses mark_service's shared rule (top-3 average for CSC05,
        # plain average for CSC06) so this page and the ranking engine never
        # disagree about an applicant's average.
        average = mark_service.average_of_marks(counted_marks, applicant.source)

        rows.append({
            "id": applicant.id,
            "student_number": applicant.student_number,
            "first_name": applicant.first_name,
            "last_name": applicant.last_name,
            "source": applicant.source.value if applicant.source else None,
            "institution": applicant.institution,
            "application_id": application.id if application else None,
            "application_status": application.status.value if application else None,
            "decision_status": decision.decision_status if decision else None,
            "average": round(average, 2) if average is not None else None,
            "marks_count": len(applicant_marks),
            # ADDED: the faculty's own record (latest ASR) and whether it
            # disagrees with the decision here.
            "asr_program_action": application.asr_program_action if application else None,
            "asr_program_status": application.asr_program_status if application else None,
            "asr_program_reason": application.asr_program_reason if application else None,
            "asr_mismatch": (
                application_service.asr_mismatch(
                    decision.decision_status if decision else None,
                    decision.exported_at if decision else None,
                    application_service.asr_state(
                        application.asr_program_action, application.asr_program_status,
                        application.asr_program_reason,
                    ),
                )
                if application else None
            ),
        })

    return rows











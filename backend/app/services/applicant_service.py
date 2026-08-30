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
 
    Note: import_service has its own _get_or_create_applicant() helper that
    duplicates some of this logic for upsert-during-bulk-import. That's a
    known overlap, not fixed here — worth revisiting whether import_service
    should call this function instead once both are stable.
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
    return db.query(Applicant).get(applicant_id)
 
 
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
 













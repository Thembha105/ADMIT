#Themba Shongwe
#SHNTHE021

"""
program_service.py
 
CRUD for Program. Flagged earlier as possibly over-scoped: the project is
currently limited to one active programme (CS Honours), and none of the 7
confirmed pages is a "manage programs" screen. Full CRUD is implemented here
anyway rather than trimmed to read-only, since Program.__tablename__/comments
already describe it as designed for future multi-programme support — but
create_program/update_program may end up unused in practice for now. That's
a live product-scope question, not a code correctness one.
"""
 
from app.models import Program
from app.services import audit_service
 
 
def get_program(db, program_id: int) -> Program | None:
   return db.get(Program, program_id)
 
 
def list_programs(db, active_only: bool = False) -> list[Program]:
    q = db.query(Program)
    if active_only:
        q = q.filter_by(is_active=True)
    return q.all()
 
 
def create_program(db, name: str, code: str, convener_id: int | None, is_active: bool, created_by: int) -> Program:
    """Raises ValueError on duplicate code rather than a raw IntegrityError, matching the pattern in criteria_service/applicant_service."""
    if db.query(Program).filter_by(code=code).first() is not None:
        raise ValueError(f"A program with code {code} already exists.")
 
    program = Program(name=name, code=code, convener_id=convener_id, is_active=is_active)
    db.add(program)
    db.flush()
    audit_service.log_change(db, "Program", program.id, "create", None, code, created_by)
    return program
 
 
def update_program(db, program_id: int, updates: dict, updated_by: int) -> Program:
    """
    Partial update. Notably, THIS is where convener reassignment happens —
    changing convener_id here is how the 1:M Program-Convener relationship
    gets updated (see models.py — Program.convener_id is a plain FK, there's
    no separate "reassign convener" endpoint/function needed).
    """
    program = get_program(db, program_id)
    if program is None:
        raise ValueError(f"No program found with id {program_id}")
 
    if updates.get("convener_id") is not None:
        from app.models import User, UserRole
        convener = db.get(User, updates["convener_id"])
        if convener is None or convener.role != UserRole.CONVENER:
            raise ValueError(f"User {updates['convener_id']} is not a convener.")

    for field_name, new_value in updates.items():
        if new_value is not None and getattr(program, field_name, None) != new_value:
            audit_service.log_change(
                db, "Program", program.id, field_name, getattr(program, field_name), new_value, updated_by,
            )
            setattr(program, field_name, new_value)
 
    return program
 













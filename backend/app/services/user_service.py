"""
user_service.py

Authentication and role-based access control (RBAC) for ADMIT.

"""

from app.models import User, UserRole


# PERMISSIONS:
"""
Each role maps to the set of actions it's allowed to perform.
ADMIN is listed explicitly (not treated as an implicit "allow everything"
bypass) so the full set of admin-capable actions stays visible and auditable
in one place, rather than hidden behind a role == "admin" shortcut.
"""


PERMISSIONS: dict[UserRole, set[str]] = {
    UserRole.ADMIN: {
        "manage_users",       # create/deactivate user accounts
        "manage_programs",    # create/update Program records
        "import_data",        # run import_service.import_snapshot()
        "set_criteria",       # set/update Criteria thresholds
        "verify_mark",        # move a Mark from pending_verification -> verified/rejected
        "record_decision",    # write an AdmissionDecision
        "export_decisions",   # generate the outbound Decisions-<date>.xlsx
        "view_audit_log",
        "view_all",           # read applicants/applications/marks/criteria
    },
    UserRole.CONVENER: {
        "set_criteria",       # conveners own their program's thresholds
        "verify_mark",
        "record_decision",
        "export_decisions",
        "view_all",
    },
    UserRole.COMMITTEE_MEMBER: {
        # Committee members currently only need read access — the committee vote
        # itself is captured as free text in AdmissionDecision.decision_reason by
        # whoever finalizes it (convener/admin), not as a structured per-member
        # vote (deliberate scope decision, see AdmissionDecision docstring).
        # If per-member structured voting is added later, a "cast_vote" action
        # would need to be introduced here.
        "view_all",
    },
}


# SERVICE FUNCTIONS:

def authenticate_user(db, email: str, password: str) -> User | None:
    """
    Verify email/password and return the User if valid, None otherwise.
    Does not check is_active here — that's enforced separately in check_permission
    and at the router level, so a deactivated user gets a clear 403 rather than
    a generic "invalid credentials" that hides why login is failing.
    """
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    user = db.query(User).filter_by(email=email).first()
    if user is None:
        return None
    if not pwd_context.verify(password, user.hashed_password):
        return None
    return user


def create_user(db, email: str, username: str, password: str, full_name: str, role: UserRole, created_by: int) -> User:
    """Admin-only (enforced by the router via check_permission before calling this)."""
    from passlib.context import CryptContext
    from app.services import audit_service
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    user = User(
        email=email,
        username=username,
        hashed_password=pwd_context.hash(password),
        full_name=full_name,
        role=role,
    )
    db.add(user)
    db.flush()
    audit_service.log_change(db, created_by, "User", user.id, "create", None, email)
    return user


def check_permission(db, user_id: int, action: str) -> bool:
    """
    Returns True if the given user is active and their role is permitted to
    perform `action`. Routers call this and raise HTTPException(403) on False —
    this function only answers the yes/no question, it doesn't raise itself,
    so it stays reusable outside a request context (e.g. in tests).
    """
    user = db.query(User).get(user_id)
    if user is None or not user.is_active:
        return False
    return action in PERMISSIONS.get(user.role, set())
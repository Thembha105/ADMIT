#Themba Shongwe
#SHNTHE021
"""
user_service.py

Authentication and role-based access control (RBAC) for ADMIT.

"""

from app.models import User, UserRole
from app.services import audit_service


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
        "manage_applicants",  # manually register a new applicant (admin-entered, not import)
        "edit_applicant",     # edit applicant details / motivation review flag
        "create_mark",        # manually enter a mark (e.g. from a transcript)
        "import_data",        # run import_service.import_snapshot() (full ASR bundle)
        "import_marks",       # run a marks-only import (UCT or external, standalone)
        "set_criteria",       # set/update Criteria thresholds
        "verify_mark",        # move a Mark from pending_verification -> verified/rejected
        "record_decision",    # write an AdmissionDecision
        "export_decisions",   # generate the outbound Decisions-<date>.xlsx
        "view_audit_log",
        "view_all",           # read applicants/applications/marks/criteria
    },
    UserRole.CONVENER: {
        "edit_applicant",     # conveners review/edit applicant motivation details
        "create_mark",        # conveners manually enter external (CSC06) marks from transcripts
        "import_marks",       # conveners can run a marks-only import for their program
        "set_criteria",       # conveners own their program's thresholds
        "verify_mark",
        "record_decision",
        "export_decisions",
        "view_all",
    },
    UserRole.COMMITTEE_MEMBER: {
        "record_decision",    # committee members record decisions directly
                              # (e.g. after a committee vote) — previously
                              # read-only here, changed per product decision.
        "view_all",
    },
}


# SERVICE FUNCTIONS:

def authenticate_user(db, username: str, password: str) -> User | None:
    """
    Verify username/password and return the User if valid, None otherwise.

    Matches on username, not email — a login screen conventionally asks for a
    username, and auth.py's LoginRequest schema sends one. Does not check
    is_active here — that's enforced separately in check_permission and at
    the router level, so a deactivated user gets a clear 403 rather than a
    generic "invalid credentials" that hides why login is failing.
    """
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    user = db.query(User).filter_by(username=username).first()
    if user is None:
        return None
    if not pwd_context.verify(password, user.hashed_password):
        return None
    return user


def generate_token(user_id: int, expires_delta) -> str:
    """
    Issues a signed JWT for user_id, expiring after expires_delta (a timedelta).

    "sub" holds the user id as a string — JWT spec requires "sub" to be a
    string claim, and jose will silently produce a token that fails to decode
    later if you pass an int here (get_current_user's jwt.decode expects to
    read this back out). SECRET_KEY/ALGORITHM live in dependencies.py, which
    is also where the token gets verified — import from there rather than
    redefining a second copy that could drift out of sync.
    """
    from datetime import datetime, timezone
    from jose import jwt
    from app.dependencies import SECRET_KEY, ALGORITHM

    expire = datetime.now(timezone.utc) + expires_delta
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_user(db, email: str, username: str, password: str, full_name: str, role: UserRole, created_by: int) -> User:
    """
    Admin-only (enforced by the router via require_permission("manage_users")).
    Raises ValueError on a duplicate email or username rather than letting the
    unique constraint throw a raw IntegrityError — matches the pattern used in
    applicant_service.create_applicant / program_service.create_program.
    """
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    if db.query(User).filter_by(email=email).first() is not None:
        raise ValueError(f"A user with email {email} already exists.")
    if db.query(User).filter_by(username=username).first() is not None:
        raise ValueError(f"A user with username {username} already exists.")

    user = User(
        email=email,
        username=username,
        hashed_password=pwd_context.hash(password),
        full_name=full_name,
        role=role,
    )
    db.add(user)
    db.flush()
    audit_service.log_change(db, "User", user.id, "create", None, email, created_by)
    return user


def get_user(db, user_id: int) -> User | None:
    return db.query(User).get(user_id)


def list_users(db, role: UserRole | None = None, active_only: bool = False) -> list[User]:
    q = db.query(User)
    if role is not None:
        q = q.filter_by(role=role)
    if active_only:
        q = q.filter_by(is_active=True)
    return q.all()


def update_user(db, user_id: int, updates: dict, updated_by: int) -> User:
    """
    Partial update — role changes and activate/deactivate both go through
    here rather than separate endpoints, matching the update_applicant/
    update_program pattern already used elsewhere. `updates` is expected to
    already be filtered to allowed fields by the router's schema (never
    hashed_password — password changes are deliberately not part of this
    path; that would need its own verify-old-password flow, not a plain
    field update).
    """
    user = get_user(db, user_id)
    if user is None:
        raise ValueError(f"No user found with id {user_id}")

    for field_name, new_value in updates.items():
        if new_value is not None and getattr(user, field_name, None) != new_value:
            audit_service.log_change(
                db, "User", user.id, field_name, getattr(user, field_name), new_value, updated_by,
            )
            setattr(user, field_name, new_value)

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
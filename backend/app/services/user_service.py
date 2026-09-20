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
        "manage_users",
        "manage_programs",
        "manage_applicants",
        "edit_applicant",
        "create_mark",
        "enter_marks",       # ADDED: the Marks screen (UCT marks from PeopleSoft)
        "import_data",
        "import_marks",
        "verify_mark",
        "export_decisions",
        "view_audit_log",
        "view_all",
    },
    UserRole.CONVENER: {
        "edit_applicant",
        "create_mark",
        "enter_marks",       # ADDED: the Marks screen (CSC06 marks from transcripts)
        "import_marks",
        "set_criteria",
        "verify_mark",
        "record_decision",   # decide/override directly — authoritative, closes voting
        # REMOVED: "export_decisions" — team decided export is admin-only.
        # Decisions.tsx already hid the export button from conveners; this
        # closes the matching gap on the backend, so a convener can no
        # longer reach POST /api/decisions/export/{program_id} directly
        # (curl/Postman/devtools) even though the UI never offered it.
        "view_all",
    },
    UserRole.COMMITTEE_MEMBER: {
        # CHANGED: "record_decision" (calls POST /api/decisions/ directly) is
        # gone — that would let a member bypass the quorum entirely. In its
        # place: "cast_vote", which only allows casting one structured vote
        # (POST /api/committee-votes/...), still enforcing the one-vote-lock
        # and quorum rule in committee_vote_service.cast_vote(). Their vote is
        # still recorded in the database exactly as before — this only removes
        # the ability to skip voting and record a decision unilaterally.
        "cast_vote",
        # ADDED: the spec has the convener OR committee members enter CSC06
        # marks read off transcripts. Deliberately narrower than create_mark.
        "enter_marks",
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
    if role == UserRole.CONVENER:
        _ensure_no_other_active_convener(db, exclude_user_id=None)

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
    return db.get(User, user_id)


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

    # ADDED: safeguards so the system can't be left without an admin, and
    # the spec's "one programme convener" holds.
    new_role = updates.get("role") or user.role
    new_active = updates["is_active"] if updates.get("is_active") is not None else user.is_active
    if user.role == UserRole.ADMIN and user.is_active and (new_role != UserRole.ADMIN or not new_active):
        if user_id == updated_by:
            raise ValueError("You can't deactivate your own account or remove your own admin role.")
        other_admins = (
            db.query(User)
            .filter(User.role == UserRole.ADMIN, User.is_active.is_(True), User.id != user_id)
            .count()
        )
        if other_admins == 0:
            raise ValueError("This is the last active admin; add another admin first.")
    if new_role == UserRole.CONVENER and new_active:
        _ensure_no_other_active_convener(db, exclude_user_id=user_id)

    for field_name, new_value in updates.items():
        if new_value is not None and getattr(user, field_name, None) != new_value:
            audit_service.log_change(
                db, "User", user.id, field_name, getattr(user, field_name), new_value, updated_by,
            )
            setattr(user, field_name, new_value)

    return user


def _ensure_no_other_active_convener(db, exclude_user_id: int | None) -> None:
    """ADDED: the spec has one programme convener."""
    query = db.query(User).filter(User.role == UserRole.CONVENER, User.is_active.is_(True))
    if exclude_user_id is not None:
        query = query.filter(User.id != exclude_user_id)
    if query.first() is not None:
        raise ValueError("There is already an active convener. Deactivate them first.")


def check_permission(db, user_id: int, action: str) -> bool:
    """
    Returns True if the given user is active and their role is permitted to
    perform `action`. Routers call this and raise HTTPException(403) on False —
    this function only answers the yes/no question, it doesn't raise itself,
    so it stays reusable outside a request context (e.g. in tests).
    """
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return False
    return action in PERMISSIONS.get(user.role, set())
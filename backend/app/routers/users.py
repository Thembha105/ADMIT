"""
app/routers/users.py

User account management: create, list, view, and update (role/active status)
user accounts. Admin-only throughout — see user_service.PERMISSIONS,
"manage_users" is granted to ADMIN alone.

This was a real gap: auth.py only ever handled login/refresh, and nothing
called user_service.create_user() over HTTP — the only accounts that existed
were ones inserted directly into the database. This router is what makes
account creation possible from the frontend at all.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import UserRole
from app.services import user_service
from app.schemas.user import UserCreate, UserUpdate, UserResponse

# ADDED: matches the pattern already in imports.py — see the except blocks
# below for why raw exception text no longer reaches the client. Worth
# being extra careful here specifically: user_service.create_user() takes
# a plaintext password, so nothing about that value should ever land in a
# log line — only non-sensitive identifiers (email, user_id) are logged
# below, never data or password.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("/", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_users")),
    role: UserRole | None = Query(None),
    active_only: bool = Query(False),
):
    """List user accounts, optionally filtered by role or active status."""
    return user_service.list_users(db, role=role, active_only=active_only)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_users")),
):
    user = user_service.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    data: UserCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_users")),
):
    """
    Create a new user account.

    Body:
    {
      "email": "carol@uct.ac.za", "username": "carol_c", "password": "...",
      "full_name": "Carol Convener", "role": "convener"
    }
    """
    try:
        user = user_service.create_user(
            db=db, email=data.email, username=data.username, password=data.password,
            full_name=data.full_name, role=data.role, created_by=current_user.id,
        )
        db.commit()
        return user
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("User creation failed (email=%s)", data.email)
        raise HTTPException(
            status_code=500,
            detail="Could not create the user account. Please try again.",
        )


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    data: UserUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_users")),
):
    """
    Update a user's role or active status (e.g. deactivating someone who's
    left the admissions process — see User.is_active's docstring in models.py).
    Body (all fields optional):
    { "role": "convener", "is_active": false }
    """
    user = user_service.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        updates = {k: v for k, v in data.model_dump().items() if v is not None}
        if not updates:
            return user
        updated = user_service.update_user(db, user_id, updates, updated_by=current_user.id)
        db.commit()
        return updated
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("User update failed (user_id=%s)", user_id)
        raise HTTPException(
            status_code=500,
            detail="Could not update the user account. Please try again.",
        )
#Themba Shongwe
#SHNTHE021

"""
schemas/user.py

Pydantic schemas for auth (login/token) and for the users router
(create/read/update User accounts — admin-only).

Login is by username, not email. That's a real design choice being made here
(not just following whatever the router assumed): User.username is unique
just like User.email, and a login screen conventionally asks for a username
rather than an email — auth.py's own docstring example already showed
{"username": "alice_admin"}. user_service.authenticate_user() has been
updated to match (filters by username, not email).
"""

from datetime import datetime
from pydantic import BaseModel
from app.models import UserRole


class LoginRequest(BaseModel):
    """What the client sends to /api/auth/login."""
    username: str
    password: str


class TokenResponse(BaseModel):
    """
    What /api/auth/login and /api/auth/refresh both return.
    role is a plain string (not UserRole) since this crosses the API boundary
    to the frontend, which just needs the raw value ("admin"/"convener"/...)
    to key its own permission logic — same reasoning schemas elsewhere use
    enums internally but this one is deliberately a str.
    """
    access_token: str
    token_type: str = "bearer"
    user_id: int
    role: str


class UserCreate(BaseModel):
    """
    What an admin sends to create a new account. Plaintext password here is
    expected — it only ever exists in memory for the length of the request;
    user_service.create_user() hashes it immediately and the plaintext is
    never stored or logged (log_change() logs old_value/new_value=email, not
    the password, for exactly this reason).
    """
    email: str
    username: str
    password: str
    full_name: str
    role: UserRole


class UserUpdate(BaseModel):
    """
    Partial update — role changes and activate/deactivate both go through
    this single schema (see user_service.update_user's docstring for why).
    Deliberately excludes password: changing a password should go through
    its own verify-old-password flow, not a plain field update alongside
    unrelated fields like role or is_active.
    """
    full_name: str | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class UserResponse(BaseModel):
    """What the API sends back when reading a user. Never includes hashed_password."""
    id: int
    email: str
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True
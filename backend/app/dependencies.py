
#Themba Shongwe
#SHNTHE021
#dependencies.py - handles how the application talks to the database.
#handles stuff like authentication and authorization.
 
import os
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from jose import JWTError, jwt
from app.database import get_db
from app.models import User, UserRole
 
# SECRET_KEY must come from the environment, never hardcoded.

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is not set. Add SECRET_KEY=<a long random string> to .env — "
        "generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
    )
ALGORITHM = "HS256"

# How long an issued access token stays valid. Configurable via .env
# (ACCESS_TOKEN_EXPIRE_HOURS) rather than hardcoded, since login and refresh
# in auth.py both need the same value and shouldn't drift out of sync.
ACCESS_TOKEN_EXPIRE_HOURS = int(os.getenv("ACCESS_TOKEN_EXPIRE_HOURS") or 8)  # CHANGED: 8 hours if unset, instead of crashing at start-up

# tokenUrl points at the login endpoint that issues tokens. This is what was
# missing before — oauth2_scheme was referenced but never created, so every
# router that depended on get_current_user failed at import time.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
 
 
# Authentication
def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """
    Verify token and return current user. Also rejects deactivated accounts —
    a valid, unexpired token belonging to a deactivated user should still be
    refused, or is_active becomes meaningless the moment someone is deactivated
    mid-session.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: int = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
 
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="User account is inactive")
    return user
 
 
def require_permission(action: str):
    """
    Returns a dependency that checks whether the current user's role is
    permitted to perform `action`, per user_service.PERMISSIONS.
 
    Replaces the old require_role(required_role) — that checked for one exact
    role, so any endpoint three roles were meant to share (e.g. CONVENER +
    COMMITTEE_MEMBER both need "view_all") had no way to express that short of
    calling require_role multiple times, which FastAPI's Depends doesn't
    support directly. Permission-based checks let multiple roles share access
    to an action without hardcoding which roles those are into every router —
    that mapping lives in one place (user_service.PERMISSIONS).
    """
    def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        from app.services.user_service import PERMISSIONS
        if action not in PERMISSIONS.get(current_user.role, set()):
            raise HTTPException(status_code=403, detail=f"Not authorized to {action}")
        return current_user
    return permission_checker
 
























































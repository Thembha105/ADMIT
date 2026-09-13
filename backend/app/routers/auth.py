"""
app/routers/auth.py

Authentication endpoints: login and token generation.
Used by all users (admin, convenor, committee) to authenticate.

Requires: user_service with authenticate_user() and generate_token() functions.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from datetime import timedelta

from app.database import get_db
from app.dependencies import get_current_user, ACCESS_TOKEN_EXPIRE_HOURS
from app.services import user_service
from app.schemas.user import LoginRequest, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])

# ════════════════════════════════════════════════════════════════════════════
# LOGIN - Authenticate user and return token
# ════════════════════════════════════════════════════════════════════════════

@router.post("/login", response_model=TokenResponse)
def login(
    credentials: LoginRequest,
    db: Session = Depends(get_db)
):
    """
    Authenticate user by username and password.
    Returns JWT token on success.
    
    Body:
    {
      "username": "alice_admin",
      "password": "secure_password"
    }
    
    Returns:
    {
      "access_token": "eyJhbGciOiJIUzI1NiIs...",
      "token_type": "bearer",
      "user_id": 1,
      "role": "admin"
    }
    """
    # Authenticate user (check username/password)
    user = user_service.authenticate_user(db, credentials.username, credentials.password)
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive"
        )
    
    # Generate JWT token
    access_token_expires = timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    token = user_service.generate_token(
        user_id=user.id,
        expires_delta=access_token_expires
    )
    
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user.id,
        role=user.role.value
    )


# ════════════════════════════════════════════════════════════════════════════
# TOKEN REFRESH - Get new token (optional — for extended sessions)
# ════════════════════════════════════════════════════════════════════════════

@router.post("/refresh", response_model=TokenResponse)
def refresh_token(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),  # requires a valid, unexpired token
):
    """
    Refresh JWT token (extend session without re-authenticating).
    Requires: valid access_token in Authorization header.

    get_current_user already raises 401 for a missing/invalid/expired token
    (and 403 for a deactivated account), so there's no separate "not
    authenticated" check needed here — by the time this function body runs,
    current_user is guaranteed valid.

    Returns:
    {
      "access_token": "eyJhbGciOiJIUzI1NiIs...",
      "token_type": "bearer",
      "user_id": 1,
      "role": "admin"
    }
    """
    access_token_expires = timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    token = user_service.generate_token(
        user_id=current_user.id,
        expires_delta=access_token_expires
    )
    
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=current_user.id,
        role=current_user.role.value
    )

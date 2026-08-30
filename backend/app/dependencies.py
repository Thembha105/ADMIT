#Themba Shongwe
#SHNTHE021
#dependencies.py - handles how the application talks to the database.
#handles stuff like authentication and authorization.

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session
from jose import JWTError, jwt
from datetime import datetime, timedelta
from app.database import get_db
from app.models import User, UserRole

SECRET_KEY = "your-secret-key-here"  # Put in .env
ALGORITHM = "HS256"


#Authentication
def get_current_user(# get OAuth2 from FastAPI
    token: str = Depends(oauth2_scheme),db: Session = Depends(get_db)
) -> User:
    """Verify token and return current user."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: int = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = db.query(User).get(user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def require_role(required_role: UserRole):#Authorization
    """Return a dependency that checks if user has the role."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role != required_role:
            raise HTTPException(status_code=403, detail="Not authorized")
        return current_user
    return role_checker
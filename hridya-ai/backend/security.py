"""
JWT helpers. SECRET_KEY, ALGORITHM and the token lifetime come from
backend/.env, loaded by absolute path.
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from database import get_db
from models import User

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")

SECRET_KEY = (os.getenv("SECRET_KEY") or "").strip()
ALGORITHM = (os.getenv("ALGORITHM") or "").strip() or "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES") or 60)

# HTTPBearer makes Swagger show an Authorize button where this is used.
bearer_scheme = HTTPBearer(auto_error=False)


_MISSING_SECRET = (
    "Server authentication is not configured: SECRET_KEY is empty in "
    "backend/.env. Generate one with "
    "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
)


def ensure_secret_key() -> None:
    """Called before anything writes data it would then fail to authenticate."""
    if not SECRET_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_MISSING_SECRET,
        )


def create_access_token(data: dict) -> str:
    ensure_secret_key()

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode({**data, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def verify_access_token(token: str):
    if not SECRET_KEY:
        return None

    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing, invalid, or expired bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise credentials_exception

    payload = verify_access_token(credentials.credentials)
    try:
        user_id = int(payload["sub"])
    except (TypeError, KeyError, ValueError):
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception

    return user

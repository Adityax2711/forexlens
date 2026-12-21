"""Shared FastAPI dependencies."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthError
from app.core.security import decode_access_token, hash_password
from app.database.session import get_db
from app.models import User
from app.services.forex_service import ForexService

bearer = HTTPBearer(auto_error=False, description="Optional JWT bearer token")

DB = Annotated[Session, Depends(get_db)]

GUEST_EMAIL = "workspace@forexlens.app"
_GUEST_PW_HASH: str | None = None


def _guest_hash() -> str:
    global _GUEST_PW_HASH
    if _GUEST_PW_HASH is None:
        _GUEST_PW_HASH = hash_password("ForexLensGuestWorkspace1!")
    return _GUEST_PW_HASH


def get_or_create_guest_user(db: Session) -> User:
    """Return the built-in default workspace user for open (no-login) mode."""
    user = db.scalar(select(User).where(User.email == GUEST_EMAIL))
    if user:
        return user
    user = User(email=GUEST_EMAIL, full_name="ForexLens User", password_hash=_guest_hash())
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(User).where(User.email == GUEST_EMAIL))
        if existing:
            return existing
        raise


def _user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    sub = decode_access_token(token)
    if not sub or not sub.isdigit():
        return None
    user = db.get(User, int(sub))
    return user if user and user.is_active else None


def get_optional_user(
    db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None
) -> User | None:
    user = _user_from_token(db, creds.credentials if creds else None)
    if user is not None:
        return user
    if not get_settings().require_auth:
        return get_or_create_guest_user(db)
    return None


def get_current_user(
    db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None
) -> User:
    user = _user_from_token(db, creds.credentials if creds else None)
    if user is not None:
        return user
    if not get_settings().require_auth:
        return get_or_create_guest_user(db)
    raise AuthError("Authentication required or token invalid")


def get_forex(db: DB) -> ForexService:
    return ForexService(db)


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
Forex = Annotated[ForexService, Depends(get_forex)]

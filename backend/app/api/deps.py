"""Shared FastAPI dependencies."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AuthError
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models import User
from app.services.forex_service import ForexService

bearer = HTTPBearer(auto_error=False, description="JWT from POST /auth/login")

DB = Annotated[Session, Depends(get_db)]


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
    return _user_from_token(db, creds.credentials if creds else None)


def get_current_user(
    db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None
) -> User:
    user = _user_from_token(db, creds.credentials if creds else None)
    if user is None:
        raise AuthError("Authentication required or token invalid")
    return user


def get_forex(db: DB) -> ForexService:
    return ForexService(db)


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
Forex = Annotated[ForexService, Depends(get_forex)]

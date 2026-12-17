from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.core.errors import AuthError, ConflictError, NotFoundError
from app.core.security import create_access_token, hash_password, needs_rehash, verify_password
from app.models import Bank, Card, User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut, UserUpdate

router = APIRouter(tags=["auth"])

# Verified against a throwaway hash so unknown emails take the same time as wrong passwords.
_DUMMY_HASH = hash_password("not-a-real-password-1")


@router.post("/auth/register", response_model=TokenOut, status_code=201, summary="Create an account")
def register(payload: RegisterIn, db: DB) -> TokenOut:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ConflictError("An account with this email already exists")
    user = User(email=email, full_name=payload.full_name, password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("An account with this email already exists") from exc
    return TokenOut(access_token=create_access_token(user.id), user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenOut, summary="Log in and receive a bearer token")
def login(payload: LoginIn, db: DB) -> TokenOut:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        raise AuthError("Incorrect email or password")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()
    return TokenOut(access_token=create_access_token(user.id), user=UserOut.model_validate(user))


@router.get("/users/me", response_model=UserOut, summary="Current user profile")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/users/me", response_model=UserOut, summary="Update profile and preferences")
def update_me(payload: UserUpdate, user: CurrentUser, db: DB) -> UserOut:
    data = payload.model_dump(exclude_unset=True)
    if data.get("preferred_bank_id") is not None and not db.get(Bank, data["preferred_bank_id"]):
        raise NotFoundError("Bank not found")
    if data.get("preferred_card_id") is not None and not db.get(Card, data["preferred_card_id"]):
        raise NotFoundError("Card not found")
    if "default_currency" in data and data["default_currency"]:
        data["default_currency"] = data["default_currency"].upper()
    for k, v in data.items():
        setattr(user, k, v)
    db.commit()
    return UserOut.model_validate(user)

import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_jwt_algorithm, get_jwt_expire_minutes, get_jwt_secret
from app.models import User

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_password_hasher = PasswordHasher()
_dummy_password_hash = _password_hasher.hash(secrets.token_urlsafe(32))


class DuplicateEmailError(Exception):
    pass


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 320 or _EMAIL_PATTERN.fullmatch(normalized) is None:
        raise ValueError("A valid email address is required.")
    return normalized


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def _is_duplicate_email_error(error: IntegrityError) -> bool:
    constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if constraint_name == "uq_users_email":
        return True
    message = str(error.orig).lower()
    return "uq_users_email" in message or "unique constraint failed: users.email" in message


def create_user(session: Session, email: str, password: str) -> User:
    user = User(email=normalize_email(email), password_hash=hash_password(password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _is_duplicate_email_error(exc):
            raise DuplicateEmailError from exc
        raise
    session.refresh(user)
    return user


def authenticate_user(session: Session, email: str, password: str) -> User | None:
    try:
        normalized_email = normalize_email(email)
    except ValueError:
        verify_password(password, _dummy_password_hash)
        return None

    user = session.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        verify_password(password, _dummy_password_hash)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_access_token(user_id: int) -> str:
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=get_jwt_expire_minutes())
    return jwt.encode(
        {"sub": str(user_id), "iat": issued_at, "exp": expires_at},
        get_jwt_secret(),
        algorithm=get_jwt_algorithm(),
    )

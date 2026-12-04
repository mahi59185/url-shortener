from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import (
    get_login_rate_limit,
    get_rate_limit_window_seconds,
    get_signup_rate_limit,
)
from app.db.session import get_session
from app.models import User
from app.schemas.auth import AuthCredentials, AuthToken, UserRead
from app.services.auth import (
    DuplicateEmailError,
    authenticate_user,
    create_access_token,
    create_user,
)
from app.services.rate_limiter import (
    RedisRateLimiter,
    enforce_rate_limit,
    get_rate_limiter,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


@router.post("/signup", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def signup(
    payload: AuthCredentials,
    request: Request,
    session: Session = Depends(get_session),
    limiter: RedisRateLimiter = Depends(get_rate_limiter),
) -> User:
    enforce_rate_limit(
        limiter,
        scope="signup",
        identity=_client_ip(request),
        limit=get_signup_rate_limit(),
        window_seconds=get_rate_limit_window_seconds(),
    )
    try:
        return create_user(session, payload.email, payload.password)
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc


@router.post("/login", response_model=AuthToken)
def login(
    payload: AuthCredentials,
    request: Request,
    session: Session = Depends(get_session),
    limiter: RedisRateLimiter = Depends(get_rate_limiter),
) -> AuthToken:
    enforce_rate_limit(
        limiter,
        scope="login",
        identity=_client_ip(request),
        limit=get_login_rate_limit(),
        window_seconds=get_rate_limit_window_seconds(),
    )
    user = authenticate_user(session, payload.email, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthToken(access_token=create_access_token(user.id))

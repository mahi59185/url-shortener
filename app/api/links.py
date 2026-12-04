from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (
    get_link_create_rate_limit,
    get_rate_limit_window_seconds,
)
from app.db.session import get_session
from app.dependencies.auth import get_current_user
from app.models import Link, User
from app.schemas.link import LinkCreate, LinkCreated, LinkRead
from app.services.links import ShortCodeGenerationError, create_link, delete_link
from app.services.rate_limiter import (
    RedisRateLimiter,
    enforce_rate_limit,
    get_rate_limiter,
)
from app.services.redirects import REDIRECT_CACHE_PREFIX
from app.services.redis_cache import RedisLinkCache, get_redis_link_cache

router = APIRouter()


@router.post("/links", response_model=LinkCreated, status_code=status.HTTP_201_CREATED)
def create_short_link(
    payload: LinkCreate,
    request: Request,
    session: Session = Depends(get_session),
    cache: RedisLinkCache = Depends(get_redis_link_cache),
    current_user: User = Depends(get_current_user),
    limiter: RedisRateLimiter = Depends(get_rate_limiter),
) -> LinkCreated:
    enforce_rate_limit(
        limiter,
        scope="link-create",
        identity=str(current_user.id),
        limit=get_link_create_rate_limit(),
        window_seconds=get_rate_limit_window_seconds(),
    )
    try:
        link = create_link(session, payload.original_url, user_id=current_user.id)
    except ShortCodeGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    cache.delete(f"{REDIRECT_CACHE_PREFIX}{link.short_code}")
    return LinkCreated(
        short_code=link.short_code,
        short_url=str(request.base_url).rstrip("/") + "/" + link.short_code,
    )


@router.get("/links", response_model=list[LinkRead])
def list_links(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[Link]:
    statement = (
        select(Link)
        .where(Link.user_id == current_user.id)
        .order_by(Link.created_at.desc(), Link.id.desc())
    )
    return list(session.scalars(statement))


@router.delete("/links/{short_code}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_short_link(
    short_code: str,
    session: Session = Depends(get_session),
    cache: RedisLinkCache = Depends(get_redis_link_cache),
    current_user: User = Depends(get_current_user),
) -> Response:
    if not delete_link(session, short_code, cache, user_id=current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)

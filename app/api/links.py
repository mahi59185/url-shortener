from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.schemas.link import LinkCreate, LinkCreated
from app.services.links import ShortCodeGenerationError, create_link, delete_link
from app.services.redirects import REDIRECT_CACHE_PREFIX
from app.services.redis_cache import RedisLinkCache, get_redis_link_cache

router = APIRouter()


@router.post("/links", response_model=LinkCreated, status_code=status.HTTP_201_CREATED)
def create_short_link(
    payload: LinkCreate,
    request: Request,
    session: Session = Depends(get_session),
    cache: RedisLinkCache = Depends(get_redis_link_cache),
) -> LinkCreated:
    try:
        link = create_link(session, payload.original_url)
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


@router.delete("/links/{short_code}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_short_link(
    short_code: str,
    session: Session = Depends(get_session),
    cache: RedisLinkCache = Depends(get_redis_link_cache),
) -> Response:
    if not delete_link(session, short_code, cache):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)

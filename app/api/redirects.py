import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.services.clicks import record_click_after_response
from app.services.redirects import get_redirectable_link
from app.services.redis_cache import RedisLinkCache, get_redis_link_cache

router = APIRouter()


@router.get("/{short_code}", response_class=RedirectResponse)
def redirect_short_link(
    short_code: str,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    cache: RedisLinkCache = Depends(get_redis_link_cache),
) -> RedirectResponse:
    if re.fullmatch(r"[A-Za-z0-9]{7}", short_code) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    link = get_redirectable_link(session, short_code, cache)
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    if link.id is not None:
        background_tasks.add_task(
            record_click_after_response,
            link.id,
            request.headers.get("referer"),
            request.headers.get("user-agent"),
        )
    return RedirectResponse(url=link.original_url, status_code=status.HTTP_302_FOUND)

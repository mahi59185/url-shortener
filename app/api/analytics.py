from io import BytesIO
from pathlib import Path

import segno
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_base_url
from app.db.session import get_session
from app.dependencies.auth import get_current_user
from app.models import Link, User
from app.schemas.analytics import LinkStats
from app.services.clicks import get_link_stats

router = APIRouter()
ANALYTICS_PAGE = Path(__file__).resolve().parents[1] / "static" / "analytics.html"


def _get_owned_link(session: Session, short_code: str, user_id: int) -> Link:
    link = session.scalar(
        select(Link).where(Link.short_code == short_code, Link.user_id == user_id)
    )
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Link not found.",
        )
    return link


@router.get("/links/{short_code}/stats", response_model=LinkStats)
def link_stats(
    short_code: str,
    days: int = Query(default=30, ge=1, le=365),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    link = _get_owned_link(session, short_code, current_user.id)
    return get_link_stats(session, link.id, days)


@router.get("/links/{short_code}/qr")
def link_qr(
    short_code: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    _get_owned_link(session, short_code, current_user.id)
    short_url = f"{get_base_url()}/{short_code}"
    qr = segno.make(short_url)
    output = BytesIO()
    qr.save(output, kind="svg", scale=5)
    return Response(output.getvalue(), media_type="image/svg+xml")


@router.get("/analytics", response_class=FileResponse, include_in_schema=False)
def analytics_page() -> FileResponse:
    return FileResponse(ANALYTICS_PAGE, media_type="text/html")

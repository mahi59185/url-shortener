import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.services.redirects import get_redirectable_link

router = APIRouter()


@router.get("/{short_code}", response_class=RedirectResponse)
def redirect_short_link(
    short_code: str,
    session: Session = Depends(get_session),
) -> RedirectResponse:
    if re.fullmatch(r"[A-Za-z0-9]{7}", short_code) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    link = get_redirectable_link(session, short_code)
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found.")

    return RedirectResponse(url=link.original_url, status_code=status.HTTP_302_FOUND)

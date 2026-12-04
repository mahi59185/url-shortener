from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.schemas.link import LinkCreate, LinkCreated
from app.services.links import ShortCodeGenerationError, create_link

router = APIRouter()


@router.post("/links", response_model=LinkCreated, status_code=status.HTTP_201_CREATED)
def create_short_link(
    payload: LinkCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> LinkCreated:
    try:
        link = create_link(session, payload.original_url)
    except ShortCodeGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return LinkCreated(
        short_code=link.short_code,
        short_url=str(request.base_url).rstrip("/") + "/" + link.short_code,
    )

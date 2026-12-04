from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Link


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_expired(expires_at: datetime, *, now: datetime | None = None) -> bool:
    current_time = now or datetime.now(timezone.utc)
    return _as_utc(expires_at) <= _as_utc(current_time)


def get_redirectable_link(session: Session, short_code: str) -> Link | None:
    statement = select(Link).where(
        Link.short_code == short_code,
        Link.is_active.is_(True),
    )
    link = session.scalar(statement)
    if link is None or (
        link.expires_at is not None and is_expired(link.expires_at)
    ):
        return None
    return link

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Link
from app.services.redirects import REDIRECT_CACHE_PREFIX
from app.services.redis_cache import RedisLinkCache, redis_link_cache
from app.services.short_codes import generate_short_code

MAX_CODE_GENERATION_ATTEMPTS = 5


class ShortCodeGenerationError(Exception):
    pass


def delete_link(
    session: Session,
    short_code: str,
    cache: RedisLinkCache = redis_link_cache,
    *,
    user_id: int | None = None,
) -> bool:
    statement = select(Link).where(Link.short_code == short_code)
    if user_id is not None:
        statement = statement.where(Link.user_id == user_id)
    link = session.scalar(statement)
    if link is None:
        return False
    link.is_active = False
    session.commit()
    cache.delete(f"{REDIRECT_CACHE_PREFIX}{short_code}")
    return True


def _is_short_code_unique_violation(error: IntegrityError) -> bool:
    constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if constraint_name == "ix_links_short_code":
        return True

    message = str(error.orig).lower()
    return "unique constraint failed: links.short_code" in message


def create_link(
    session: Session,
    original_url: str,
    code_generator: Callable[[], str] | None = None,
    *,
    user_id: int | None = None,
) -> Link:
    generate_code = code_generator or generate_short_code

    for _ in range(MAX_CODE_GENERATION_ATTEMPTS):
        short_code = generate_code()
        existing_link = session.scalar(select(Link).where(Link.short_code == short_code))
        if existing_link is not None:
            continue

        link = Link(short_code=short_code, original_url=original_url, user_id=user_id)
        session.add(link)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            if not _is_short_code_unique_violation(exc):
                raise
            continue

        session.refresh(link)
        return link

    raise ShortCodeGenerationError(
        f"Could not generate an available short code after "
        f"{MAX_CODE_GENERATION_ATTEMPTS} attempts."
    )

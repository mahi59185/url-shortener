import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_negative_cache_ttl_seconds, get_redirect_cache_ttl_seconds
from app.models import Link
from app.services.redis_cache import RedisLinkCache, redis_link_cache

REDIRECT_CACHE_PREFIX = "url_shortener:redirect:v2:"
NOT_FOUND_CACHE_VALUE = '{"found":false}'


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_expired(expires_at: datetime, *, now: datetime | None = None) -> bool:
    current_time = now or datetime.now(timezone.utc)
    return _as_utc(expires_at) <= _as_utc(current_time)


def _cache_key(short_code: str) -> str:
    return f"{REDIRECT_CACHE_PREFIX}{short_code}"


def _cache_link(cache: RedisLinkCache, key: str, link: Link) -> None:
    ttl = get_redirect_cache_ttl_seconds()
    if link.expires_at is not None:
        remaining_seconds = (_as_utc(link.expires_at) - datetime.now(timezone.utc)).total_seconds()
        ttl = min(ttl, int(remaining_seconds))
    if ttl <= 0:
        return

    cache.set(
        key,
        json.dumps(
            {
                "found": True,
                "link_id": link.id,
                "original_url": link.original_url,
                "is_active": link.is_active,
                "expires_at": link.expires_at.isoformat() if link.expires_at else None,
            }
        ),
        ttl,
    )


def _link_from_cache(
    cache: RedisLinkCache,
    key: str,
    short_code: str,
    cached_value: str,
) -> Link | None:
    try:
        value = json.loads(cached_value)
        if value.get("found") is False:
            return None
        expires_at = (
            datetime.fromisoformat(value["expires_at"]) if value.get("expires_at") else None
        )
        if value.get("is_active") is not True or (
            expires_at is not None and is_expired(expires_at)
        ):
            cache.delete(key)
            return None
        original_url = value["original_url"]
        link_id = int(value["link_id"])
    except (AttributeError, KeyError, TypeError, ValueError):
        cache.delete(key)
        return None

    return Link(
        id=link_id,
        short_code=short_code,
        original_url=original_url,
        is_active=True,
        expires_at=expires_at,
    )


def get_redirectable_link(
    session: Session,
    short_code: str,
    cache: RedisLinkCache = redis_link_cache,
) -> Link | None:
    key = _cache_key(short_code)
    cached_value = cache.get(key)
    if cached_value is not None:
        cached_link = _link_from_cache(cache, key, short_code, cached_value)
        if cached_link is not None or cached_value == NOT_FOUND_CACHE_VALUE:
            return cached_link

    statement = select(Link).where(
        Link.short_code == short_code,
        Link.is_active.is_(True),
    )
    link = session.scalar(statement)
    if link is None or (
        link.expires_at is not None and is_expired(link.expires_at)
    ):
        cache.set(key, NOT_FOUND_CACHE_VALUE, get_negative_cache_ttl_seconds())
        return None
    _cache_link(cache, key, link)
    return link

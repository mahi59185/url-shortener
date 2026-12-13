import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import Session

import app.api.links as links_api
from app.db.session import get_session
from app.main import app
from app.models import Link, User
from app.services import redis_cache
from app.services.links import delete_link
from app.services.redirects import (
    NOT_FOUND_CACHE_VALUE,
    REDIRECT_CACHE_PREFIX,
    get_redirectable_link,
)
from app.services.redis_cache import RedisLinkCache, get_redis_link_cache


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.deleted: list[str] = []
        self.fail_reads = False
        self.fail_writes = False

    def get(self, key: str) -> str | None:
        if self.fail_reads:
            raise RedisConnectionError("Redis unavailable")
        return self.values.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        if self.fail_writes:
            raise RedisConnectionError("Redis unavailable")
        self.values[key] = value
        self.ttls[key] = ttl

    def delete(self, key: str) -> None:
        self.deleted.append(key)
        self.values.pop(key, None)


def _cached_link(
    url: str,
    *,
    link_id: int = 1,
    expires_at: datetime | None = None,
    active: bool = True,
) -> str:
    return json.dumps(
        {
            "found": True,
            "link_id": link_id,
            "original_url": url,
            "is_active": active,
            "expires_at": expires_at.isoformat() if expires_at else None,
        }
    )


def test_redirect_cache_hit_does_not_query_database(
    session: Session, monkeypatch
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    key = f"{REDIRECT_CACHE_PREFIX}Cached1"
    fake.values[key] = _cached_link("https://cached.example/")
    monkeypatch.setattr(
        session,
        "scalar",
        lambda statement: (_ for _ in ()).throw(AssertionError()),
    )
    monkeypatch.setattr(redis_cache, "CACHE_HITS", 0)
    monkeypatch.setattr(redis_cache, "CACHE_MISSES", 0)

    link = get_redirectable_link(session, "Cached1", cache)

    assert link is not None
    assert link.original_url == "https://cached.example/"
    assert redis_cache.get_cache_counters() == (1, 0)


def test_redirect_cache_miss_reads_database_and_caches_url(session: Session) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    link = Link(short_code="Miss001", original_url="https://database.example/")
    session.add(link)
    session.commit()

    result = get_redirectable_link(session, "Miss001", cache)

    key = f"{REDIRECT_CACHE_PREFIX}Miss001"
    assert result is not None
    assert result.original_url == "https://database.example/"
    cached_value = json.loads(fake.values[key])
    assert cached_value["original_url"] == "https://database.example/"
    assert cached_value["link_id"] == link.id
    assert fake.ttls[key] == 300


def test_negative_cache_uses_short_ttl_and_avoids_second_database_read(
    session: Session, monkeypatch
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    first_read = session.scalar
    reads = 0

    def count_database_reads(statement):
        nonlocal reads
        reads += 1
        return first_read(statement)

    monkeypatch.setattr(session, "scalar", count_database_reads)
    monkeypatch.setattr(redis_cache, "CACHE_HITS", 0)
    monkeypatch.setattr(redis_cache, "CACHE_MISSES", 0)

    assert get_redirectable_link(session, "Missing", cache) is None
    key = f"{REDIRECT_CACHE_PREFIX}Missing"
    assert fake.values[key] == NOT_FOUND_CACHE_VALUE
    assert fake.ttls[key] == 30
    assert get_redirectable_link(session, "Missing", cache) is None

    assert reads == 1
    assert redis_cache.get_cache_counters() == (1, 1)


def test_delete_deactivates_link_and_invalidates_cache(session: Session) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    link = Link(short_code="Delete1", original_url="https://example.com/")
    session.add(link)
    session.commit()
    key = f"{REDIRECT_CACHE_PREFIX}Delete1"
    fake.values[key] = _cached_link(link.original_url)

    assert delete_link(session, "Delete1", cache)

    assert fake.deleted == [key]
    assert fake.get(key) is None
    assert link.is_active is False
    assert get_redirectable_link(session, "Delete1", cache) is None


def test_delete_endpoint_invalidates_cached_link(
    client: TestClient, session: Session, auth_headers: dict[str, str]
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    owner = session.query(User).filter_by(email="owner@example.test").one()
    link = Link(
        short_code="DelAPI1",
        original_url="https://example.com/",
        user_id=owner.id,
    )
    session.add(link)
    session.commit()
    key = f"{REDIRECT_CACHE_PREFIX}DelAPI1"
    fake.values[key] = _cached_link(link.original_url)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_redis_link_cache] = lambda: cache

    response = client.delete("/links/DelAPI1", headers=auth_headers)

    assert response.status_code == 204
    assert key in fake.deleted
    assert session.get(Link, link.id).is_active is False


def test_create_endpoint_invalidates_negative_cache(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    key = f"{REDIRECT_CACHE_PREFIX}Created1"
    fake.values[key] = NOT_FOUND_CACHE_VALUE
    app.dependency_overrides[get_redis_link_cache] = lambda: cache
    monkeypatch.setattr(
        links_api,
        "create_link",
        lambda session, original_url, *, user_id: Link(
            short_code="Created1",
            original_url=original_url,
            user_id=user_id,
        ),
    )

    response = client.post(
        "/links",
        json={"original_url": "https://new.example/"},
        headers=auth_headers,
    )

    assert response.status_code == 201
    assert key in fake.deleted


def test_redis_failure_falls_back_to_database_and_logs_warning(
    session: Session, caplog
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    fake.fail_reads = True
    fake.fail_writes = True
    link = Link(short_code="Fallback", original_url="https://database.example/")
    session.add(link)
    session.commit()

    with caplog.at_level(logging.WARNING):
        result = get_redirectable_link(session, "Fallback", cache)

    assert result is not None
    assert result.original_url == "https://database.example/"
    assert "Redis read failed" in caplog.text
    assert "Redis write failed" in caplog.text


def test_disabled_redirect_cache_skips_redis_and_reads_database(
    session: Session, monkeypatch, caplog
) -> None:
    fake = FakeRedis()
    fake.fail_reads = True
    fake.fail_writes = True
    cache = RedisLinkCache(client=fake, enabled=False)
    link = Link(short_code="NoCache1", original_url="https://database.example/")
    session.add(link)
    session.commit()
    monkeypatch.setattr(redis_cache, "CACHE_HITS", 0)
    monkeypatch.setattr(redis_cache, "CACHE_MISSES", 0)

    with caplog.at_level(logging.WARNING):
        result = get_redirectable_link(session, "NoCache1", cache)

    assert result is not None
    assert result.original_url == "https://database.example/"
    assert fake.values == {}
    assert fake.deleted == []
    assert "Redis read failed" not in caplog.text
    assert "Redis write failed" not in caplog.text
    assert redis_cache.get_cache_counters() == (0, 1)


def test_expired_cached_link_is_deleted_and_never_redirected(session: Session) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    short_code = "Expire1"
    key = f"{REDIRECT_CACHE_PREFIX}{short_code}"
    expiry = datetime.now(timezone.utc) - timedelta(minutes=1)
    fake.values[key] = _cached_link("https://expired.example/", expires_at=expiry)
    session.add(
        Link(short_code=short_code, original_url="https://expired.example/", expires_at=expiry)
    )
    session.commit()

    result = get_redirectable_link(session, short_code, cache)

    assert result is None
    assert key in fake.deleted
    assert fake.values[key] == NOT_FOUND_CACHE_VALUE


def test_inactive_cached_link_is_deleted_and_never_redirected(session: Session) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    short_code = "Inactv1"
    key = f"{REDIRECT_CACHE_PREFIX}{short_code}"
    fake.values[key] = _cached_link("https://inactive.example/", active=False)
    session.add(
        Link(
            short_code=short_code,
            original_url="https://inactive.example/",
            is_active=False,
        )
    )
    session.commit()

    result = get_redirectable_link(session, short_code, cache)

    assert result is None
    assert key in fake.deleted
    assert fake.values[key] == NOT_FOUND_CACHE_VALUE


def test_expiring_link_cache_ttl_does_not_exceed_remaining_lifetime(
    session: Session, monkeypatch
) -> None:
    fake = FakeRedis()
    cache = RedisLinkCache(client=fake)
    short_code = "ShortTL"
    expiry = datetime.now(timezone.utc) + timedelta(seconds=5)
    session.add(
        Link(short_code=short_code, original_url="https://soon.example/", expires_at=expiry)
    )
    session.commit()

    result = get_redirectable_link(session, short_code, cache)

    key = f"{REDIRECT_CACHE_PREFIX}{short_code}"
    assert result is not None
    assert 0 < fake.ttls[key] <= 5

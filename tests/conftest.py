import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-only-jwt-secret-not-for-production"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_EXPIRE_MINUTES"] = "30"

from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models import Click, Link, User  # noqa: F401
from app.services.auth import create_access_token
from app.services.rate_limiter import get_rate_limiter
from app.services.redis_cache import get_redis_link_cache


class TestRateLimiter:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def hit(self, key: str, limit: int, window_seconds: int) -> int | None:
        count = self.counts.get(key, 0) + 1
        self.counts[key] = count
        return window_seconds if count > limit else None


class TestRedisCache:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)


@pytest.fixture
def session(tmp_path: Path) -> Generator[Session, None, None]:
    database_path = tmp_path / "test.db"
    engine = create_engine(
        URL.create("sqlite", database=str(database_path)),
        connect_args={"check_same_thread": False},
    )
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
    Base.metadata.create_all(engine)
    test_session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with test_session_factory() as test_session:
        yield test_session
    engine.dispose()


@pytest.fixture
def client(session: Session) -> Generator[TestClient, None, None]:
    test_cache = TestRedisCache()
    test_rate_limiter = TestRateLimiter()

    def override_get_session() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_redis_link_cache] = lambda: test_cache
    app.dependency_overrides[get_rate_limiter] = lambda: test_rate_limiter
    try:
        with TestClient(app, follow_redirects=False) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def auth_headers(session: Session) -> dict[str, str]:
    user = User(email="owner@example.test", password_hash="not-used-in-this-fixture")
    session.add(user)
    session.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}

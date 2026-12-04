import logging

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import Session

from app.main import app
from app.services.auth import create_user
from app.services.rate_limiter import RedisRateLimiter, get_rate_limiter

_PASSWORD = "correct-horse-battery"


class UnavailableRedis:
    def __init__(self) -> None:
        self.calls = 0

    def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> object:
        self.calls += 1
        raise RedisConnectionError("Redis unavailable")


class ResultRedis:
    def __init__(self, result: object) -> None:
        self.result = result

    def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> object:
        return self.result


def test_redis_rate_limiter_allows_under_limit_and_returns_retry_ttl() -> None:
    limiter = RedisRateLimiter(client=ResultRedis([2, 45]))

    assert limiter.hit("test-key", limit=2, window_seconds=60) is None

    over_limit = RedisRateLimiter(client=ResultRedis([3, 45]))
    assert over_limit.hit("test-key", limit=2, window_seconds=60) == 45


def test_redis_rate_limiter_fails_open_on_malformed_response(caplog) -> None:
    limiter = RedisRateLimiter(client=ResultRedis(["not-a-count", 45]))

    caplog.set_level(logging.WARNING, logger="app.services.rate_limiter")
    assert limiter.hit("test-key", limit=1, window_seconds=60) is None

    assert "invalid response; allowing request" in caplog.text


def test_signup_rate_limit_returns_retry_after(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setenv("SIGNUP_RATE_LIMIT", "1")
    first = client.post(
        "/auth/signup",
        json={"email": "first@example.com", "password": _PASSWORD},
    )
    limited = client.post(
        "/auth/signup",
        json={"email": "second@example.com", "password": _PASSWORD},
    )

    assert first.status_code == 201
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_login_rate_limit_returns_retry_after(
    client: TestClient, session: Session, monkeypatch
) -> None:
    create_user(session, "login@example.com", _PASSWORD)
    monkeypatch.setenv("LOGIN_RATE_LIMIT", "1")
    payload = {"email": "login@example.com", "password": _PASSWORD}

    first = client.post("/auth/login", json=payload)
    limited = client.post("/auth/login", json=payload)

    assert first.status_code == 200
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_link_create_rate_limit_is_per_user(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    monkeypatch.setenv("LINK_CREATE_RATE_LIMIT", "1")
    payload = {"original_url": "https://example.com/"}

    first = client.post("/links", json=payload, headers=auth_headers)
    limited = client.post("/links", json=payload, headers=auth_headers)

    assert first.status_code == 201
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_rate_limiter_fails_open_when_redis_is_unavailable(
    client: TestClient, auth_headers: dict[str, str], caplog
) -> None:
    unavailable = UnavailableRedis()
    limiter = RedisRateLimiter(client=unavailable)
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    caplog.set_level(logging.WARNING, logger="app.services.rate_limiter")
    assert limiter.hit("direct-test", limit=1, window_seconds=60) is None
    response = client.post(
        "/links",
        json={"original_url": "https://example.com/fail-open"},
        headers=auth_headers,
    )

    assert response.status_code == 201
    assert unavailable.calls == 2
    assert "Redis rate limit check failed; allowing request." in caplog.text

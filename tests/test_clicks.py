import json
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

import app.api.redirects as redirects_api
import app.services.clicks as clicks_service
from app.main import app
from app.models import Click, Link
from app.services.redirects import REDIRECT_CACHE_PREFIX
from app.services.redis_cache import get_redis_link_cache


@pytest.mark.parametrize("cache_hit", [False, True])
def test_redirect_records_click_after_response_on_cache_miss_and_hit(
    client: TestClient, session, monkeypatch, cache_hit: bool
) -> None:
    link = Link(short_code="Click01", original_url="https://target.example/")
    session.add(link)
    session.commit()

    cache = app.dependency_overrides[get_redis_link_cache]()
    if cache_hit:
        cache.values[f"{REDIRECT_CACHE_PREFIX}{link.short_code}"] = json.dumps(
            {
                "found": True,
                "link_id": link.id,
                "original_url": link.original_url,
                "is_active": True,
                "expires_at": None,
            }
        )
        monkeypatch.setattr(
            session,
            "scalar",
            lambda statement: (_ for _ in ()).throw(AssertionError("cache hit queried DB")),
        )

    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    monkeypatch.setattr(clicks_service, "SessionLocal", factory)
    response = client.get(
        f"/{link.short_code}",
        headers={
            "Referer": "https://news.example/story",
            "User-Agent": "M6 test client",
        },
    )

    session.expire_all()
    recorded = list(session.scalars(select(Click)))
    assert response.status_code == 302
    assert response.headers["location"] == link.original_url
    assert len(recorded) == 1
    assert recorded[0].link_id == link.id
    assert recorded[0].referrer == "https://news.example/story"
    assert recorded[0].user_agent == "M6 test client"


@pytest.mark.parametrize(
    ("short_code", "link_state", "status_code"),
    [
        ("Absent1", None, 404),
        ("Inact01", {"is_active": False}, 404),
        (
            "Expir01",
            {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)},
            404,
        ),
    ],
)
def test_redirect_does_not_record_unknown_inactive_or_expired_links(
    client: TestClient,
    session,
    monkeypatch,
    short_code: str,
    link_state: dict[str, object] | None,
    status_code: int,
) -> None:
    if link_state is not None:
        session.add(
            Link(
                short_code=short_code,
                original_url="https://target.example/",
                **link_state,
            )
        )
        session.commit()
    calls: list[int] = []
    monkeypatch.setattr(
        redirects_api,
        "record_click_after_response",
        lambda link_id, referrer, user_agent: calls.append(link_id),
    )

    response = client.get(f"/{short_code}")

    assert response.status_code == status_code
    assert calls == []


def test_redirect_succeeds_when_background_click_write_fails(
    client: TestClient, session, monkeypatch, caplog
) -> None:
    link = Link(short_code="LogFal1", original_url="https://target.example/")
    session.add(link)
    session.commit()

    def fail_session_factory():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(clicks_service, "SessionLocal", fail_session_factory)
    with caplog.at_level(logging.WARNING, logger="app.services.clicks"):
        response = client.get(f"/{link.short_code}")

    assert response.status_code == 302
    assert response.headers["location"] == link.original_url
    assert "Failed to record click" in caplog.text


def test_click_metadata_is_truncated_to_column_limits(
    client: TestClient, session, monkeypatch
) -> None:
    link = Link(short_code="Trunc01", original_url="https://target.example/")
    session.add(link)
    session.commit()
    monkeypatch.setattr(
        clicks_service,
        "SessionLocal",
        sessionmaker(bind=session.get_bind(), expire_on_commit=False),
    )

    response = client.get(
        f"/{link.short_code}",
        headers={"Referer": "https://ref.example/" + "r" * 2100, "User-Agent": "u" * 1100},
    )

    session.expire_all()
    recorded = session.scalar(select(Click))
    assert response.status_code == 302
    assert recorded is not None
    assert len(recorded.referrer) == 2048
    assert len(recorded.user_agent) == 1024

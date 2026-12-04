from datetime import datetime, timedelta, timezone

import segno
from fastapi.testclient import TestClient

import app.api.analytics as analytics_api
from app.models import Click, Link, User
from app.services.clicks import get_link_stats


def test_stats_aggregate_daily_counts_zero_fill_and_group_referrers(session) -> None:
    owner = User(email="stats-owner@example.test", password_hash="not-used")
    session.add(owner)
    session.commit()
    link = Link(
        short_code="Stats01", original_url="https://target.example/", user_id=owner.id
    )
    other_link = Link(
        short_code="Other01", original_url="https://other.example/", user_id=owner.id
    )
    session.add_all([link, other_link])
    session.commit()
    now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
    session.add_all(
        [
            Click(
                link_id=link.id,
                clicked_at=now - timedelta(hours=1),
                referrer="https://news.example/a",
            ),
            Click(
                link_id=link.id,
                clicked_at=now - timedelta(minutes=2),
                referrer="https://news.example/b",
            ),
            Click(
                link_id=link.id,
                clicked_at=now - timedelta(days=1),
                referrer="",
            ),
            Click(
                link_id=link.id,
                clicked_at=now - timedelta(days=2),
                referrer="https://search.example/query",
            ),
            Click(
                link_id=link.id,
                clicked_at=now,
                referrer="https://[malformed",
            ),
            Click(
                link_id=link.id,
                clicked_at=now - timedelta(days=40),
                referrer="https://old.example/",
            ),
            Click(
                link_id=other_link.id,
                clicked_at=now,
                referrer="https://other.example/",
            ),
        ]
    )
    session.commit()

    stats = get_link_stats(session, link.id, 3, now=now)

    assert stats["total_clicks"] == 6
    assert stats["days"] == 3
    assert stats["clicks_per_day"] == [
        {"date": datetime(2026, 12, 2).date(), "count": 1},
        {"date": datetime(2026, 12, 3).date(), "count": 1},
        {"date": datetime(2026, 12, 4).date(), "count": 3},
    ]
    assert stats["top_referrers"] == [
        {"host": "news.example", "count": 2},
        {"host": "direct", "count": 1},
        {"host": "search.example", "count": 1},
        {"host": "unknown", "count": 1},
    ]

    naive_clock_stats = get_link_stats(
        session, link.id, 1, now=datetime(2026, 12, 4, 12)
    )
    assert naive_clock_stats["clicks_per_day"] == [
        {"date": datetime(2026, 12, 4).date(), "count": 3}
    ]


def test_stats_endpoint_is_owner_only_and_hides_legacy_links(
    client: TestClient, session, auth_headers: dict[str, str]
) -> None:
    owner = session.query(User).filter_by(email="owner@example.test").one()
    link = Link(
        short_code="OwnSt01", original_url="https://target.example/", user_id=owner.id
    )
    legacy = Link(short_code="Legacy1", original_url="https://legacy.example/")
    session.add_all([link, legacy])
    session.commit()
    other_user = User(email="other-stats@example.test", password_hash="not-used")
    session.add(other_user)
    session.commit()
    other_link = Link(
        short_code="OtherS1",
        original_url="https://other.example/",
        user_id=other_user.id,
    )
    session.add(other_link)
    session.commit()

    own_response = client.get("/links/OwnSt01/stats", headers=auth_headers)
    legacy_response = client.get("/links/Legacy1/stats", headers=auth_headers)
    other_response = client.get("/links/OtherS1/stats", headers=auth_headers)
    missing_response = client.get("/links/NoLink1/stats", headers=auth_headers)

    assert own_response.status_code == 200
    assert own_response.json()["total_clicks"] == 0
    assert own_response.json()["clicks_per_day"][-1]["count"] == 0
    assert legacy_response.status_code == 404
    assert other_response.status_code == 404
    assert missing_response.status_code == 404


def test_stats_requires_auth_and_rejects_days_outside_range(
    client: TestClient, session, auth_headers: dict[str, str]
) -> None:
    link = Link(short_code="Range01", original_url="https://target.example/")
    session.add(link)
    session.commit()

    assert client.get("/links/Range01/stats").status_code == 401
    assert (
        client.get("/links/Range01/stats?days=366", headers=auth_headers).status_code
        == 422
    )


def test_qr_endpoint_returns_svg_for_configured_base_url(
    client: TestClient,
    session,
    auth_headers: dict[str, str],
    monkeypatch,
) -> None:
    monkeypatch.setenv("BASE_URL", "https://short.example")
    owner = session.query(User).filter_by(email="owner@example.test").one()
    link = Link(
        short_code="QrCode1",
        original_url="https://target.example/",
        user_id=owner.id,
    )
    session.add(link)
    session.commit()
    original_make = segno.make
    encoded: list[str] = []

    def capture_make(value: str, *args, **kwargs):
        encoded.append(value)
        return original_make(value, *args, **kwargs)

    monkeypatch.setattr(analytics_api.segno, "make", capture_make)

    response = client.get(f"/links/{link.short_code}/qr", headers=auth_headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in response.content
    assert encoded == ["https://short.example/QrCode1"]


def test_qr_endpoint_obeys_owner_privacy_and_page_is_served(
    client: TestClient, session, auth_headers: dict[str, str]
) -> None:
    legacy = Link(short_code="Legacy1", original_url="https://legacy.example/")
    session.add(legacy)
    session.commit()

    assert client.get("/links/Legacy1/qr", headers=auth_headers).status_code == 404
    response = client.get("/analytics")

    assert response.status_code == 200
    assert "chart.js@4.4.9" in response.text
    assert "localStorage" not in response.text
    assert "bearerToken" in response.text


def test_qr_endpoint_requires_auth_and_hides_links_owned_by_another_user(
    client: TestClient, session, auth_headers: dict[str, str], monkeypatch
) -> None:
    monkeypatch.setenv("BASE_URL", "https://short.example")
    other_user = User(email="qr-other@example.test", password_hash="not-used")
    session.add(other_user)
    session.commit()
    link = Link(
        short_code="OtherQ1",
        original_url="https://other.example/",
        user_id=other_user.id,
    )
    session.add(link)
    session.commit()

    assert client.get("/links/OtherQ1/qr").status_code == 401
    assert client.get("/links/OtherQ1/qr", headers=auth_headers).status_code == 404

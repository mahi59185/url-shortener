import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.api.links as links_api
import app.api.redirects as redirects_api
from app.models import Link
from app.services.links import MAX_CODE_GENERATION_ATTEMPTS, ShortCodeGenerationError, create_link
from app.services.redirects import is_expired


def test_create_link_returns_201_and_short_url(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/links",
        json={"original_url": "https://example.com/page"},
        headers=auth_headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert re.fullmatch(r"[A-Za-z0-9]{7}", payload["short_code"])
    assert payload["short_url"] == f"http://testserver/{payload['short_code']}"


@pytest.mark.parametrize("scheme", ["javascript", "data", "ftp"])
def test_create_link_rejects_disallowed_schemes(
    client: TestClient, auth_headers: dict[str, str], scheme: str
) -> None:
    response = client.post(
        "/links", json={"original_url": f"{scheme}:alert(1)"}, headers=auth_headers
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "original_url",
    ["https:///missing-host", "http://", "https://", "http://[::1"],
)
def test_create_link_rejects_urls_without_host(
    client: TestClient, auth_headers: dict[str, str], original_url: str
) -> None:
    response = client.post("/links", json={"original_url": original_url}, headers=auth_headers)

    assert response.status_code == 422


def test_create_link_rejects_url_over_2048_characters(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    original_url = "https://example.com/" + "a" * 2030
    assert len(original_url) > 2048

    response = client.post("/links", json={"original_url": original_url}, headers=auth_headers)

    assert response.status_code == 422


def test_create_link_allows_http_scheme(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/links", json={"original_url": "http://example.com/page"}, headers=auth_headers
    )

    assert response.status_code == 201


def test_create_link_retries_when_generated_code_collides(session: Session) -> None:
    session.add(Link(short_code="Already1", original_url="https://existing.example"))
    session.commit()
    generated_codes = iter(["Already1", "NewCode"])

    link = create_link(
        session,
        "https://new.example/path",
        code_generator=lambda: next(generated_codes),
    )

    assert link.short_code == "NewCode"
    assert link.original_url == "https://new.example/path"
    assert link.user_id is None


def test_create_link_retries_after_insert_unique_violation(session: Session) -> None:
    original_commit = session.commit
    original_rollback = session.rollback
    commit_attempts = 0
    rollback_attempts = 0

    def commit_with_initial_collision() -> None:
        nonlocal commit_attempts
        commit_attempts += 1
        if commit_attempts == 1:
            raise IntegrityError(
                "INSERT INTO links",
                {},
                Exception("UNIQUE constraint failed: links.short_code"),
            )
        original_commit()

    def count_rollbacks() -> None:
        nonlocal rollback_attempts
        rollback_attempts += 1
        original_rollback()

    session.commit = commit_with_initial_collision
    session.rollback = count_rollbacks
    generated_codes = iter(["Race123", "Retry12"])

    link = create_link(
        session,
        "https://new.example/path",
        code_generator=lambda: next(generated_codes),
    )

    assert link.short_code == "Retry12"
    assert commit_attempts == 2
    assert rollback_attempts == 1
    assert session.query(Link).filter_by(short_code="Retry12").one() is link


def test_create_link_does_not_retry_other_integrity_errors(session: Session) -> None:
    def fail_with_other_integrity_error() -> None:
        raise IntegrityError(
            "INSERT INTO links",
            {},
            Exception("NOT NULL constraint failed: links.original_url"),
        )

    session.commit = fail_with_other_integrity_error

    with pytest.raises(IntegrityError, match="NOT NULL constraint failed"):
        create_link(session, "https://new.example/path", code_generator=lambda: "GoodCod")


def test_create_link_raises_clear_error_after_collision_limit(session: Session) -> None:
    session.add(Link(short_code="Already1", original_url="https://existing.example"))
    session.commit()
    generated_codes: list[str] = []

    def generate_collision() -> str:
        generated_codes.append("Already1")
        return "Already1"

    with pytest.raises(ShortCodeGenerationError, match="after 5 attempts"):
        create_link(session, "https://new.example/path", code_generator=generate_collision)

    assert len(generated_codes) == MAX_CODE_GENERATION_ATTEMPTS


def test_create_link_raises_clear_error_after_insert_retry_limit(session: Session) -> None:
    rollback = session.rollback
    commit_attempts = 0
    rollback_attempts = 0

    def always_collide_on_insert() -> None:
        nonlocal commit_attempts
        commit_attempts += 1
        raise IntegrityError(
            "INSERT INTO links",
            {},
            Exception("UNIQUE constraint failed: links.short_code"),
        )

    def count_rollbacks() -> None:
        nonlocal rollback_attempts
        rollback_attempts += 1
        rollback()

    session.commit = always_collide_on_insert
    session.rollback = count_rollbacks
    generated_codes = iter(["Code001", "Code002", "Code003", "Code004", "Code005"])

    with pytest.raises(ShortCodeGenerationError, match="after 5 attempts"):
        create_link(
            session,
            "https://new.example/path",
            code_generator=lambda: next(generated_codes),
        )

    assert commit_attempts == MAX_CODE_GENERATION_ATTEMPTS
    assert rollback_attempts == MAX_CODE_GENERATION_ATTEMPTS


def test_create_link_returns_clear_error_when_codes_are_exhausted(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    def exhausted(*args: object, **kwargs: object) -> None:
        raise ShortCodeGenerationError(
            "Could not generate an available short code after 5 attempts."
        )

    monkeypatch.setattr(links_api, "create_link", exhausted)

    response = client.post(
        "/links",
        json={"original_url": "https://example.com"},
        headers=auth_headers,
    )

    assert response.status_code == 503
    assert "after 5 attempts" in response.json()["detail"]


def test_redirect_returns_302_to_stored_url_only(client: TestClient, session: Session) -> None:
    session.add(
        Link(
            short_code="Stored1",
            original_url="https://stored.example/original?next=https://attacker.example",
        )
    )
    session.commit()

    response = client.get(
        "/Stored1",
        params={"url": "https://attacker.example/"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == (
        "https://stored.example/original?next=https://attacker.example"
    )


def test_redirect_returns_404_for_unknown_code(client: TestClient) -> None:
    response = client.get("/Unknown", follow_redirects=False)

    assert response.status_code == 404


def test_redirect_returns_404_for_inactive_link(client: TestClient, session: Session) -> None:
    session.add(
        Link(
            short_code="Inactiv",
            original_url="https://example.com/inactive",
            is_active=False,
        )
    )
    session.commit()

    response = client.get("/Inactiv", follow_redirects=False)

    assert response.status_code == 404


def test_redirect_returns_404_for_expired_link(client: TestClient, session: Session) -> None:
    past_expiry = datetime.now(timezone.utc) - timedelta(minutes=1)
    session.add(
        Link(
            short_code="Expired",
            original_url="https://example.com/expired",
            expires_at=past_expiry,
        )
    )
    session.commit()
    stored_link = session.query(Link).filter_by(short_code="Expired").one()
    assert stored_link.expires_at is not None
    assert stored_link.expires_at.tzinfo is None
    assert stored_link.expires_at == past_expiry.replace(tzinfo=None)

    response = client.get("/Expired", follow_redirects=False)

    assert response.status_code == 404


def test_is_expired_compares_naive_sqlite_and_aware_utc_datetimes() -> None:
    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    past_aware = now - timedelta(minutes=1)
    past_naive = past_aware.replace(tzinfo=None)

    assert is_expired(past_aware, now=now)
    assert is_expired(past_naive, now=now)


def test_get_links_lists_only_authenticated_users_links(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    def database_must_not_be_touched(*args: object, **kwargs: object) -> None:
        raise AssertionError("Database lookup must not run for malformed short codes.")

    monkeypatch.setattr(redirects_api, "get_redirectable_link", database_must_not_be_touched)

    response = client.get("/links", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("short_code", ["short", "toolong8", "bad_cod"])
def test_malformed_short_codes_return_404_without_database_lookup(
    client: TestClient, monkeypatch, short_code: str
) -> None:
    def database_must_not_be_touched(*args: object, **kwargs: object) -> None:
        raise AssertionError("Database lookup must not run for malformed short codes.")

    monkeypatch.setattr(redirects_api, "get_redirectable_link", database_must_not_be_touched)

    response = client.get(f"/{short_code}")

    assert response.status_code == 404


def test_health_returns_200(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_docs_loads(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Swagger UI" in response.text

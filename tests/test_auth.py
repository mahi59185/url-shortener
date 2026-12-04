from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_jwt_algorithm, get_jwt_secret
from app.models import Link, User
from app.services.auth import create_user, verify_password

_PASSWORD = "correct-horse-battery"


def _signup(client: TestClient, email: str = "person@example.com") -> dict[str, object]:
    response = client.post(
        "/auth/signup",
        json={"email": email, "password": _PASSWORD},
    )
    assert response.status_code == 201
    return response.json()


def test_signup_normalizes_email_and_never_returns_password_hash(
    client: TestClient, session: Session
) -> None:
    response = client.post(
        "/auth/signup",
        json={"email": "  PERSON@Example.COM  ", "password": _PASSWORD},
    )

    assert response.status_code == 201
    assert response.json()["email"] == "person@example.com"
    assert "password_hash" not in response.json()
    assert "password" not in response.json()
    user = session.query(User).filter_by(email="person@example.com").one()
    assert user.password_hash != _PASSWORD
    assert verify_password(_PASSWORD, user.password_hash)


def test_signup_rejects_duplicate_normalized_email(client: TestClient) -> None:
    _signup(client)

    response = client.post(
        "/auth/signup",
        json={"email": " PERSON@example.com ", "password": _PASSWORD},
    )

    assert response.status_code == 409


@pytest.mark.parametrize("email", ["not-an-email", "missing-domain@", "@example.com"])
def test_signup_rejects_invalid_email(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/signup",
        json={"email": email, "password": _PASSWORD},
    )

    assert response.status_code == 422


def test_signup_rejects_weak_password(client: TestClient) -> None:
    response = client.post(
        "/auth/signup",
        json={"email": "person@example.com", "password": "short"},
    )

    assert response.status_code == 422


def test_login_returns_signed_token_with_required_claims(client: TestClient) -> None:
    _signup(client)

    response = client.post(
        "/auth/login",
        json={"email": " PERSON@example.com ", "password": _PASSWORD},
    )

    assert response.status_code == 200
    token = response.json()["access_token"]
    claims = jwt.decode(token, get_jwt_secret(), algorithms=[get_jwt_algorithm()])
    assert claims["sub"] == "1"
    assert isinstance(claims["iat"], int)
    assert isinstance(claims["exp"], int)
    assert response.json()["token_type"] == "bearer"


def test_login_wrong_password_and_unknown_email_have_same_response(
    client: TestClient,
) -> None:
    _signup(client)
    wrong_password = client.post(
        "/auth/login",
        json={"email": "person@example.com", "password": "wrong-password-123"},
    )
    unknown_email = client.post(
        "/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password-123"},
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_protected_links_reject_missing_token(client: TestClient) -> None:
    response = client.get("/links")

    assert response.status_code == 401


@pytest.mark.parametrize(
    "kind",
    ["expired", "tampered", "wrong-secret", "invalid-subject", "unknown-user"],
)
def test_protected_links_reject_invalid_tokens(
    client: TestClient, auth_headers: dict[str, str], session: Session, kind: str
) -> None:
    owner = session.query(User).filter_by(email="owner@example.test").one()
    if kind == "expired":
        now = datetime.now(timezone.utc)
        claims = {
            "sub": str(owner.id),
            "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(minutes=1),
        }
        token = jwt.encode(
            claims,
            get_jwt_secret(),
            algorithm=get_jwt_algorithm(),
        )
    elif kind == "tampered":
        valid_token = auth_headers["Authorization"].removeprefix("Bearer ")
        token_header, token_payload, signature = valid_token.split(".")
        replacement = "A" if signature[0] != "A" else "B"
        token = f"{token_header}.{token_payload}.{replacement}{signature[1:]}"
    elif kind == "invalid-subject":
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {"sub": "not-an-id", "iat": now, "exp": now + timedelta(minutes=5)},
            get_jwt_secret(),
            algorithm=get_jwt_algorithm(),
        )
    elif kind == "unknown-user":
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {"sub": "999999", "iat": now, "exp": now + timedelta(minutes=5)},
            get_jwt_secret(),
            algorithm=get_jwt_algorithm(),
        )
    else:
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {"sub": str(owner.id), "iat": now, "exp": now + timedelta(minutes=5)},
            "a-different-test-secret",
            algorithm=get_jwt_algorithm(),
        )

    response = client.get("/links", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_users_only_list_and_delete_their_own_links(
    client: TestClient, auth_headers: dict[str, str], session: Session
) -> None:
    owner = session.query(User).filter_by(email="owner@example.test").one()
    other_user = create_user(session, "other@example.com", _PASSWORD)
    session.add_all(
        [
            Link(short_code="Owner01", original_url="https://owner.example", user_id=owner.id),
            Link(
                short_code="Other01",
                original_url="https://other.example",
                user_id=other_user.id,
            ),
        ]
    )
    session.commit()

    listed = client.get("/links", headers=auth_headers)
    other_delete = client.delete("/links/Other01", headers=auth_headers)

    assert listed.status_code == 200
    assert [item["short_code"] for item in listed.json()] == ["Owner01"]
    assert other_delete.status_code == 404
    assert session.query(Link).filter_by(short_code="Other01").one().is_active


def test_redirect_remains_public(client: TestClient, session: Session) -> None:
    session.add(Link(short_code="Public1", original_url="https://public.example"))
    session.commit()

    response = client.get("/Public1")

    assert response.status_code == 302
    assert response.headers["location"] == "https://public.example"

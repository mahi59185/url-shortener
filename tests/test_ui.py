import pytest

from app.models import Link


@pytest.mark.parametrize(
    ("path", "title"),
    [
        ("/", "<title>Shortify · Shorten your links</title>"),
        ("/login", "<title>Login · Shortify</title>"),
        ("/signup", "<title>Register · Shortify</title>"),
        ("/dashboard", "<title>Dashboard · Shortify</title>"),
        ("/dashboard/links", "<title>History · Shortify</title>"),
        ("/dashboard/analytics", "<title>Statistics · Shortify</title>"),
        ("/dashboard/links/Abc1234", "<title>Link details · Shortify</title>"),
        ("/logout", "<title>Logging out · Shortify</title>"),
    ],
)
def test_ui_pages_return_html_with_csp(client, path: str, title: str) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert title in response.text


def test_ui_routes_do_not_shadow_seven_character_redirects(client, session) -> None:
    link = Link(short_code="SignUp1", original_url="https://target.example/")
    session.add(link)
    session.commit()

    response = client.get("/SignUp1")

    assert response.status_code == 302
    assert response.headers["location"] == "https://target.example/"


def test_unrecognized_single_segment_still_returns_not_found(client) -> None:
    response = client.get("/Missing")

    assert response.status_code == 404


def test_ui_pages_use_external_assets_and_safe_dom_apis(client) -> None:
    response = client.get("/dashboard")
    analytics = client.get("/dashboard/analytics")
    script = client.get("/assets/ui.js")
    stylesheet = client.get("/assets/ui.css")

    assert response.status_code == 200
    assert 'src="/assets/ui.js" defer' in response.text
    assert 'chart.js@4.4.9' in analytics.text
    assert script.status_code == 200
    assert stylesheet.status_code == 200
    assert ".innerHTML" not in script.text
    assert "textContent" in script.text
    assert "sessionStorage.setItem(TOKEN_KEY" in script.text
    assert "localStorage.setItem(THEME_KEY" in script.text
    assert "sessionStorage.setItem(THEME_KEY" not in script.text


def test_landing_guest_form_and_history_responsive_markup(client) -> None:
    landing = client.get("/")
    history = client.get("/dashboard/links")

    assert "Shorten" in landing.text
    assert 'href="/login"' in landing.text
    assert 'href="/signup"' in landing.text
    assert "05 more links" not in landing.text
    assert "table" in history.text
    assert "<details" not in history.text
    assert 'id="history-mobile"' in history.text

import pytest

from app import config


def test_missing_database_url_is_an_explicit_error(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL must be set"):
        config.get_database_url()


def test_base_url_is_required_and_trailing_slash_is_removed(monkeypatch) -> None:
    monkeypatch.delenv("BASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="BASE_URL must be set"):
        config.get_base_url()

    monkeypatch.setenv("BASE_URL", "https://short.example/")
    assert config.get_base_url() == "https://short.example"


def test_redirect_cache_is_enabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("REDIRECT_CACHE_ENABLED", raising=False)

    assert config.get_redirect_cache_enabled() is True


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("false", False)],
)
def test_redirect_cache_enabled_setting_accepts_explicit_boolean(
    monkeypatch, value: str, expected: bool
) -> None:
    monkeypatch.setenv("REDIRECT_CACHE_ENABLED", value)

    assert config.get_redirect_cache_enabled() is expected


def test_redirect_cache_enabled_setting_rejects_invalid_values(monkeypatch) -> None:
    monkeypatch.setenv("REDIRECT_CACHE_ENABLED", "sometimes")

    with pytest.raises(ValueError, match="REDIRECT_CACHE_ENABLED must be"):
        config.get_redirect_cache_enabled()


@pytest.mark.parametrize(
    ("name", "getter", "expected"),
    [
        ("REDIS_URL", config.get_redis_url, "redis://test:6379/2"),
        ("REDIS_TIMEOUT_SECONDS", config.get_redis_timeout_seconds, "0.25"),
        ("REDIRECT_CACHE_TTL_SECONDS", config.get_redirect_cache_ttl_seconds, "123"),
        ("NEGATIVE_CACHE_TTL_SECONDS", config.get_negative_cache_ttl_seconds, "17"),
        ("JWT_EXPIRE_MINUTES", config.get_jwt_expire_minutes, "9"),
        ("SIGNUP_RATE_LIMIT", config.get_signup_rate_limit, "4"),
        ("LOGIN_RATE_LIMIT", config.get_login_rate_limit, "8"),
        ("LINK_CREATE_RATE_LIMIT", config.get_link_create_rate_limit, "15"),
        ("RATE_LIMIT_WINDOW_SECONDS", config.get_rate_limit_window_seconds, "42"),
    ],
)
def test_environment_settings_are_read_at_runtime(
    monkeypatch, name: str, getter, expected: str
) -> None:
    monkeypatch.setenv(name, expected)

    assert str(getter()) == expected


def test_jwt_secret_and_algorithm_are_required_from_environment(monkeypatch) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET must be set"):
        config.get_jwt_secret()

    monkeypatch.delenv("JWT_ALGORITHM", raising=False)
    with pytest.raises(RuntimeError, match="JWT_ALGORITHM must be set"):
        config.get_jwt_algorithm()

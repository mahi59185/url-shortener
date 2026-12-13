import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def get_database_url() -> str:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set or defined in the local .env file.")
    return database_url


def get_base_url() -> str:
    base_url = os.environ.get("BASE_URL")
    if not base_url:
        raise RuntimeError("BASE_URL must be set in the environment.")
    return base_url.rstrip("/")


def get_redis_url() -> str:
    return os.environ.get("REDIS_URL", "redis://localhost:6379/0")


def get_redis_timeout_seconds() -> float:
    return float(os.environ.get("REDIS_TIMEOUT_SECONDS", "0.5"))


def get_redirect_cache_ttl_seconds() -> int:
    return int(os.environ.get("REDIRECT_CACHE_TTL_SECONDS", "300"))


def get_negative_cache_ttl_seconds() -> int:
    return int(os.environ.get("NEGATIVE_CACHE_TTL_SECONDS", "30"))


def get_redirect_cache_enabled() -> bool:
    value = os.environ.get("REDIRECT_CACHE_ENABLED", "true").strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    raise ValueError("REDIRECT_CACHE_ENABLED must be 'true' or 'false'.")


def get_jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET must be set in the environment.")
    return secret


def get_jwt_algorithm() -> str:
    algorithm = os.environ.get("JWT_ALGORITHM")
    if not algorithm:
        raise RuntimeError("JWT_ALGORITHM must be set in the environment.")
    return algorithm


def get_jwt_expire_minutes() -> int:
    return int(os.environ.get("JWT_EXPIRE_MINUTES", "30"))


def get_signup_rate_limit() -> int:
    return int(os.environ.get("SIGNUP_RATE_LIMIT", "5"))


def get_login_rate_limit() -> int:
    return int(os.environ.get("LOGIN_RATE_LIMIT", "10"))


def get_link_create_rate_limit() -> int:
    return int(os.environ.get("LINK_CREATE_RATE_LIMIT", "20"))


def get_rate_limit_window_seconds() -> int:
    return int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "60"))

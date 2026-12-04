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


def get_redis_url() -> str:
    return os.environ.get("REDIS_URL", "redis://localhost:6379/0")


def get_redis_timeout_seconds() -> float:
    return float(os.environ.get("REDIS_TIMEOUT_SECONDS", "0.5"))


def get_redirect_cache_ttl_seconds() -> int:
    return int(os.environ.get("REDIRECT_CACHE_TTL_SECONDS", "300"))


def get_negative_cache_ttl_seconds() -> int:
    return int(os.environ.get("NEGATIVE_CACHE_TTL_SECONDS", "30"))

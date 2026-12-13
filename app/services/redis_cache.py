import logging
from threading import Lock
from typing import Protocol

from redis import Redis
from redis.exceptions import RedisError

from app.config import (
    get_redirect_cache_enabled,
    get_redis_timeout_seconds,
    get_redis_url,
)
from app.observability import REDIRECT_CACHE_REQUESTS

logger = logging.getLogger(__name__)

CACHE_HITS = 0
CACHE_MISSES = 0
_counter_lock = Lock()


class RedisClient(Protocol):
    def get(self, name: str) -> str | None: ...

    def setex(self, name: str, time: int, value: str) -> object: ...

    def delete(self, *names: str) -> int: ...


class RedisLinkCache:
    def __init__(
        self,
        client: RedisClient | None = None,
        *,
        enabled: bool | None = None,
    ) -> None:
        self._enabled = get_redirect_cache_enabled() if enabled is None else enabled
        if client is None and self._enabled:
            timeout = get_redis_timeout_seconds()
            client = Redis.from_url(
                get_redis_url(),
                decode_responses=True,
                socket_connect_timeout=timeout,
                socket_timeout=timeout,
            )
        self._client = client

    def get(self, key: str) -> str | None:
        global CACHE_HITS, CACHE_MISSES
        if not self._enabled:
            with _counter_lock:
                CACHE_MISSES += 1
                REDIRECT_CACHE_REQUESTS.labels(result="miss").inc()
            return None

        if self._client is None:
            raise RuntimeError("Redis client is unavailable while redirect caching is enabled.")

        try:
            value = self._client.get(key)
        except RedisError:
            logger.warning("Redis read failed; falling back to the database.", exc_info=True)
            with _counter_lock:
                CACHE_MISSES += 1
                REDIRECT_CACHE_REQUESTS.labels(result="miss").inc()
            return None

        with _counter_lock:
            if value is None:
                CACHE_MISSES += 1
                REDIRECT_CACHE_REQUESTS.labels(result="miss").inc()
                logger.info("Redirect cache miss (hits=%d misses=%d)", CACHE_HITS, CACHE_MISSES)
            else:
                CACHE_HITS += 1
                REDIRECT_CACHE_REQUESTS.labels(result="hit").inc()
                logger.info("Redirect cache hit (hits=%d misses=%d)", CACHE_HITS, CACHE_MISSES)
        return value

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        if not self._enabled:
            return
        if self._client is None:
            raise RuntimeError("Redis client is unavailable while redirect caching is enabled.")

        try:
            self._client.setex(key, ttl_seconds, value)
        except RedisError:
            logger.warning("Redis write failed; continuing without caching.", exc_info=True)

    def delete(self, key: str) -> None:
        if not self._enabled:
            return
        if self._client is None:
            raise RuntimeError("Redis client is unavailable while redirect caching is enabled.")

        try:
            self._client.delete(key)
        except RedisError:
            logger.warning("Redis invalidation failed; continuing.", exc_info=True)


redis_link_cache = RedisLinkCache()


def get_redis_link_cache() -> RedisLinkCache:
    return redis_link_cache


def get_cache_counters() -> tuple[int, int]:
    with _counter_lock:
        return CACHE_HITS, CACHE_MISSES

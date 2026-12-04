import hashlib
import logging
from typing import Protocol

from fastapi import HTTPException, status
from redis import Redis
from redis.exceptions import RedisError

from app.config import get_redis_timeout_seconds, get_redis_url

logger = logging.getLogger(__name__)

_FIXED_WINDOW_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return {count, redis.call('TTL', KEYS[1])}
"""


class RateLimitClient(Protocol):
    def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> object: ...


class RedisRateLimiter:
    def __init__(self, client: RateLimitClient | None = None) -> None:
        if client is None:
            timeout = get_redis_timeout_seconds()
            client = Redis.from_url(
                get_redis_url(),
                decode_responses=True,
                socket_connect_timeout=timeout,
                socket_timeout=timeout,
            )
        self._client = client

    def hit(self, key: str, limit: int, window_seconds: int) -> int | None:
        try:
            result = self._client.eval(_FIXED_WINDOW_SCRIPT, 1, key, window_seconds)
        except RedisError:
            logger.warning("Redis rate limit check failed; allowing request.", exc_info=True)
            return None

        if not isinstance(result, (list, tuple)) or len(result) != 2:
            logger.warning("Redis rate limiter returned an invalid response; allowing request.")
            return None

        try:
            count, ttl = int(result[0]), int(result[1])
        except (TypeError, ValueError):
            logger.warning("Redis rate limiter returned an invalid response; allowing request.")
            return None
        if count <= limit:
            return None
        return max(ttl, 1)


redis_rate_limiter = RedisRateLimiter()


def get_rate_limiter() -> RedisRateLimiter:
    return redis_rate_limiter


def enforce_rate_limit(
    limiter: RedisRateLimiter,
    *,
    scope: str,
    identity: str,
    limit: int,
    window_seconds: int,
) -> None:
    identity_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    retry_after = limiter.hit(f"rate-limit:{scope}:{identity_hash}", limit, window_seconds)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded.",
            headers={"Retry-After": str(retry_after)},
        )

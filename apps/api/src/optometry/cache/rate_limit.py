"""Fixed-window request rate limiting backed by Redis."""

from typing import Any, cast

from redis import Redis
from redis.exceptions import RedisError

# atomically increments the window counter and sets its expiry once
_CONSUME_SCRIPT = """
-- rate_limit:consume
local key = KEYS[1]
local window = tonumber(ARGV[1])

local current = redis.call("INCR", key)

-- the first request in a window owns the expiry
if current == 1 then
    redis.call("EXPIRE", key, window)
end

local ttl = redis.call("TTL", key)
if ttl < 0 then
    redis.call("EXPIRE", key, window)
    ttl = window
end

return {current, ttl}
"""


class RateLimitUnavailableError(RuntimeError):
    """Raised when the limiter cannot reach Redis."""


# builds the counter key for one caller within one scope
def rate_limit_key(*, scope: str, identity: str) -> str:
    return f"ratelimit:{scope}:{identity}"


def consume_rate_limit(
    client: Redis,
    *,
    scope: str,
    identity: str,
    limit: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """Record one request and report whether it is allowed.

    Returns (allowed, retry_after_seconds). retry_after_seconds is the
    remaining lifetime of the current window and is only meaningful when
    the request is rejected.
    """
    if limit <= 0:
        raise ValueError("limit must be positive")

    if window_seconds <= 0:
        raise ValueError("window_seconds must be positive")

    if not identity.strip():
        raise ValueError("identity must not be blank")

    key = rate_limit_key(scope=scope, identity=identity)

    try:
        raw = cast(
            Any,
            client.eval(_CONSUME_SCRIPT, 1, key, str(window_seconds)),
        )
    except RedisError as exc:
        # the caller decides whether to fail open or closed
        raise RateLimitUnavailableError("Rate limiter is unavailable") from exc

    current = int(raw[0])
    ttl = int(raw[1])

    # never report a zero wait for a rejected request
    return current <= limit, max(ttl, 1)

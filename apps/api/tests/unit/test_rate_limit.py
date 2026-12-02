"""Unit tests for the Redis-backed fixed-window rate limiter.

These cover the contract of consume_rate_limit. The Lua script itself is
exercised against a real Redis instance in
tests/integration/test_chat_rate_limit_redis.py.
"""

from typing import Any

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from optometry.cache.rate_limit import (
    RateLimitUnavailableError,
    consume_rate_limit,
    rate_limit_key,
)


class FakeRedis:
    """Minimal stand-in that mimics the script's return contract."""

    def __init__(self, ttl: int = 42) -> None:
        self.counters: dict[str, int] = {}
        self.ttl = ttl
        self.calls: list[tuple[Any, ...]] = []

    def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
        self.calls.append((script, numkeys, *args))

        key = str(args[0])
        self.counters[key] = self.counters.get(key, 0) + 1

        return [self.counters[key], self.ttl]


class BrokenRedis:
    def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
        raise RedisConnectionError("redis is down")


# checks the key layout keeps scopes and callers separate
def test_rate_limit_key_is_scoped() -> None:
    assert rate_limit_key(scope="agent-chat", identity="7") == "ratelimit:agent-chat:7"

    assert rate_limit_key(scope="agent-chat", identity="7") != rate_limit_key(
        scope="agent-chat", identity="8"
    )

    assert rate_limit_key(scope="agent-chat", identity="7") != rate_limit_key(
        scope="other", identity="7"
    )


# checks requests up to the limit are allowed and the next one is not
def test_requests_are_allowed_until_the_limit() -> None:
    client = FakeRedis()
    decisions = [
        consume_rate_limit(
            client,  # type: ignore[arg-type]
            scope="agent-chat",
            identity="1",
            limit=3,
            window_seconds=60,
        )[0]
        for _ in range(4)
    ]

    assert decisions == [True, True, True, False]


# checks a rejected request reports the remaining window
def test_rejected_request_reports_retry_after() -> None:
    client = FakeRedis(ttl=17)

    consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    allowed, retry_after = consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    assert allowed is False
    assert retry_after == 17


# checks a zero wait is never reported to the caller
def test_retry_after_is_never_zero() -> None:
    client = FakeRedis(ttl=0)

    _, retry_after = consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    assert retry_after >= 1


# checks each caller gets an independent allowance
def test_callers_are_counted_separately() -> None:
    client = FakeRedis()

    first, _ = consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )
    second, _ = consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="2",
        limit=1,
        window_seconds=60,
    )

    assert first is True
    assert second is True


# checks the window is passed to redis as the script argument
def test_window_is_sent_to_redis() -> None:
    client = FakeRedis()

    consume_rate_limit(
        client,  # type: ignore[arg-type]
        scope="agent-chat",
        identity="1",
        limit=5,
        window_seconds=90,
    )

    script, numkeys, key, window = client.calls[0]

    assert numkeys == 1
    assert key == "ratelimit:agent-chat:1"
    assert window == "90"
    assert "INCR" in script


# checks a redis failure is reported as an unavailable limiter
def test_redis_failure_raises_unavailable() -> None:
    with pytest.raises(RateLimitUnavailableError):
        consume_rate_limit(
            BrokenRedis(),  # type: ignore[arg-type]
            scope="agent-chat",
            identity="1",
            limit=5,
            window_seconds=60,
        )


# checks invalid configuration is rejected
@pytest.mark.parametrize(
    ("limit", "window_seconds", "identity"),
    [
        (0, 60, "1"),
        (-1, 60, "1"),
        (5, 0, "1"),
        (5, -1, "1"),
        (5, 60, ""),
        (5, 60, "   "),
    ],
)
def test_invalid_configuration_is_rejected(
    limit: int,
    window_seconds: int,
    identity: str,
) -> None:
    with pytest.raises(ValueError):
        consume_rate_limit(
            FakeRedis(),  # type: ignore[arg-type]
            scope="agent-chat",
            identity=identity,
            limit=limit,
            window_seconds=window_seconds,
        )

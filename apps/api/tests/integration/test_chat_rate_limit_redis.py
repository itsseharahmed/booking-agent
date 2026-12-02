"""Rate limiter behaviour against a real Redis instance."""

from redis import Redis

from optometry.cache.rate_limit import consume_rate_limit, rate_limit_key


# checks the window allows exactly the configured number of requests
def test_window_allows_limit_then_rejects(test_redis: Redis) -> None:
    decisions = [
        consume_rate_limit(
            test_redis,
            scope="agent-chat",
            identity="1",
            limit=3,
            window_seconds=60,
        )[0]
        for _ in range(5)
    ]

    assert decisions == [True, True, True, False, False]


# checks the first request in a window sets the expiry
def test_window_key_expires(test_redis: Redis) -> None:
    consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=5,
        window_seconds=60,
    )

    key = rate_limit_key(scope="agent-chat", identity="1")
    ttl = test_redis.ttl(key)

    assert isinstance(ttl, int)
    assert 0 < ttl <= 60


# checks a later request does not extend the current window
def test_window_is_not_extended_by_later_requests(test_redis: Redis) -> None:
    key = rate_limit_key(scope="agent-chat", identity="1")

    consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=5,
        window_seconds=60,
    )

    # shorten the live window, then spend another request in it
    test_redis.expire(key, 5)

    consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=5,
        window_seconds=60,
    )

    ttl = test_redis.ttl(key)

    assert isinstance(ttl, int)
    assert 0 < ttl <= 5


# checks one patient cannot consume another patient's allowance
def test_patients_have_separate_allowances(test_redis: Redis) -> None:
    for _ in range(3):
        consume_rate_limit(
            test_redis,
            scope="agent-chat",
            identity="1",
            limit=3,
            window_seconds=60,
        )

    exhausted, _ = consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=3,
        window_seconds=60,
    )

    other, _ = consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="2",
        limit=3,
        window_seconds=60,
    )

    assert exhausted is False
    assert other is True


# checks scopes do not share a counter
def test_scopes_have_separate_allowances(test_redis: Redis) -> None:
    consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    rejected, _ = consume_rate_limit(
        test_redis,
        scope="agent-chat",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    other_scope, _ = consume_rate_limit(
        test_redis,
        scope="other-scope",
        identity="1",
        limit=1,
        window_seconds=60,
    )

    assert rejected is False
    assert other_scope is True

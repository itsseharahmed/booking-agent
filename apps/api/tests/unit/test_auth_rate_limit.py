"""Unit tests for rate limiting on unauthenticated auth endpoints."""

from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from optometry.auth.rate_limit import (
    UNKNOWN_CLIENT,
    client_identity,
    enforce_admin_login_rate_limit,
    enforce_login_rate_limit,
    enforce_register_rate_limit,
    get_auth_redis,
)


class CountingRedis:
    def __init__(self, ttl: int = 45) -> None:
        self.counters: dict[str, int] = {}
        self.ttl = ttl

    def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
        key = str(args[0])
        self.counters[key] = self.counters.get(key, 0) + 1

        return [self.counters[key], self.ttl]


class BrokenRedis:
    def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
        raise RedisConnectionError("redis is down")


def build_app(dependency: Any, client: Any) -> TestClient:
    app = FastAPI()

    @app.post("/protected", dependencies=[Depends(dependency)])
    def protected() -> dict[str, str]:
        return {"status": "ok"}

    app.dependency_overrides[get_auth_redis] = lambda: client

    return TestClient(app)


# checks patient login allows ten attempts a minute and then rejects
def test_login_rejects_the_eleventh_attempt() -> None:
    counter = CountingRedis()
    client = build_app(enforce_login_rate_limit, counter)

    statuses = [client.post("/protected").status_code for _ in range(11)]

    assert statuses[:10] == [200] * 10
    assert statuses[10] == 429


# checks a rejected login reports when to retry
def test_login_rejection_sets_retry_after() -> None:
    counter = CountingRedis(ttl=37)
    client = build_app(enforce_login_rate_limit, counter)

    for _ in range(10):
        client.post("/protected")

    response = client.post("/protected")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "37"
    # the message must not reveal whether the account exists
    assert "attempts" in response.json()["detail"]


# checks account creation is limited more tightly than login
def test_register_rejects_the_sixth_attempt() -> None:
    counter = CountingRedis()
    client = build_app(enforce_register_rate_limit, counter)

    statuses = [client.post("/protected").status_code for _ in range(6)]

    assert statuses[:5] == [200] * 5
    assert statuses[5] == 429


# checks admin login is limited more tightly than patient login
def test_admin_login_rejects_the_sixth_attempt() -> None:
    counter = CountingRedis()
    client = build_app(enforce_admin_login_rate_limit, counter)

    statuses = [client.post("/protected").status_code for _ in range(6)]

    assert statuses[:5] == [200] * 5
    assert statuses[5] == 429


# checks each endpoint keeps its own counter
def test_scopes_do_not_share_a_counter() -> None:
    counter = CountingRedis()

    login = build_app(enforce_login_rate_limit, counter)
    register = build_app(enforce_register_rate_limit, counter)

    for _ in range(5):
        login.post("/protected")

    assert register.post("/protected").status_code == 200


# checks a cache outage does not lock everyone out of their accounts
def test_login_fails_open_when_redis_is_down() -> None:
    client = build_app(enforce_login_rate_limit, BrokenRedis())

    statuses = [client.post("/protected").status_code for _ in range(20)]

    assert statuses == [200] * 20


# checks a forwarded header cannot be used to mint fresh identities
def test_forwarded_header_is_ignored() -> None:
    counter = CountingRedis()
    client = build_app(enforce_login_rate_limit, counter)

    for index in range(11):
        client.post(
            "/protected",
            headers={"X-Forwarded-For": f"10.0.0.{index}"},
        )

    assert len(counter.counters) == 1


# checks a request without a client address still gets an identity
def test_missing_client_falls_back_to_a_placeholder() -> None:
    scope = {"type": "http", "headers": [], "client": None}

    assert client_identity(Request(scope)) == UNKNOWN_CLIENT

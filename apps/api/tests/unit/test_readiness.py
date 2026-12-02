"""Unit tests for the liveness and readiness endpoints."""

from typing import Any

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from optometry.api.system import get_readiness_redis
from optometry.db.session import get_db
from optometry.main import create_app


class FakeSession:
    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.statements: list[str] = []

    def execute(self, statement: Any) -> None:
        self.statements.append(str(statement))

        if not self.healthy:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))


class FakeRedis:
    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.pings = 0

    def ping(self) -> bool:
        self.pings += 1

        if not self.healthy:
            raise RedisConnectionError("redis is down")

        return True


def build_client(
    *,
    database_healthy: bool = True,
    cache_healthy: bool = True,
) -> tuple[TestClient, FakeSession, FakeRedis]:
    session = FakeSession(healthy=database_healthy)
    cache = FakeRedis(healthy=cache_healthy)

    app = create_app()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_readiness_redis] = lambda: cache

    return TestClient(app), session, cache


# checks liveness does not depend on the database or the cache
def test_liveness_ignores_dependencies() -> None:
    client, session, cache = build_client(
        database_healthy=False,
        cache_healthy=False,
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "optometry-booking-api",
    }
    assert session.statements == []
    assert cache.pings == 0


# checks the landing page still describes the service
def test_home_reports_the_service() -> None:
    client, _, _ = build_client()

    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["status"] == "running"


# checks readiness reports both dependencies when healthy
def test_readiness_reports_ready() -> None:
    client, session, cache = build_client()

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "optometry-booking-api",
        "database": "ok",
        "cache": "ok",
    }
    assert len(session.statements) == 1
    assert cache.pings == 1


# checks a failing database makes the service unready
def test_readiness_reports_database_failure() -> None:
    client, _, _ = build_client(database_healthy=False)

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert response.json()["database"] == "unavailable"
    assert response.json()["cache"] == "ok"


# checks a failing cache makes the service unready
def test_readiness_reports_cache_failure() -> None:
    client, _, _ = build_client(cache_healthy=False)

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert response.json()["database"] == "ok"
    assert response.json()["cache"] == "unavailable"


# checks both failures are reported together
def test_readiness_reports_both_failures() -> None:
    client, _, _ = build_client(
        database_healthy=False,
        cache_healthy=False,
    )

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"
    assert response.json()["cache"] == "unavailable"


# checks the probe runs a trivial query rather than a real one
def test_readiness_uses_a_trivial_query() -> None:
    client, session, _ = build_client()

    client.get("/health/ready")

    assert session.statements == ["SELECT 1"]

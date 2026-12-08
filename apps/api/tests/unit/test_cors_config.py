"""Unit tests for CORS origin configuration and middleware wiring."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from optometry.core.config import get_cors_allowed_origins
from optometry.main import create_app


# checks cross-origin access is closed unless configured
def test_origins_default_to_empty(monkeypatch: Any) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)

    assert get_cors_allowed_origins() == []


# checks a single origin is read from the environment
def test_single_origin_is_parsed(monkeypatch: Any) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://booking.example.com")

    assert get_cors_allowed_origins() == ["https://booking.example.com"]


# checks a comma separated list is split and trimmed
@pytest.mark.parametrize(
    "raw",
    [
        "http://localhost:5173,http://127.0.0.1:5173",
        " http://localhost:5173 , http://127.0.0.1:5173 ",
        "http://localhost:5173,,http://127.0.0.1:5173",
        "http://localhost:5173, ,http://127.0.0.1:5173,",
    ],
)
def test_origin_list_is_parsed(monkeypatch: Any, raw: str) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", raw)

    assert get_cors_allowed_origins() == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


# checks a blank value is treated as no configured origins
@pytest.mark.parametrize("raw", ["", "   ", ",", " , "])
def test_blank_value_yields_no_origins(monkeypatch: Any, raw: str) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", raw)

    assert get_cors_allowed_origins() == []


# checks a configured origin receives cors headers
def test_configured_origin_is_allowed(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "optometry.main.get_cors_allowed_origins",
        lambda: ["http://localhost:5173"],
    )

    client = TestClient(create_app())

    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


# checks an unlisted origin receives no cors headers
def test_unlisted_origin_is_not_allowed(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "optometry.main.get_cors_allowed_origins",
        lambda: ["http://localhost:5173"],
    )

    client = TestClient(create_app())

    response = client.get(
        "/health",
        headers={"Origin": "https://attacker.example.com"},
    )

    assert "access-control-allow-origin" not in response.headers


# checks a preflight request is answered for a configured origin
def test_preflight_is_answered(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "optometry.main.get_cors_allowed_origins",
        lambda: ["http://localhost:5173"],
    )

    client = TestClient(create_app())

    response = client.options(
        "/agent/chat",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


# checks credentials are permitted, which the refresh cookie depends on
def test_credentials_are_allowed(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "optometry.main.get_cors_allowed_origins",
        lambda: ["http://localhost:5173"],
    )

    client = TestClient(create_app())

    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"},
    )

    # without this header the browser discards the refresh cookie and
    # every reload signs the user out again
    assert response.headers["access-control-allow-credentials"] == "true"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


# checks no middleware is added when no origins are configured
def test_no_cors_headers_without_configuration(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "optometry.main.get_cors_allowed_origins",
        list,
    )

    client = TestClient(create_app())

    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers

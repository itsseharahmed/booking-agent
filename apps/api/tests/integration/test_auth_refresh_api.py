"""Session persistence: the refresh cookie and the endpoints that use it."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.api.admin_auth import router as admin_auth_router
from optometry.api.auth import router as auth_router
from optometry.auth.rate_limit import get_auth_redis
from optometry.core.cookies import ADMIN_REFRESH_COOKIE, PATIENT_REFRESH_COOKIE
from optometry.core.security import hash_password
from optometry.db.models.admin import Admin
from optometry.db.models.patient import Patient
from optometry.db.session import get_db

PASSWORD = "SecurePassword123!"


@pytest.fixture
def client(
    test_session: Session,
    test_redis,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    # a cookie marked Secure is dropped by the test client over http
    monkeypatch.setenv("COOKIE_SECURE", "false")

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(admin_auth_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db

    # the rate limiter must count in the isolated test cache
    app.dependency_overrides[get_auth_redis] = lambda: test_redis

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def patient(test_session: Session) -> Patient:
    record = Patient(
        first_name="Test",
        last_name="Patient",
        email=f"refresh-{uuid4().hex}@example.com",
        password_hash=hash_password(PASSWORD),
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


@pytest.fixture
def admin(test_session: Session) -> Admin:
    record = Admin(
        email=f"refresh-admin-{uuid4().hex}@example.com",
        password_hash=hash_password(PASSWORD),
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


def login_patient(client: TestClient, patient: Patient):
    return client.post(
        "/auth/login",
        json={"email": patient.email, "password": PASSWORD},
    )


def login_admin(client: TestClient, admin: Admin):
    return client.post(
        "/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    )


# checks login hands back a cookie the page cannot read
def test_patient_login_sets_an_httponly_cookie(
    client: TestClient, patient: Patient
) -> None:
    response = login_patient(client, patient)

    assert response.status_code == 200
    assert PATIENT_REFRESH_COOKIE in response.cookies

    header = response.headers["set-cookie"].lower()

    # httpOnly is the whole reason this is not in localStorage
    assert "httponly" in header
    assert "path=/auth" in header


# checks a reload can recover the session without the password
def test_refresh_returns_a_usable_access_token(
    client: TestClient, patient: Patient
) -> None:
    login_patient(client, patient)

    response = client.post("/auth/refresh")

    assert response.status_code == 200

    renewed = response.json()["access_token"]

    # a token issued in the same second carries identical claims, so the
    # check is that one was issued at all, not that the string differs
    assert isinstance(renewed, str)
    assert renewed.count(".") == 2


# checks refreshing hands out a new cookie so an active session persists
def test_refresh_rotates_the_cookie(client: TestClient, patient: Patient) -> None:
    login_patient(client, patient)

    response = client.post("/auth/refresh")

    assert response.status_code == 200
    assert PATIENT_REFRESH_COOKIE in response.cookies


# checks a visitor with no cookie is simply not signed in
def test_refresh_without_a_cookie_is_unauthorized(client: TestClient) -> None:
    assert client.post("/auth/refresh").status_code == 401


# checks a tampered cookie is refused
def test_refresh_with_a_garbage_cookie_is_unauthorized(
    client: TestClient,
) -> None:
    response = client.post(
        "/auth/refresh",
        cookies={PATIENT_REFRESH_COOKIE: "not-a-jwt"},
    )

    assert response.status_code == 401


# checks a deactivated patient cannot renew their way back in
def test_refresh_rejects_a_deactivated_patient(
    client: TestClient, patient: Patient, test_session: Session
) -> None:
    login_patient(client, patient)

    patient.is_active = False
    test_session.flush()

    assert client.post("/auth/refresh").status_code == 401


# checks signing out removes the browser's copy of the cookie
def test_logout_clears_the_cookie(client: TestClient, patient: Patient) -> None:
    login_patient(client, patient)

    response = client.post("/auth/logout")

    assert response.status_code == 204
    assert not client.cookies.get(PATIENT_REFRESH_COOKIE)
    assert client.post("/auth/refresh").status_code == 401


# checks the admin flow works the same way
def test_admin_refresh_returns_a_usable_access_token(
    client: TestClient, admin: Admin
) -> None:
    login_admin(client, admin)

    response = client.post("/admin/auth/refresh")

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert ADMIN_REFRESH_COOKIE in response.cookies


# checks a patient's cookie cannot mint an admin token
def test_patient_cookie_cannot_refresh_admin_access(
    client: TestClient, patient: Patient
) -> None:
    login_patient(client, patient)

    patient_cookie = client.cookies[PATIENT_REFRESH_COOKIE]

    response = client.post(
        "/admin/auth/refresh",
        cookies={ADMIN_REFRESH_COOKIE: patient_cookie},
    )

    # the role claim is what stops this, not the cookie name
    assert response.status_code == 401


# checks an admin cookie is not accepted on the patient endpoint
def test_admin_cookie_cannot_refresh_patient_access(
    client: TestClient, admin: Admin
) -> None:
    login_admin(client, admin)

    admin_cookie = client.cookies[ADMIN_REFRESH_COOKIE]

    response = client.post(
        "/auth/refresh",
        cookies={PATIENT_REFRESH_COOKIE: admin_cookie},
    )

    assert response.status_code == 401


# checks an access token is not accepted in place of a refresh token
def test_access_token_cannot_be_used_as_a_refresh_cookie(
    client: TestClient, patient: Patient
) -> None:
    access_token = login_patient(client, patient).json()["access_token"]

    response = client.post(
        "/auth/refresh",
        cookies={PATIENT_REFRESH_COOKIE: access_token},
    )

    assert response.status_code == 401


# checks a deactivated admin cannot renew their way back in
def test_admin_refresh_rejects_a_deactivated_admin(
    client: TestClient, admin: Admin, test_session: Session
) -> None:
    login_admin(client, admin)

    admin.is_active = False
    test_session.flush()

    assert client.post("/admin/auth/refresh").status_code == 401


# checks admin sign out clears its own cookie
def test_admin_logout_clears_the_cookie(client: TestClient, admin: Admin) -> None:
    login_admin(client, admin)

    response = client.post("/admin/auth/logout")

    assert response.status_code == 204
    assert client.post("/admin/auth/refresh").status_code == 401


# checks an admin token copied from a shared front-desk machine dies too
def test_admin_logout_retires_a_copied_token(
    client: TestClient, admin: Admin, test_session: Session
) -> None:
    login_admin(client, admin)

    stolen = client.cookies[ADMIN_REFRESH_COOKIE]

    assert client.post("/admin/auth/logout").status_code == 204
    test_session.expire_all()

    response = client.post(
        "/admin/auth/refresh",
        cookies={ADMIN_REFRESH_COOKIE: stolen},
    )

    assert response.status_code == 401


# checks signing a patient out leaves an admin session alone
def test_patient_logout_does_not_disturb_an_admin_session(
    client: TestClient, patient: Patient, admin: Admin, test_session: Session
) -> None:
    login_patient(client, patient)
    login_admin(client, admin)

    assert client.post("/auth/logout").status_code == 204
    test_session.expire_all()

    # separate accounts and separate versions, so one does not cascade
    assert client.post("/admin/auth/refresh").status_code == 200


# checks signing out bumps the account's version exactly once
def test_logout_bumps_the_token_version(
    client: TestClient, patient: Patient, test_session: Session
) -> None:
    before = patient.token_version

    login_patient(client, patient)
    assert client.post("/auth/logout").status_code == 204

    test_session.expire_all()

    assert patient.token_version == before + 1


# checks a stale version is refused even while the account is healthy
def test_refresh_rejects_a_stale_token_version(
    client: TestClient, patient: Patient, test_session: Session
) -> None:
    login_patient(client, patient)
    issued = client.cookies[PATIENT_REFRESH_COOKIE]

    # simulate a password change or a sign-out from another device
    patient.token_version += 1
    test_session.commit()

    response = client.post(
        "/auth/refresh",
        cookies={PATIENT_REFRESH_COOKIE: issued},
    )

    assert response.status_code == 401


# checks signing out without a cookie is not an error
def test_logout_without_a_cookie_succeeds(client: TestClient) -> None:
    assert client.post("/auth/logout").status_code == 204


# checks an unreadable cookie is cleared rather than refused
def test_logout_with_a_garbage_cookie_succeeds(client: TestClient) -> None:
    response = client.post(
        "/auth/logout",
        cookies={PATIENT_REFRESH_COOKIE: "not-a-jwt"},
    )

    assert response.status_code == 204

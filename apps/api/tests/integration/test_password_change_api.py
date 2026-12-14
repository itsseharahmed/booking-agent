"""Signed-in patients and admins changing their own password."""

from collections.abc import Callable, Iterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.api.admin_auth import router as admin_auth_router
from optometry.api.auth import router as auth_router
from optometry.auth.rate_limit import ADMIN_LOGIN_LIMIT, LOGIN_LIMIT, get_auth_redis
from optometry.core.security import hash_password, verify_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, Admin
from optometry.db.models.patient import Patient
from optometry.db.session import get_db

PASSWORD = "SecurePassword123!"
NEW_PASSWORD = "BrandNewPassword456!"


@pytest.fixture
def app(
    test_session: Session,
    test_redis,
    monkeypatch: pytest.MonkeyPatch,
) -> FastAPI:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    # a cookie marked Secure is dropped by the test client over http
    monkeypatch.setenv("COOKIE_SECURE", "false")

    application = FastAPI()
    application.include_router(auth_router)
    application.include_router(admin_auth_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    application.dependency_overrides[get_db] = override_db
    application.dependency_overrides[get_auth_redis] = lambda: test_redis

    return application


@pytest.fixture
def device(app: FastAPI) -> Iterator[Callable[[], TestClient]]:
    """Each call is a separate browser with its own cookies."""
    clients: list[TestClient] = []

    def make() -> TestClient:
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield make

    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def patient(test_session: Session) -> Patient:
    record = Patient(
        first_name="Test",
        last_name="Patient",
        email=f"change-{uuid4().hex}@example.com",
        password_hash=hash_password(PASSWORD),
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


@pytest.fixture
def admin(test_session: Session) -> Admin:
    record = Admin(
        email=f"change-admin-{uuid4().hex}@example.com",
        password_hash=hash_password(PASSWORD),
        role=ADMIN_ROLE_OWNER,
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


# signs in and returns the bearer header for later calls
def sign_in(client: TestClient, path: str, email: str, password=PASSWORD) -> dict:
    response = client.post(path, json={"email": email, "password": password})
    assert response.status_code == 200, response.text

    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def patient_in(client: TestClient, patient: Patient, password=PASSWORD) -> dict:
    return sign_in(client, "/auth/login", patient.email, password)


def admin_in(client: TestClient, admin: Admin, password=PASSWORD) -> dict:
    return sign_in(client, "/admin/auth/login", admin.email, password)


def change(client: TestClient, path: str, headers: dict, current, new):
    return client.post(
        path,
        json={"current_password": current, "new_password": new},
        headers=headers,
    )


# --- patients --------------------------------------------------------------


def test_patient_changes_password_and_old_one_stops_working(
    device, patient, test_session
) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    response = change(browser, "/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert response.status_code == 204
    test_session.refresh(patient)
    assert verify_password(NEW_PASSWORD, patient.password_hash)

    old = browser.post(
        "/auth/login", json={"email": patient.email, "password": PASSWORD}
    )
    assert old.status_code == 401
    patient_in(browser, patient, NEW_PASSWORD)


def test_patient_stays_signed_in_on_this_device(device, patient) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    change(browser, "/auth/password", headers, PASSWORD, NEW_PASSWORD)

    # the fresh cookie set by the change still renews the session
    assert browser.post("/auth/refresh").status_code == 200


def test_patient_other_devices_are_signed_out(device, patient) -> None:
    laptop = device()
    phone = device()
    headers = patient_in(laptop, patient)
    patient_in(phone, patient)

    change(laptop, "/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert phone.post("/auth/refresh").status_code == 401


def test_wrong_current_password_changes_nothing(
    device, patient, test_session
) -> None:
    laptop = device()
    phone = device()
    headers = patient_in(laptop, patient)
    patient_in(phone, patient)

    response = change(
        laptop, "/auth/password", headers, "NotMyPassword123!", NEW_PASSWORD
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Your current password is incorrect."
    test_session.refresh(patient)
    assert verify_password(PASSWORD, patient.password_hash)
    # no version bump, so nobody was signed out
    assert phone.post("/auth/refresh").status_code == 200


def test_new_password_must_differ(device, patient) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    response = change(browser, "/auth/password", headers, PASSWORD, PASSWORD)

    assert response.status_code == 400
    assert "different" in response.json()["detail"]


def test_new_password_must_meet_the_length_rule(device, patient) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    response = change(browser, "/auth/password", headers, PASSWORD, "short")

    assert response.status_code == 422


def test_changing_requires_signing_in(device) -> None:
    response = device().post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 401


def test_an_admin_token_cannot_change_a_patient_password(device, admin) -> None:
    browser = device()
    headers = admin_in(browser, admin)

    response = change(browser, "/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert response.status_code == 401


def test_guessing_the_current_password_is_rate_limited(device, patient) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    # the sign-in above already used one attempt from this caller
    statuses = [
        change(
            browser, "/auth/password", headers, "Guess123456789!", NEW_PASSWORD
        ).status_code
        for _ in range(LOGIN_LIMIT)
    ]

    assert statuses[-1] == 429


# --- admins ----------------------------------------------------------------


def test_admin_changes_password_and_old_one_stops_working(
    device, admin, test_session
) -> None:
    browser = device()
    headers = admin_in(browser, admin)

    response = change(browser, "/admin/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert response.status_code == 204
    test_session.refresh(admin)
    assert verify_password(NEW_PASSWORD, admin.password_hash)


def test_admin_stays_signed_in_here_and_out_elsewhere(device, admin) -> None:
    laptop = device()
    phone = device()
    headers = admin_in(laptop, admin)
    admin_in(phone, admin)

    change(laptop, "/admin/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert laptop.post("/admin/auth/refresh").status_code == 200
    assert phone.post("/admin/auth/refresh").status_code == 401


def test_admin_wrong_current_password_is_refused(device, admin) -> None:
    browser = device()
    headers = admin_in(browser, admin)

    response = change(
        browser, "/admin/auth/password", headers, "NotMyPassword123!", NEW_PASSWORD
    )

    assert response.status_code == 400


def test_a_patient_token_cannot_change_an_admin_password(device, patient) -> None:
    browser = device()
    headers = patient_in(browser, patient)

    response = change(browser, "/admin/auth/password", headers, PASSWORD, NEW_PASSWORD)

    assert response.status_code in (401, 403)


def test_admin_guessing_is_rate_limited(device, admin) -> None:
    browser = device()
    headers = admin_in(browser, admin)

    statuses = [
        change(
            browser,
            "/admin/auth/password",
            headers,
            "Guess123456789!",
            NEW_PASSWORD,
        ).status_code
        for _ in range(ADMIN_LOGIN_LIMIT)
    ]

    assert statuses[-1] == 429
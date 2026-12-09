"""Password reset: the security properties, not just the happy path."""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.admin_auth import router as admin_auth_router
from optometry.api.auth import router as auth_router
from optometry.auth.password_reset import (
    RESET_TOKEN_TTL_MINUTES,
    hash_reset_token,
)
from optometry.auth.rate_limit import get_auth_redis
from optometry.core.cookies import PATIENT_REFRESH_COOKIE
from optometry.core.security import hash_password, verify_password
from optometry.db.models.admin import Admin
from optometry.db.models.password_reset_token import PasswordResetToken
from optometry.db.models.patient import Patient
from optometry.db.session import get_db
from optometry.notifications.email import get_email_sender
from tests.support import FailingEmailSender, RecordingEmailSender

OLD_PASSWORD = "OldPassword123!"
NEW_PASSWORD = "BrandNewPassword456!"


@pytest.fixture
def mailbox() -> RecordingEmailSender:
    return RecordingEmailSender()


@pytest.fixture
def client(
    test_session: Session,
    test_redis,
    mailbox: RecordingEmailSender,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("APP_BASE_URL", "https://booking.example.com")

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(admin_auth_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = lambda: mailbox

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def patient(test_session: Session) -> Patient:
    record = Patient(
        first_name="Test",
        last_name="Patient",
        email=f"reset-{uuid4().hex}@example.com",
        password_hash=hash_password(OLD_PASSWORD),
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


@pytest.fixture
def admin(test_session: Session) -> Admin:
    record = Admin(
        email=f"reset-admin-{uuid4().hex}@example.com",
        password_hash=hash_password(OLD_PASSWORD),
        is_active=True,
    )
    test_session.add(record)
    test_session.flush()

    return record


def link_token(mailbox: RecordingEmailSender) -> str:
    """Pull the raw token out of the most recent email."""
    return mailbox.sent[-1].body.split("token=")[1].split()[0]


# checks an unknown address is answered exactly like a known one
def test_unknown_email_is_indistinguishable(
    client: TestClient, mailbox: RecordingEmailSender
) -> None:
    response = client.post(
        "/auth/password-reset",
        json={"email": f"nobody-{uuid4().hex}@example.com"},
    )

    # any other status would turn this endpoint into an account lookup
    assert response.status_code == 202
    assert mailbox.sent == []


# checks a known address receives a link
def test_known_email_receives_a_link(
    client: TestClient, patient: Patient, mailbox: RecordingEmailSender
) -> None:
    response = client.post(
        "/auth/password-reset",
        json={"email": patient.email},
    )

    assert response.status_code == 202
    assert len(mailbox.sent) == 1
    assert mailbox.sent[0].to == patient.email
    assert "https://booking.example.com/reset-password?token=" in (mailbox.sent[0].body)


# checks a deactivated account gets no link but the same response
def test_inactive_patient_gets_no_link(
    client: TestClient,
    patient: Patient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    patient.is_active = False
    test_session.flush()

    response = client.post(
        "/auth/password-reset",
        json={"email": patient.email},
    )

    assert response.status_code == 202
    assert mailbox.sent == []


# checks the database never holds the usable token
def test_only_the_hash_is_stored(
    client: TestClient,
    patient: Patient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})

    raw_token = link_token(mailbox)

    stored = test_session.scalars(select(PasswordResetToken)).all()

    assert len(stored) == 1
    # a database leak must not hand over working reset links
    assert stored[0].token_hash != raw_token
    assert stored[0].token_hash == hash_reset_token(raw_token)


# checks the new password works and the old one stops working
def test_reset_replaces_the_password(
    client: TestClient,
    patient: Patient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})

    response = client.post(
        "/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": NEW_PASSWORD},
    )

    assert response.status_code == 204

    test_session.expire_all()

    assert verify_password(NEW_PASSWORD, patient.password_hash)
    assert not verify_password(OLD_PASSWORD, patient.password_hash)


# checks resetting signs the account out of every device
def test_reset_revokes_existing_sessions(
    client: TestClient,
    patient: Patient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    login = client.post(
        "/auth/login",
        json={"email": patient.email, "password": OLD_PASSWORD},
    )
    assert login.status_code == 200

    client.post("/auth/password-reset", json={"email": patient.email})
    client.post(
        "/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": NEW_PASSWORD},
    )

    test_session.expire_all()

    # someone resetting a password they fear is known expects this
    assert client.post("/auth/refresh").status_code == 401
    assert not client.cookies.get(PATIENT_REFRESH_COOKIE)


# checks a link cannot be redeemed twice
def test_token_is_single_use(
    client: TestClient, patient: Patient, mailbox: RecordingEmailSender
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})
    token = link_token(mailbox)

    first = client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "password": NEW_PASSWORD},
    )
    second = client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "password": "YetAnotherPassword789!"},
    )

    assert first.status_code == 204
    assert second.status_code == 400


# checks an expired link is refused
def test_expired_token_is_refused(
    client: TestClient,
    patient: Patient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})
    token = link_token(mailbox)

    record = test_session.scalar(select(PasswordResetToken))
    assert record is not None
    record.expires_at = datetime.now(UTC) - timedelta(
        minutes=RESET_TOKEN_TTL_MINUTES + 1
    )
    test_session.flush()

    response = client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "password": NEW_PASSWORD},
    )

    assert response.status_code == 400


# checks requesting again retires the previous link
def test_new_request_supersedes_the_old_link(
    client: TestClient, patient: Patient, mailbox: RecordingEmailSender
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})
    first_token = link_token(mailbox)

    client.post("/auth/password-reset", json={"email": patient.email})
    second_token = link_token(mailbox)

    assert first_token != second_token

    # two live links would mean the older email still works after the
    # patient asked for a fresh one
    stale = client.post(
        "/auth/password-reset/confirm",
        json={"token": first_token, "password": NEW_PASSWORD},
    )
    current = client.post(
        "/auth/password-reset/confirm",
        json={"token": second_token, "password": NEW_PASSWORD},
    )

    assert stale.status_code == 400
    assert current.status_code == 204


# checks a garbage token is refused the same way
def test_unknown_token_is_refused(client: TestClient) -> None:
    response = client.post(
        "/auth/password-reset/confirm",
        json={"token": "x" * 43, "password": NEW_PASSWORD},
    )

    assert response.status_code == 400


# checks the new password must meet the registration rule
def test_weak_password_is_rejected(
    client: TestClient, patient: Patient, mailbox: RecordingEmailSender
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})

    response = client.post(
        "/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": "short"},
    )

    assert response.status_code == 422


# checks a patient's link cannot reset an admin account
def test_patient_token_cannot_reset_an_admin(
    client: TestClient, patient: Patient, mailbox: RecordingEmailSender
) -> None:
    client.post("/auth/password-reset", json={"email": patient.email})

    response = client.post(
        "/admin/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": NEW_PASSWORD},
    )

    assert response.status_code == 400


# checks an admin's link cannot reset a patient account
def test_admin_token_cannot_reset_a_patient(
    client: TestClient, admin: Admin, mailbox: RecordingEmailSender
) -> None:
    client.post("/admin/auth/password-reset", json={"email": admin.email})

    response = client.post(
        "/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": NEW_PASSWORD},
    )

    assert response.status_code == 400


# checks the admin flow works on its own terms
def test_admin_reset_replaces_the_password(
    client: TestClient,
    admin: Admin,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    request = client.post(
        "/admin/auth/password-reset",
        json={"email": admin.email},
    )

    assert request.status_code == 202
    assert "/admin/reset-password?token=" in mailbox.sent[-1].body

    response = client.post(
        "/admin/auth/password-reset/confirm",
        json={"token": link_token(mailbox), "password": NEW_PASSWORD},
    )

    assert response.status_code == 204

    test_session.expire_all()

    assert verify_password(NEW_PASSWORD, admin.password_hash)


# checks repeated requests for one address are capped
def test_requests_are_rate_limited_per_address(
    client: TestClient, patient: Patient
) -> None:
    statuses = [
        client.post(
            "/auth/password-reset",
            json={"email": patient.email},
        ).status_code
        for _ in range(5)
    ]

    # an uncapped endpoint sends unlimited email to an address its owner
    # did not nominate
    assert 429 in statuses


# checks a provider outage does not reveal whether the account exists
def test_delivery_failure_still_answers_202(
    test_session: Session,
    test_redis,
    patient: Patient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_BASE_URL", "https://booking.example.com")

    app = FastAPI()
    app.include_router(auth_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = lambda: FailingEmailSender()

    with TestClient(app) as failing_client:
        response = failing_client.post(
            "/auth/password-reset",
            json={"email": patient.email},
        )

    assert response.status_code == 202


# checks reset finds an address stored with capitals, as login does
def test_mixed_case_stored_email_still_gets_a_link(
    client: TestClient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    address = f"Mixed.Case-{uuid4().hex}@Example.com"

    test_session.add(
        Patient(
            first_name="Mixed",
            last_name="Case",
            email=address,
            password_hash=hash_password(OLD_PASSWORD),
            is_active=True,
        )
    )
    test_session.flush()

    # login compares case-insensitively, so reset must too, or a patient
    # can sign in but never recover the account
    response = client.post(
        "/auth/password-reset",
        json={"email": address.lower()},
    )

    assert response.status_code == 202
    assert len(mailbox.sent) == 1


# checks the admin lookup is case-insensitive as well
def test_mixed_case_admin_email_still_gets_a_link(
    client: TestClient,
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    address = f"Front.Desk-{uuid4().hex}@Example.com"

    test_session.add(
        Admin(
            email=address,
            password_hash=hash_password(OLD_PASSWORD),
            is_active=True,
        )
    )
    test_session.flush()

    response = client.post(
        "/admin/auth/password-reset",
        json={"email": address.upper()},
    )

    assert response.status_code == 202
    assert len(mailbox.sent) == 1


# checks the server log says when no account matched
def test_unmatched_request_is_logged_without_the_address(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    address = f"nobody-{uuid4().hex}@example.com"

    with caplog.at_level(logging.INFO, logger="optometry.api.auth"):
        client.post("/auth/password-reset", json={"email": address})

    # the response hides this; the trusted server log should not
    assert "no active patient matched" in caplog.text
    # an unmatched address may belong to nobody, so it stays out
    assert address not in caplog.text


# checks the server log records which patient a link went to
def test_issued_link_is_logged_by_id(
    client: TestClient,
    patient: Patient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="optometry.api.auth"):
        client.post("/auth/password-reset", json={"email": patient.email})

    assert f"issued to patient {patient.id}" in caplog.text
    # the id is enough to trace it; the address is not needed
    assert patient.email not in caplog.text

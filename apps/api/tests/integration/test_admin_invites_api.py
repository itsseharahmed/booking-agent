"""Administrator invitations: owner-only, single use, clinic-scoped."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.admin_account import router as admin_account_router
from optometry.api.admin_auth import router as admin_auth_router
from optometry.api.admin_invites import router as admin_invites_router
from optometry.auth.admin_invites import hash_invite_token
from optometry.auth.rate_limit import get_auth_redis
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import (
    create_admin_access_token,
    hash_password,
    verify_password,
)
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.admin_invite import AdminInvite
from optometry.db.models.clinic import Clinic
from optometry.db.session import get_db
from optometry.notifications.email import get_email_sender
from tests.support import FailingEmailSender, RecordingEmailSender

PASSWORD = "InvitedPassword123!"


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
    app.include_router(admin_auth_router)
    app.include_router(admin_account_router)
    app.include_router(admin_invites_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = lambda: mailbox

    with TestClient(app) as test_client:
        yield test_client


def make_admin(db: Session, role: str) -> Admin:
    admin = Admin(
        email=f"{role}-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=role,
        is_active=True,
    )
    db.add(admin)
    db.flush()

    return admin


def headers_for(admin: Admin) -> dict[str, str]:
    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=get_jwt_secret_key(),
    )

    return {"Authorization": f"Bearer {token}"}


def make_clinic(db: Session, name: str) -> Clinic:
    clinic = Clinic(
        name=name,
        address_line1="1 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        timezone="America/Toronto",
        appointment_price=120,
        is_active=True,
    )
    db.add(clinic)
    db.flush()

    return clinic


@pytest.fixture
def owner(test_session: Session) -> Admin:
    return make_admin(test_session, ADMIN_ROLE_OWNER)


@pytest.fixture
def staff(test_session: Session) -> Admin:
    return make_admin(test_session, ADMIN_ROLE_STAFF)


@pytest.fixture
def clinics(test_session: Session) -> list[Clinic]:
    return [
        make_clinic(test_session, "HavenView Optics"),
        make_clinic(test_session, "Lawrence Optical"),
    ]


def invite(
    client: TestClient,
    owner: Admin,
    email: str,
    clinic_ids: list[int],
):
    return client.post(
        "/admin/invites",
        json={"email": email, "clinic_ids": clinic_ids},
        headers=headers_for(owner),
    )


def token_from(mailbox: RecordingEmailSender) -> str:
    body = mailbox.sent[-1].body
    marker = "/admin/accept-invite?token="
    start = body.index(marker) + len(marker)

    return body[start:].split()[0]


# --- issuing ---------------------------------------------------------------


def test_owner_invites_and_email_carries_link(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    response = invite(client, owner, "New.Staff@Example.com", [clinics[0].id])

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new.staff@example.com"
    assert body["clinic_ids"] == [clinics[0].id]
    assert body["email_sent"] is True

    assert len(mailbox.sent) == 1
    assert mailbox.sent[0].to == "new.staff@example.com"
    assert (
        "https://booking.example.com/admin/accept-invite?token=" in mailbox.sent[0].body
    )
    assert owner.email in mailbox.sent[0].body


def test_only_the_hash_is_stored(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    invite(client, owner, "hash@example.com", [clinics[0].id])
    raw_token = token_from(mailbox)

    record = test_session.scalar(
        select(AdminInvite).where(AdminInvite.email == "hash@example.com")
    )

    assert record is not None
    assert record.token_hash == hash_invite_token(raw_token)
    assert record.token_hash != raw_token


def test_staff_cannot_invite(
    client: TestClient,
    staff: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    response = invite(client, staff, "someone@example.com", [clinics[0].id])

    assert response.status_code == 403
    assert mailbox.sent == []


def test_invite_requires_authentication(
    client: TestClient,
    clinics: list[Clinic],
) -> None:
    response = client.post(
        "/admin/invites",
        json={"email": "x@example.com", "clinic_ids": [clinics[0].id]},
    )

    assert response.status_code == 401


def test_invite_requires_at_least_one_clinic(
    client: TestClient,
    owner: Admin,
) -> None:
    response = invite(client, owner, "noclinic@example.com", [])

    assert response.status_code == 422


def test_invite_rejects_unknown_clinic(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    missing_id = max(clinic.id for clinic in clinics) + 1000

    response = invite(
        client,
        owner,
        "unknown@example.com",
        [clinics[0].id, missing_id],
    )

    assert response.status_code == 422
    assert str(missing_id) in response.json()["detail"]
    assert mailbox.sent == []


def test_invite_rejects_existing_admin_any_case(
    client: TestClient,
    owner: Admin,
    staff: Admin,
    clinics: list[Clinic],
) -> None:
    response = invite(client, owner, staff.email.upper(), [clinics[0].id])

    assert response.status_code == 409


def test_failed_email_still_creates_invite(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    test_session: Session,
) -> None:
    client.app.dependency_overrides[get_email_sender] = FailingEmailSender

    response = invite(client, owner, "bounce@example.com", [clinics[0].id])

    assert response.status_code == 201
    assert response.json()["email_sent"] is False
    assert test_session.scalar(
        select(AdminInvite).where(AdminInvite.email == "bounce@example.com")
    )


def test_reinviting_revokes_the_older_link(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    invite(client, owner, "twice@example.com", [clinics[0].id])
    first_token = token_from(mailbox)

    invite(client, owner, "twice@example.com", [clinics[1].id])
    second_token = token_from(mailbox)

    old = client.post(
        "/admin/invites/accept",
        json={"token": first_token, "password": PASSWORD},
    )
    assert old.status_code == 400

    new = client.post(
        "/admin/invites/accept",
        json={"token": second_token, "password": PASSWORD},
    )
    assert new.status_code == 204


# --- listing and revoking --------------------------------------------------


def test_owner_lists_only_pending_invites(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    invite(client, owner, "pending@example.com", [clinics[0].id])
    invite(client, owner, "accepted@example.com", [clinics[0].id])
    client.post(
        "/admin/invites/accept",
        json={"token": token_from(mailbox), "password": PASSWORD},
    )
    invite(client, owner, "expired@example.com", [clinics[0].id])
    expired = test_session.scalar(
        select(AdminInvite).where(AdminInvite.email == "expired@example.com")
    )
    expired.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    test_session.flush()

    response = client.get("/admin/invites", headers=headers_for(owner))

    assert response.status_code == 200
    emails = [item["email"] for item in response.json()]
    assert emails == ["pending@example.com"]


def test_staff_cannot_list_invites(client: TestClient, staff: Admin) -> None:
    response = client.get("/admin/invites", headers=headers_for(staff))

    assert response.status_code == 403


def test_revoked_invite_cannot_be_accepted(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    created = invite(client, owner, "revoke@example.com", [clinics[0].id])
    raw_token = token_from(mailbox)

    response = client.delete(
        f"/admin/invites/{created.json()['id']}",
        headers=headers_for(owner),
    )
    assert response.status_code == 204

    accepted = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": PASSWORD},
    )
    assert accepted.status_code == 400


def test_revoking_twice_is_not_found(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
) -> None:
    created = invite(client, owner, "again@example.com", [clinics[0].id])
    path = f"/admin/invites/{created.json()['id']}"

    assert client.delete(path, headers=headers_for(owner)).status_code == 204
    assert client.delete(path, headers=headers_for(owner)).status_code == 404


def test_staff_cannot_revoke(
    client: TestClient,
    owner: Admin,
    staff: Admin,
    clinics: list[Clinic],
) -> None:
    created = invite(client, owner, "keep@example.com", [clinics[0].id])

    response = client.delete(
        f"/admin/invites/{created.json()['id']}",
        headers=headers_for(staff),
    )

    assert response.status_code == 403


# --- accepting -------------------------------------------------------------


def test_accept_creates_scoped_staff_who_can_sign_in(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    invite(client, owner, "joiner@example.com", [clinics[1].id, clinics[0].id])

    response = client.post(
        "/admin/invites/accept",
        json={"token": token_from(mailbox), "password": PASSWORD},
    )
    assert response.status_code == 204

    admin = test_session.scalar(
        select(Admin).where(Admin.email == "joiner@example.com")
    )
    assert admin is not None
    assert admin.role == ADMIN_ROLE_STAFF
    assert verify_password(PASSWORD, admin.password_hash)

    granted = set(
        test_session.scalars(
            select(AdminClinic.clinic_id).where(AdminClinic.admin_id == admin.id)
        )
    )
    assert granted == {clinics[0].id, clinics[1].id}

    login = client.post(
        "/admin/auth/login",
        json={"email": "joiner@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200

    me = client.get(
        "/admin/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json() == {
        "id": admin.id,
        "email": "joiner@example.com",
        "role": "staff",
        "clinic_ids": sorted([clinics[0].id, clinics[1].id]),
    }


def test_invite_works_only_once(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    invite(client, owner, "once@example.com", [clinics[0].id])
    raw_token = token_from(mailbox)

    first = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": PASSWORD},
    )
    second = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": "AnotherPassword123!"},
    )

    assert first.status_code == 204
    assert second.status_code == 400


def test_expired_invite_is_rejected(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    invite(client, owner, "late@example.com", [clinics[0].id])
    raw_token = token_from(mailbox)

    record = test_session.scalar(
        select(AdminInvite).where(AdminInvite.email == "late@example.com")
    )
    record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    test_session.flush()

    response = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": PASSWORD},
    )

    assert response.status_code == 400
    assert (
        test_session.scalar(select(Admin).where(Admin.email == "late@example.com"))
        is None
    )


def test_unknown_token_gets_the_same_answer(client: TestClient) -> None:
    response = client.post(
        "/admin/invites/accept",
        json={"token": "x" * 43, "password": PASSWORD},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "This invitation is not valid."


def test_accept_rejects_short_password(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
) -> None:
    invite(client, owner, "short@example.com", [clinics[0].id])

    response = client.post(
        "/admin/invites/accept",
        json={"token": token_from(mailbox), "password": "short"},
    )

    assert response.status_code == 422


def test_accept_conflicts_if_account_appeared_meanwhile(
    client: TestClient,
    owner: Admin,
    clinics: list[Clinic],
    mailbox: RecordingEmailSender,
    test_session: Session,
) -> None:
    invite(client, owner, "race@example.com", [clinics[0].id])
    raw_token = token_from(mailbox)

    # created through the command-line tool after the invite went out
    test_session.add(
        Admin(
            email="race@example.com",
            password_hash=hash_password("SecurePassword123!"),
            role=ADMIN_ROLE_OWNER,
            is_active=True,
        )
    )
    test_session.flush()

    response = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": PASSWORD},
    )

    assert response.status_code == 409


# --- the signed-in admin ---------------------------------------------------


def test_me_reports_owner_with_no_clinic_rows(
    client: TestClient,
    owner: Admin,
) -> None:
    response = client.get("/admin/me", headers=headers_for(owner))

    assert response.status_code == 200
    assert response.json()["role"] == "owner"
    assert response.json()["clinic_ids"] == []


def test_me_requires_authentication(client: TestClient) -> None:
    assert client.get("/admin/me").status_code == 401

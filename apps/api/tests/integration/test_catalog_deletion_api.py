"""Deleting clinics, optometrists and services.

Only upcoming bookings block a delete. Setup that points at the record is
cleared with it. A record with past or cancelled appointments is hidden
rather than removed, so that history keeps its names.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.admin_audit import router as admin_audit_router
from optometry.api.admin_clinic_knowledge import router as clinic_knowledge_router
from optometry.api.admin_invites import router as admin_invites_router
from optometry.api.clinics import router as clinics_router
from optometry.api.optometrists import router as optometrists_router
from optometry.api.schedules import router as schedules_router
from optometry.api.services import get_service_embedder
from optometry.api.services import router as services_router
from optometry.cache.redis_client import get_shared_redis_client
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import create_admin_access_token, hash_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.admin_invite import AdminInvite, AdminInviteClinic
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.audit_event import AuditEvent
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.notifications.email import get_email_sender
from tests.support import DeterministicEmbedder

TORONTO = ZoneInfo("America/Toronto")


class SilentEmailSender:
    def send(self, message) -> None:
        return None


@pytest.fixture
def client(
    test_session: Session,
    test_redis,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    monkeypatch.setenv("APP_BASE_URL", "https://booking.example.com")

    app = FastAPI()
    for router in (
        clinics_router,
        optometrists_router,
        services_router,
        schedules_router,
        clinic_knowledge_router,
        admin_invites_router,
        admin_appointments_router,
        admin_audit_router,
    ):
        app.include_router(router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_service_embedder] = DeterministicEmbedder
    app.dependency_overrides[get_email_sender] = SilentEmailSender

    with TestClient(app) as test_client:
        yield test_client


def headers_for(db: Session, role: str, clinic_ids: list[int] | None = None):
    admin = Admin(
        email=f"{role}-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=role,
        is_active=True,
    )
    db.add(admin)
    db.flush()

    db.add_all(
        AdminClinic(admin_id=admin.id, clinic_id=clinic_id)
        for clinic_id in clinic_ids or []
    )
    db.flush()

    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=get_jwt_secret_key(),
    )

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def owner(test_session: Session) -> dict[str, str]:
    return headers_for(test_session, ADMIN_ROLE_OWNER)


@pytest.fixture
def setup(test_session: Session) -> dict:
    clinic = Clinic(
        name=f"Lawrence Optical {uuid4().hex[:6]}",
        address_line1="1 Lawrence Avenue",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        timezone="America/Toronto",
        appointment_price=Decimal("95.00"),
        is_active=True,
    )
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Contact Lens Fitting {uuid4().hex[:6]}")
    patient = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com",
        is_active=True,
    )
    test_session.add_all([clinic, doctor, service, patient])
    test_session.flush()

    test_session.add(OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id))
    test_session.flush()

    test_session.add(
        WorkingSchedule(
            clinic_id=clinic.id,
            optometrist_id=doctor.id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(17, 0),
            is_active=True,
        )
    )
    test_session.flush()

    return {"clinic": clinic, "doctor": doctor, "service": service, "patient": patient}


# an appointment some days from now; negative days put it in the past
def appointment(
    db: Session,
    setup: dict,
    *,
    days: int,
    status: str = "booked",
) -> Appointment:
    start = datetime.combine(
        datetime.now(UTC).date() + timedelta(days=days),
        time(10),
        tzinfo=TORONTO,
    )

    record = Appointment(
        clinic_id=setup["clinic"].id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        patient_id=setup["patient"].id,
        start_at=start,
        end_at=start + timedelta(minutes=20),
        appointment_price=Decimal("95.00"),
        status=status,
        cancelled_at=start - timedelta(days=1) if status == "cancelled" else None,
    )
    db.add(record)
    db.flush()

    return record


TARGETS = [
    ("clinic", "/clinics"),
    ("doctor", "/optometrists"),
    ("service", "/services"),
]


# --- upcoming bookings block -----------------------------------------------


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_an_upcoming_booking_blocks_the_delete(
    client, setup, owner, test_session, key, path
) -> None:
    appointment(test_session, setup, days=3)
    appointment(test_session, setup, days=5)
    record = setup[key]

    response = client.delete(f"{path}/{record.id}", headers=owner)

    assert response.status_code == 409
    assert "has 2 upcoming appointments" in response.json()["detail"]
    assert "Cancel them first" in response.json()["detail"]

    # nothing was cleared
    test_session.expire_all()
    assert record.deleted_at is None
    assert test_session.scalars(select(WorkingSchedule)).first() is not None


def test_one_upcoming_booking_is_counted_in_the_singular(
    client, setup, owner, test_session
) -> None:
    appointment(test_session, setup, days=3)

    response = client.delete(f"/optometrists/{setup['doctor'].id}", headers=owner)

    assert response.json()["detail"] == (
        "Shahina Shaikh has 1 upcoming appointment. Cancel them first, then delete."
    )


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_cancelled_upcoming_appointments_do_not_block(
    client, setup, owner, test_session, key, path
) -> None:
    appointment(test_session, setup, days=3, status="cancelled")

    response = client.delete(f"{path}/{setup[key].id}", headers=owner)

    assert response.status_code == 204


# --- history is kept -------------------------------------------------------


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_a_record_with_history_is_hidden_not_removed(
    client, setup, owner, test_session, key, path
) -> None:
    past = appointment(test_session, setup, days=-10)
    record = setup[key]
    record_id = record.id

    response = client.delete(f"{path}/{record_id}", headers=owner)
    assert response.status_code == 204

    test_session.expire_all()
    kept = test_session.get(type(record), record_id)

    # still there for the past appointment, but gone and switched off
    assert kept is not None
    assert kept.deleted_at is not None
    assert kept.is_active is False
    assert test_session.get(Appointment, past.id) is not None

    listed = client.get(path, headers=owner).json()
    assert record_id not in [item["id"] for item in listed]


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_a_deleted_record_cannot_be_switched_back_on(
    client, setup, owner, test_session, key, path
) -> None:
    appointment(test_session, setup, days=-10)
    record_id = setup[key].id

    client.delete(f"{path}/{record_id}", headers=owner)

    response = client.patch(
        f"{path}/{record_id}", json={"is_active": True}, headers=owner
    )

    assert response.status_code == 404
    assert client.delete(f"{path}/{record_id}", headers=owner).status_code == 404


def test_the_day_sheet_still_names_a_deleted_doctor(
    client, setup, owner, test_session
) -> None:
    past = appointment(test_session, setup, days=-10)

    client.delete(f"/optometrists/{setup['doctor'].id}", headers=owner)

    response = client.get(
        "/admin/appointments",
        params={
            "clinic_id": setup["clinic"].id,
            "date": past.start_at.astimezone(TORONTO).date().isoformat(),
        },
        headers=owner,
    )

    [entry] = response.json()["appointments"]
    assert entry["optometrist_name"] == "Shahina Shaikh"


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_a_record_with_no_history_is_removed(
    client, setup, owner, test_session, key, path
) -> None:
    record = setup[key]
    record_id = record.id

    response = client.delete(f"{path}/{record_id}", headers=owner)

    assert response.status_code == 204
    test_session.expire_all()
    assert test_session.get(type(record), record_id) is None


# --- setup is cleared ------------------------------------------------------


def test_deleting_a_doctor_clears_shifts_and_unused_assignments(
    client, setup, owner, test_session
) -> None:
    doctor_id = setup["doctor"].id
    other = Clinic(
        name=f"HavenView Optics {uuid4().hex[:6]}",
        address_line1="2 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1B 1B1",
        is_active=True,
    )
    test_session.add(other)
    test_session.flush()
    test_session.add(OptometristClinic(optometrist_id=doctor_id, clinic_id=other.id))
    test_session.flush()

    # history at Lawrence only
    appointment(test_session, setup, days=-10)

    client.delete(f"/optometrists/{doctor_id}", headers=owner)

    test_session.expire_all()
    shifts = test_session.scalars(
        select(WorkingSchedule).where(WorkingSchedule.optometrist_id == doctor_id)
    ).all()

    assert shifts == []
    # the assignment with history stays, because the past appointment
    # points at it; the unused one is gone
    assert (
        test_session.get(OptometristClinic, (doctor_id, setup["clinic"].id)) is not None
    )
    assert test_session.get(OptometristClinic, (doctor_id, other.id)) is None


def test_deleting_a_clinic_clears_staff_invites_and_its_information(
    client, setup, owner, test_session
) -> None:
    clinic_id = setup["clinic"].id
    staff_headers = headers_for(test_session, ADMIN_ROLE_STAFF, [clinic_id])

    invite = AdminInvite(
        email=f"new-{uuid4().hex}@example.com",
        token_hash=uuid4().hex,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    test_session.add(invite)
    test_session.flush()
    test_session.add(AdminInviteClinic(invite_id=invite.id, clinic_id=clinic_id))
    test_session.add(ClinicKnowledge(clinic_id=clinic_id, hours_info="9 to 5"))
    test_session.add(
        ClinicKnowledgeChunk(
            clinic_id=clinic_id,
            source_field="hours_info",
            content="Open 9 to 5",
            embedding=DeterministicEmbedder().embed_query("Open 9 to 5"),
        )
    )
    test_session.flush()
    appointment(test_session, setup, days=-10)

    response = client.delete(f"/clinics/{clinic_id}", headers=owner)
    assert response.status_code == 204

    test_session.expire_all()
    for model, column in (
        (AdminClinic, AdminClinic.clinic_id),
        (AdminInviteClinic, AdminInviteClinic.clinic_id),
        (ClinicKnowledge, ClinicKnowledge.clinic_id),
        (ClinicKnowledgeChunk, ClinicKnowledgeChunk.clinic_id),
        (WorkingSchedule, WorkingSchedule.clinic_id),
    ):
        assert (
            test_session.scalars(select(model).where(column == clinic_id)).all() == []
        )

    # the staff member no longer sees it
    assert client.get(f"/clinics/{clinic_id}", headers=staff_headers).status_code == 404


def test_a_deleted_service_frees_its_name(client, setup, owner, test_session) -> None:
    service = setup["service"]
    name = service.name
    appointment(test_session, setup, days=-10)

    client.delete(f"/services/{service.id}", headers=owner)

    response = client.post(
        "/services",
        json={"name": name.upper()},
        headers=owner,
    )

    assert response.status_code == 201, response.text


# --- nothing new can attach to a deleted record ----------------------------


def test_no_new_shift_for_a_deleted_doctor(client, setup, owner, test_session) -> None:
    appointment(test_session, setup, days=-10)
    client.delete(f"/optometrists/{setup['doctor'].id}", headers=owner)

    # the assignment survives for history, but cannot carry a new shift
    response = client.post(
        "/schedules",
        json={
            "optometrist_id": setup["doctor"].id,
            "clinic_id": setup["clinic"].id,
            "day_of_week": 2,
            "start_time": "09:00:00",
            "end_time": "12:00:00",
        },
        headers=owner,
    )

    assert response.status_code == 422


def test_no_invitation_to_a_deleted_clinic(client, setup, owner, test_session) -> None:
    appointment(test_session, setup, days=-10)
    client.delete(f"/clinics/{setup['clinic'].id}", headers=owner)

    response = client.post(
        "/admin/invites",
        json={
            "email": f"x-{uuid4().hex}@example.com",
            "clinic_ids": [setup["clinic"].id],
        },
        headers=owner,
    )

    assert response.status_code == 422


# --- who may delete, and the record of it ----------------------------------


@pytest.mark.parametrize(("key", "path"), TARGETS)
def test_staff_cannot_delete(client, setup, test_session, key, path) -> None:
    staff = headers_for(test_session, ADMIN_ROLE_STAFF, [setup["clinic"].id])

    response = client.delete(f"{path}/{setup[key].id}", headers=staff)

    assert response.status_code == 403


def test_the_delete_is_in_the_activity_log(client, setup, owner, test_session) -> None:
    appointment(test_session, setup, days=-10)
    service_id = setup["service"].id
    name = setup["service"].name

    client.delete(f"/services/{service_id}", headers=owner)

    [event] = test_session.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "service.deleted",
            AuditEvent.entity_id == service_id,
        )
    ).all()

    assert event.summary == f"Deleted service {name} (kept for 1 past appointment)"

    listed = client.get(
        "/admin/audit", params={"category": "service"}, headers=owner
    ).json()
    assert service_id in [item["entity_id"] for item in listed["events"]]

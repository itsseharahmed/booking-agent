"""The audit log: what gets recorded, that it cannot be rewritten, and
who can read it."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from optometry.agent.tools.booking import fetch_book_appointment
from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.admin_audit import router as admin_audit_router
from optometry.api.admin_invites import router as admin_invites_router
from optometry.api.admin_patients import router as admin_patients_router
from optometry.api.appointments import get_redis_client as get_patient_redis
from optometry.api.appointments import router as appointments_router
from optometry.api.clinics import router as clinics_router
from optometry.api.optometrists import router as optometrists_router
from optometry.api.schedules import router as schedules_router
from optometry.auth.admin_invites import issue_invite
from optometry.booking.service import cancel_appointment
from optometry.cache.redis_client import get_shared_redis_client
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import (
    create_access_token,
    create_admin_access_token,
    hash_password,
)
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.audit_event import AuditEvent
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.notifications.email import get_email_sender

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
        appointments_router,
        admin_appointments_router,
        admin_patients_router,
        admin_invites_router,
        admin_audit_router,
        clinics_router,
        optometrists_router,
        schedules_router,
    ):
        app.include_router(router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_patient_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = SilentEmailSender

    with TestClient(app) as test_client:
        yield test_client


@dataclass
class Signed:
    record: Admin
    headers: dict[str, str]


def make_admin(db: Session, role: str, clinic_ids: list[int] | None = None) -> Signed:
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

    return Signed(admin, {"Authorization": f"Bearer {token}"})


def patient_headers(patient: Patient) -> dict[str, str]:
    token = create_access_token(
        patient_id=patient.id,
        secret_key=get_jwt_secret_key(),
    )

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def setup(test_session: Session) -> dict:
    clinic = Clinic(
        name=f"HavenView Optics {uuid4().hex[:6]}",
        address_line1="1 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        timezone="America/Toronto",
        appointment_price=Decimal("95.00"),
        is_active=True,
    )
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Audit Exam {uuid4().hex[:6]}")
    patient = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        is_active=True,
    )
    test_session.add_all([clinic, doctor, service, patient])
    test_session.flush()

    test_session.add(OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id))
    test_session.flush()

    # a Monday at least three weeks out, so nothing has started yet
    target = datetime.now(UTC).date() + timedelta(days=21)
    target += timedelta(days=(0 - target.weekday()) % 7)

    test_session.add(
        WorkingSchedule(
            clinic_id=clinic.id,
            optometrist_id=doctor.id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(10, 0),
            is_active=True,
        )
    )
    test_session.flush()

    return {
        "clinic": clinic,
        "doctor": doctor,
        "service": service,
        "patient": patient,
        "date": target,
    }


@pytest.fixture
def owner(test_session: Session) -> Signed:
    return make_admin(test_session, ADMIN_ROLE_OWNER)


@pytest.fixture
def staff(test_session: Session, setup: dict) -> Signed:
    return make_admin(test_session, ADMIN_ROLE_STAFF, [setup["clinic"].id])


def slot(setup: dict, hour: int = 9, minute: int = 0) -> datetime:
    return datetime.combine(setup["date"], time(hour, minute), tzinfo=TORONTO)


def booking_body(setup: dict, at: datetime) -> dict:
    return {
        "clinic_id": setup["clinic"].id,
        "optometrist_id": setup["doctor"].id,
        "service_id": setup["service"].id,
        "start_at": at.isoformat(),
    }


def events(db: Session, **where) -> list[AuditEvent]:
    query = select(AuditEvent).order_by(AuditEvent.id)

    for column, value in where.items():
        query = query.where(getattr(AuditEvent, column) == value)

    return list(db.scalars(query))


def book_online(client: TestClient, setup: dict, at: datetime) -> int:
    response = client.post(
        "/appointments",
        json=booking_body(setup, at),
        headers=patient_headers(setup["patient"]),
    )
    assert response.status_code == 201, response.text

    return response.json()["id"]


# --- bookings and cancellations --------------------------------------------


def test_online_booking_is_recorded_with_names(client, setup, test_session) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    [event] = events(test_session, entity_type="appointment", entity_id=appointment_id)

    assert event.action == "appointment.booked"
    assert event.actor_type == "patient"
    assert event.actor_id == setup["patient"].id
    assert event.actor_label == "Amina Khan"
    assert event.clinic_id == setup["clinic"].id
    assert event.details["channel"] == "online"
    assert event.details["appointment_price"] == "95.00"
    assert "Amina Khan with Shahina Shaikh" in event.summary
    assert setup["clinic"].name in event.summary
    assert "9:00 AM" in event.summary


def test_front_desk_booking_names_the_admin(client, setup, staff, test_session) -> None:
    response = client.post(
        "/admin/appointments",
        json={**booking_body(setup, slot(setup)), "patient_id": setup["patient"].id},
        headers=staff.headers,
    )
    assert response.status_code == 201, response.text

    [event] = events(test_session, entity_id=response.json()["id"])

    assert event.action == "appointment.booked"
    assert event.actor_type == "admin"
    assert event.actor_id == staff.record.id
    assert event.actor_label == staff.record.email
    assert event.details["channel"] == "front_desk"


def test_assistant_booking_is_marked_as_the_assistant(setup, test_session) -> None:
    result = fetch_book_appointment(
        db=test_session,
        patient_id=setup["patient"].id,
        clinic_id=setup["clinic"].id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        start_at=slot(setup),
        now=datetime.now(UTC),
    )
    assert "error" not in result, result

    [event] = events(test_session, entity_id=result["appointment_id"])

    assert event.actor_type == "patient"
    assert event.details["channel"] == "assistant"


def test_a_refused_booking_records_nothing(client, setup, test_session) -> None:
    before = len(events(test_session, action="appointment.booked"))

    # 11:00 is outside the doctor's 9-10 shift
    response = client.post(
        "/appointments",
        json=booking_body(setup, slot(setup, 11)),
        headers=patient_headers(setup["patient"]),
    )

    assert response.status_code == 422
    assert len(events(test_session, action="appointment.booked")) == before


def test_patient_cancellation_is_recorded(client, setup, test_session) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    response = client.post(
        f"/appointments/{appointment_id}/cancel",
        headers=patient_headers(setup["patient"]),
    )
    assert response.status_code == 200, response.text

    booked, cancelled = events(test_session, entity_id=appointment_id)

    assert booked.action == "appointment.booked"
    assert cancelled.action == "appointment.cancelled"
    assert cancelled.actor_type == "patient"
    assert cancelled.summary.startswith("Cancelled Amina Khan")


def test_staff_cancellation_names_the_admin(client, setup, staff, test_session) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    response = client.post(
        f"/admin/appointments/{appointment_id}/cancel",
        headers=staff.headers,
    )
    assert response.status_code == 200, response.text

    cancelled = events(test_session, entity_id=appointment_id)[-1]

    assert cancelled.action == "appointment.cancelled"
    assert cancelled.actor_type == "admin"
    assert cancelled.actor_id == staff.record.id
    assert cancelled.details["channel"] == "front_desk"


def test_a_staff_cancellation_must_say_who(client, setup, test_session) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    with pytest.raises(ValueError):
        cancel_appointment(
            test_session,
            appointment_id,
            patient_id=None,
            now=datetime.now(UTC),
        )

    assert test_session.get(Appointment, appointment_id).status == "booked"


# --- patients and invitations ----------------------------------------------


def test_walk_in_patient_is_recorded_without_contact_details(
    client, staff, test_session
) -> None:
    response = client.post(
        "/admin/patients",
        json={"first_name": "Walk", "last_name": "In", "phone": "416-555-0199"},
        headers=staff.headers,
    )
    assert response.status_code == 201, response.text

    [event] = events(
        test_session, entity_type="patient", entity_id=response.json()["id"]
    )

    assert event.action == "patient.created"
    assert event.summary == "Added patient Walk In"
    # the log is not a second copy of the patient's contact details
    assert "4165550199" not in str(event.details)
    assert event.details == {"has_email": False, "has_phone": True}


def test_invitation_lifecycle_is_recorded(client, setup, owner, test_session) -> None:
    email = f"new-{uuid4().hex}@example.com"

    created = client.post(
        "/admin/invites",
        json={"email": email, "clinic_ids": [setup["clinic"].id]},
        headers=owner.headers,
    )
    assert created.status_code == 201, created.text
    invite_id = created.json()["id"]

    revoked = client.delete(f"/admin/invites/{invite_id}", headers=owner.headers)
    assert revoked.status_code == 204

    sent, withdrawn = events(test_session, entity_type="invite", entity_id=invite_id)

    assert sent.action == "invite.created"
    assert sent.actor_id == owner.record.id
    assert sent.summary == f"Invited {email} to manage {setup['clinic'].name}"
    assert withdrawn.action == "invite.revoked"
    assert withdrawn.summary == f"Withdrew the invitation for {email}"


def test_accepting_an_invitation_is_recorded_as_the_new_admin(
    client, setup, owner, test_session
) -> None:
    email = f"joiner-{uuid4().hex}@example.com"
    _, raw_token = issue_invite(
        test_session,
        email=email,
        clinic_ids=[setup["clinic"].id],
        invited_by=owner.record,
    )
    test_session.flush()

    response = client.post(
        "/admin/invites/accept",
        json={"token": raw_token, "password": "SecurePassword123!"},
    )
    assert response.status_code == 204, response.text

    [event] = events(test_session, action="invite.accepted", actor_label=email)

    assert event.actor_type == "admin"
    assert event.entity_type == "admin"
    assert event.entity_id == event.actor_id


# --- clinics ---------------------------------------------------------------


def test_clinic_edit_records_what_changed(client, setup, staff, test_session) -> None:
    clinic = setup["clinic"]
    old_name = clinic.name

    response = client.patch(
        f"/clinics/{clinic.id}",
        json={"name": "HavenView Eye Care", "city": "Toronto"},
        headers=staff.headers,
    )
    assert response.status_code == 200, response.text

    [event] = events(test_session, action="clinic.updated", entity_id=clinic.id)

    # city did not actually change, so only the name is recorded
    assert event.details["changes"] == {
        "name": {"from": old_name, "to": "HavenView Eye Care"}
    }
    assert event.summary == f"Updated {old_name}: name: {old_name} → HavenView Eye Care"
    assert event.actor_id == staff.record.id


def test_saving_without_changes_records_nothing(
    client, setup, staff, test_session
) -> None:
    clinic = setup["clinic"]

    response = client.patch(
        f"/clinics/{clinic.id}",
        json={"city": clinic.city},
        headers=staff.headers,
    )

    assert response.status_code == 200
    assert events(test_session, entity_type="clinic", entity_id=clinic.id) == []


def test_closing_a_clinic_is_its_own_event(client, setup, owner, test_session) -> None:
    clinic = setup["clinic"]

    response = client.patch(
        f"/clinics/{clinic.id}",
        json={"is_active": False, "phone": "4165550100"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text

    actions = [e.action for e in events(test_session, entity_id=clinic.id)]

    assert actions == ["clinic.closed", "clinic.updated"]


def test_price_change_is_recorded_once(client, setup, owner, test_session) -> None:
    clinic = setup["clinic"]
    path = f"/clinics/{clinic.id}/appointment-price"

    client.patch(path, json={"appointment_price": "110.00"}, headers=owner.headers)
    # the same price again is not a change
    client.patch(path, json={"appointment_price": "110.00"}, headers=owner.headers)

    [event] = events(test_session, action="clinic.price_changed", entity_id=clinic.id)

    assert event.details == {"from": "95.00", "to": "110.00"}
    assert "from $95.00 to $110.00" in event.summary


def test_created_and_deleted_clinics_are_recorded(client, owner, test_session) -> None:
    created = client.post(
        "/clinics",
        json={
            "name": "Third Clinic",
            "address_line1": "3 Test Street",
            "city": "Toronto",
            "province": "ON",
            "postal_code": "M3A 3A3",
        },
        headers=owner.headers,
    )
    assert created.status_code == 201, created.text
    clinic_id = created.json()["id"]

    deleted = client.delete(f"/clinics/{clinic_id}", headers=owner.headers)
    assert deleted.status_code == 204

    added, removed = events(test_session, entity_type="clinic", entity_id=clinic_id)

    assert added.action == "clinic.created"
    # the record outlives the clinic and still says which one it was
    assert removed.action == "clinic.deleted"
    assert removed.summary == "Deleted clinic Third Clinic"


# --- schedules and optometrists --------------------------------------------


def shift_body(setup: dict, day: int = 1) -> dict:
    return {
        "optometrist_id": setup["doctor"].id,
        "clinic_id": setup["clinic"].id,
        "day_of_week": day,
        "start_time": "13:00:00",
        "end_time": "17:00:00",
    }


def test_adding_a_shift_is_recorded(client, setup, staff, test_session) -> None:
    response = client.post("/schedules", json=shift_body(setup), headers=staff.headers)
    assert response.status_code == 201, response.text

    [event] = events(
        test_session, entity_type="schedule", entity_id=response.json()["id"]
    )

    assert event.action == "schedule.created"
    assert event.actor_id == staff.record.id
    assert event.clinic_id == setup["clinic"].id
    assert event.summary == (
        "Added a shift: Shahina Shaikh, Tuesday 1:00 PM–5:00 PM "
        f"at {setup['clinic'].name}"
    )


def test_changing_a_shift_records_before_and_after(
    client, setup, staff, test_session
) -> None:
    shift_id = client.post(
        "/schedules", json=shift_body(setup), headers=staff.headers
    ).json()["id"]

    response = client.patch(
        f"/schedules/{shift_id}",
        json={"end_time": "15:00:00"},
        headers=staff.headers,
    )
    assert response.status_code == 200, response.text

    [event] = events(test_session, action="schedule.updated", entity_id=shift_id)

    assert event.details["changes"] == {
        "end_time": {"from": "17:00:00", "to": "15:00:00"}
    }
    assert "Tuesday 1:00 PM–5:00 PM" in event.summary
    assert event.summary.endswith(f"Tuesday 1:00 PM–3:00 PM at {setup['clinic'].name}")


def test_pausing_a_shift_says_so(client, setup, staff, test_session) -> None:
    shift_id = client.post(
        "/schedules", json=shift_body(setup), headers=staff.headers
    ).json()["id"]

    client.patch(
        f"/schedules/{shift_id}",
        json={"is_active": False},
        headers=staff.headers,
    )

    [event] = events(test_session, action="schedule.updated", entity_id=shift_id)

    assert event.summary.endswith("(paused)")


def test_saving_a_shift_unchanged_records_nothing(
    client, setup, staff, test_session
) -> None:
    shift_id = client.post(
        "/schedules", json=shift_body(setup), headers=staff.headers
    ).json()["id"]

    response = client.patch(
        f"/schedules/{shift_id}",
        json={"start_time": "13:00:00"},
        headers=staff.headers,
    )

    assert response.status_code == 200
    assert events(test_session, action="schedule.updated", entity_id=shift_id) == []


def test_a_refused_shift_records_nothing(client, setup, staff, test_session) -> None:
    # Monday already has a shift at this clinic (see setup)
    response = client.post(
        "/schedules", json=shift_body(setup, day=0), headers=staff.headers
    )

    assert response.status_code == 409
    assert events(test_session, action="schedule.created") == []


def test_removing_a_shift_is_recorded(client, setup, staff, test_session) -> None:
    shift_id = client.post(
        "/schedules", json=shift_body(setup), headers=staff.headers
    ).json()["id"]

    response = client.delete(f"/schedules/{shift_id}", headers=staff.headers)
    assert response.status_code == 204

    removed = events(test_session, entity_type="schedule", entity_id=shift_id)[-1]

    assert removed.action == "schedule.deleted"
    # the record outlives the shift and still describes it
    assert removed.summary.startswith("Removed a shift: Shahina Shaikh, Tuesday")


def test_deactivating_an_optometrist_is_recorded(
    client, setup, owner, test_session
) -> None:
    doctor_id = setup["doctor"].id
    path = f"/optometrists/{doctor_id}"

    client.patch(path, json={"is_active": False}, headers=owner.headers)
    client.patch(path, json={"is_active": True}, headers=owner.headers)

    actions = [
        (e.action, e.summary)
        for e in events(test_session, entity_type="optometrist", entity_id=doctor_id)
    ]

    assert actions == [
        ("optometrist.deactivated", "Deactivated Shahina Shaikh"),
        ("optometrist.activated", "Activated Shahina Shaikh"),
    ]


def test_other_optometrist_edits_are_not_recorded(
    client, setup, owner, test_session
) -> None:
    doctor_id = setup["doctor"].id

    response = client.patch(
        f"/optometrists/{doctor_id}",
        json={"license_number": "OPT-12345"},
        headers=owner.headers,
    )

    assert response.status_code == 200
    assert events(test_session, entity_type="optometrist", entity_id=doctor_id) == []


def test_log_filters_to_schedules(client, setup, staff, owner) -> None:
    client.post("/schedules", json=shift_body(setup), headers=staff.headers)
    book_online(client, setup, slot(setup))

    response = client.get(
        "/admin/audit",
        params={"clinic_id": setup["clinic"].id, "category": "schedule"},
        headers=owner.headers,
    )

    assert [e["action"] for e in response.json()["events"]] == ["schedule.created"]


# --- the log cannot be rewritten -------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET summary = 'rewritten' WHERE id = :id",
        "DELETE FROM audit_events WHERE id = :id",
    ],
)
def test_events_cannot_be_changed_or_deleted(
    client, setup, test_session, statement
) -> None:
    appointment_id = book_online(client, setup, slot(setup))
    [event] = events(test_session, entity_id=appointment_id)

    with (
        pytest.raises(DBAPIError, match="append-only"),
        test_session.begin_nested(),
    ):
        test_session.execute(text(statement), {"id": event.id})

    test_session.expire(event)
    assert event.summary.startswith("Booked")


# --- reading the log -------------------------------------------------------


def test_owner_reads_the_log_newest_first(client, setup, owner) -> None:
    clinic_id = setup["clinic"].id
    first = book_online(client, setup, slot(setup, 9, 0))
    second = book_online(client, setup, slot(setup, 9, 20))

    response = client.get(
        "/admin/audit",
        params={"clinic_id": clinic_id},
        headers=owner.headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert [e["entity_id"] for e in body["events"]] == [second, first]
    assert body["next_before_id"] is None


def test_staff_cannot_read_the_log(client, staff) -> None:
    response = client.get("/admin/audit", headers=staff.headers)

    assert response.status_code == 403


def test_log_filters_by_category(client, setup, owner) -> None:
    clinic_id = setup["clinic"].id
    book_online(client, setup, slot(setup))
    client.patch(
        f"/clinics/{clinic_id}",
        json={"phone": "4165550100"},
        headers=owner.headers,
    )

    response = client.get(
        "/admin/audit",
        params={"clinic_id": clinic_id, "category": "clinic"},
        headers=owner.headers,
    )

    assert [e["action"] for e in response.json()["events"]] == ["clinic.updated"]


def test_log_pages_without_skipping(client, setup, owner) -> None:
    clinic_id = setup["clinic"].id
    booked = [book_online(client, setup, slot(setup, 9, m)) for m in (0, 20, 40)]

    first = client.get(
        "/admin/audit",
        params={"clinic_id": clinic_id, "limit": 2},
        headers=owner.headers,
    ).json()
    second = client.get(
        "/admin/audit",
        params={
            "clinic_id": clinic_id,
            "limit": 2,
            "before_id": first["next_before_id"],
        },
        headers=owner.headers,
    ).json()

    seen = [e["entity_id"] for e in first["events"] + second["events"]]

    assert seen == list(reversed(booked))
    assert second["next_before_id"] is None


def test_unknown_category_is_rejected(client, owner) -> None:
    response = client.get(
        "/admin/audit",
        params={"category": "everything"},
        headers=owner.headers,
    )

    assert response.status_code == 422

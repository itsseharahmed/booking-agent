"""Confirmation and cancellation emails, through every way a booking is
made or cancelled."""

from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.agent.tools.booking import fetch_book_appointment
from optometry.agent.tools.cancellation import fetch_cancel_appointment
from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.appointments import get_redis_client as get_patient_redis
from optometry.api.appointments import router as appointments_router
from optometry.cache.redis_client import get_shared_redis_client
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import (
    create_access_token,
    create_admin_access_token,
    hash_password,
)
from optometry.db.models.admin import ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.notifications.email import (
    EmailDeliveryError,
    EmailMessage,
    get_email_sender,
)

TORONTO = ZoneInfo("America/Toronto")


class RecordingSender:
    """Keeps every message instead of sending it."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class FailingSender:
    """Behaves like Gmail refusing the message."""

    def __init__(self) -> None:
        self.attempts = 0

    def send(self, message: EmailMessage) -> None:
        self.attempts += 1
        raise EmailDeliveryError("Gmail said no")


@pytest.fixture
def mailbox() -> RecordingSender:
    return RecordingSender()


def build_client(app_sender, test_session, test_redis) -> TestClient:
    app = FastAPI()
    app.include_router(appointments_router)
    app.include_router(admin_appointments_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_patient_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = lambda: app_sender

    return TestClient(app)


@pytest.fixture
def client(
    mailbox, test_session, test_redis, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    monkeypatch.setenv("APP_BASE_URL", "https://booking.example.com")

    with build_client(mailbox, test_session, test_redis) as test_client:
        yield test_client


@pytest.fixture
def setup(test_session: Session) -> dict:
    clinic = Clinic(
        name=f"HavenView Optics {uuid4().hex[:6]}",
        address_line1="1 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        phone="416-555-0100",
        timezone="America/Toronto",
        appointment_price=Decimal("95.00"),
        is_active=True,
    )
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Eye Exam {uuid4().hex[:6]}")
    patient = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        is_active=True,
    )
    walk_in = Patient(
        first_name="Walk",
        last_name="In",
        phone="4165550199",
        is_active=True,
    )
    test_session.add_all([clinic, doctor, service, patient, walk_in])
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

    staff = Admin(
        email=f"staff-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=ADMIN_ROLE_STAFF,
        is_active=True,
    )
    test_session.add(staff)
    test_session.flush()
    test_session.add(AdminClinic(admin_id=staff.id, clinic_id=clinic.id))
    test_session.flush()

    return {
        "clinic": clinic,
        "doctor": doctor,
        "service": service,
        "patient": patient,
        "walk_in": walk_in,
        "staff": staff,
        "date": target,
    }


def slot(setup: dict, minute: int = 0) -> datetime:
    return datetime.combine(setup["date"], time(9, minute), tzinfo=TORONTO)


def body(setup: dict, at: datetime) -> dict:
    return {
        "clinic_id": setup["clinic"].id,
        "optometrist_id": setup["doctor"].id,
        "service_id": setup["service"].id,
        "start_at": at.isoformat(),
    }


def patient_headers(patient: Patient) -> dict[str, str]:
    token = create_access_token(patient_id=patient.id, secret_key=get_jwt_secret_key())

    return {"Authorization": f"Bearer {token}"}


def staff_headers(admin: Admin) -> dict[str, str]:
    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=get_jwt_secret_key(),
    )

    return {"Authorization": f"Bearer {token}"}


def book_online(client: TestClient, setup: dict, at: datetime) -> int:
    response = client.post(
        "/appointments",
        json=body(setup, at),
        headers=patient_headers(setup["patient"]),
    )
    assert response.status_code == 201, response.text

    return response.json()["id"]


def front_desk_book(client: TestClient, setup: dict, patient: Patient):
    return client.post(
        "/admin/appointments",
        json={**body(setup, slot(setup)), "patient_id": patient.id},
        headers=staff_headers(setup["staff"]),
    )


# --- online ----------------------------------------------------------------


def test_online_booking_emails_a_confirmation(client, setup, mailbox) -> None:
    book_online(client, setup, slot(setup))

    [message] = mailbox.sent

    assert message.to == setup["patient"].email
    assert message.subject.startswith("Appointment confirmed:")
    assert "at 9:00 AM" in message.subject
    assert "Shahina Shaikh" in message.body
    assert setup["clinic"].name in message.body
    assert "https://booking.example.com/appointments" in message.body


def test_a_refused_booking_emails_nothing(client, setup, mailbox) -> None:
    # 11:00 is outside the doctor's 9-10 shift
    response = client.post(
        "/appointments",
        json=body(setup, datetime.combine(setup["date"], time(11), tzinfo=TORONTO)),
        headers=patient_headers(setup["patient"]),
    )

    assert response.status_code == 422
    assert mailbox.sent == []


def test_patient_cancellation_emails_a_notice(client, setup, mailbox) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    response = client.post(
        f"/appointments/{appointment_id}/cancel",
        headers=patient_headers(setup["patient"]),
    )
    assert response.status_code == 200, response.text

    _confirmation, cancellation = mailbox.sent

    assert cancellation.subject.startswith("Appointment cancelled:")
    assert cancellation.to == setup["patient"].email


def test_a_failed_email_never_undoes_the_booking(
    setup, test_session, test_redis, monkeypatch
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")
    failing = FailingSender()

    with build_client(failing, test_session, test_redis) as failing_client:
        appointment_id = book_online(failing_client, setup, slot(setup))

    assert failing.attempts == 1
    assert test_session.get(Appointment, appointment_id).status == "booked"


# --- front desk ------------------------------------------------------------


def test_front_desk_booking_says_the_patient_was_emailed(
    client, setup, mailbox
) -> None:
    response = front_desk_book(client, setup, setup["patient"])

    assert response.status_code == 201, response.text
    assert response.json()["email_status"] == "sent"
    assert mailbox.sent[0].to == setup["patient"].email


def test_front_desk_booking_for_a_walk_in_without_email(client, setup, mailbox) -> None:
    response = front_desk_book(client, setup, setup["walk_in"])

    assert response.status_code == 201, response.text
    assert response.json()["email_status"] == "no_email"
    assert mailbox.sent == []


def test_walk_ins_with_an_email_are_not_told_to_sign_in(
    client, setup, mailbox, test_session
) -> None:
    walk_in = setup["walk_in"]
    walk_in.email = f"walkin-{uuid4().hex}@example.com"
    test_session.flush()

    front_desk_book(client, setup, walk_in)

    [message] = mailbox.sent

    assert "sign in" not in message.body
    assert "call the clinic at 416-555-0100" in message.body


def test_front_desk_is_told_when_the_email_failed(
    setup, test_session, test_redis, monkeypatch
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")

    with build_client(FailingSender(), test_session, test_redis) as failing_client:
        response = front_desk_book(failing_client, setup, setup["patient"])

    # still booked; the front desk just needs to tell the patient itself
    assert response.status_code == 201, response.text
    assert response.json()["email_status"] == "failed"
    assert response.json()["status"] == "booked"


def test_staff_cancellation_emails_the_patient(client, setup, mailbox) -> None:
    appointment_id = book_online(client, setup, slot(setup))

    response = client.post(
        f"/admin/appointments/{appointment_id}/cancel",
        headers=staff_headers(setup["staff"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["email_status"] == "sent"
    assert response.json()["status"] == "cancelled"
    assert mailbox.sent[-1].subject.startswith("Appointment cancelled:")


# --- the assistant ---------------------------------------------------------


def test_assistant_booking_and_cancellation_email_the_patient(
    setup, test_session, mailbox
) -> None:
    booked = fetch_book_appointment(
        db=test_session,
        patient_id=setup["patient"].id,
        clinic_id=setup["clinic"].id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        start_at=slot(setup),
        now=datetime.now(UTC),
        email_sender=mailbox,
    )
    assert booked["email_status"] == "sent", booked

    cancelled = fetch_cancel_appointment(
        db=test_session,
        patient_id=setup["patient"].id,
        appointment_id=booked["appointment_id"],
        now=datetime.now(UTC),
        email_sender=mailbox,
    )
    assert cancelled["email_status"] == "sent", cancelled

    subjects = [message.subject for message in mailbox.sent]

    assert subjects[0].startswith("Appointment confirmed:")
    assert subjects[1].startswith("Appointment cancelled:")


def test_assistant_without_a_sender_uses_the_configured_one(
    setup, test_session, caplog
) -> None:
    # tests run with EMAIL_PROVIDER=log, so "configured" means the log
    booked = fetch_book_appointment(
        db=test_session,
        patient_id=setup["patient"].id,
        clinic_id=setup["clinic"].id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        start_at=slot(setup),
        now=datetime.now(UTC),
    )

    assert booked["email_status"] == "sent"
    assert "Appointment confirmed:" in caplog.text

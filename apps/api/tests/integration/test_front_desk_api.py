"""Phone and walk-in bookings: patients with no login, booked by staff."""

from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.admin_patients import router as admin_patients_router
from optometry.api.auth import router as auth_router
from optometry.api.availability import get_redis_client as get_availability_redis
from optometry.api.availability import router as availability_router
from optometry.auth.rate_limit import get_auth_redis
from optometry.cache.redis_client import get_shared_redis_client
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import create_admin_access_token, hash_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.notifications.email import get_email_sender
from tests.support import RecordingEmailSender

TORONTO = ZoneInfo("America/Toronto")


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
    app.include_router(admin_patients_router)
    app.include_router(admin_appointments_router)
    app.include_router(availability_router)
    app.include_router(auth_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_availability_redis] = lambda: test_redis
    app.dependency_overrides[get_auth_redis] = lambda: test_redis
    app.dependency_overrides[get_email_sender] = lambda: mailbox

    with TestClient(app) as test_client:
        yield test_client


def make_admin(db: Session, role: str, clinic_ids: list[int]) -> dict[str, str]:
    admin = Admin(
        email=f"{role}-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=role,
        is_active=True,
    )
    db.add(admin)
    db.flush()

    db.add_all(
        AdminClinic(admin_id=admin.id, clinic_id=clinic_id) for clinic_id in clinic_ids
    )
    db.flush()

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
        appointment_price=Decimal("95.00"),
        is_active=True,
    )
    db.add(clinic)
    db.flush()

    return clinic


@pytest.fixture
def setup(test_session: Session) -> dict:
    """Two clinics; one doctor with Monday 09:00-10:00 shifts at the first."""
    own = make_clinic(test_session, "HavenView Optics")
    other = make_clinic(test_session, "Lawrence Optical")
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Front Desk Exam {uuid4().hex[:6]}")
    test_session.add_all([doctor, service])
    test_session.flush()

    for clinic in (own, other):
        test_session.add(
            OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id)
        )
    test_session.flush()

    test_session.add(
        WorkingSchedule(
            clinic_id=own.id,
            optometrist_id=doctor.id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(10, 0),
            is_active=True,
        )
    )
    test_session.flush()

    # a Monday at least three weeks out, so the slot is always in the future
    target = datetime.now(UTC).date() + timedelta(days=21)
    target += timedelta(days=(0 - target.weekday()) % 7)

    return {
        "own": own,
        "other": other,
        "doctor": doctor,
        "service": service,
        "date": target,
        "start": datetime.combine(target, time(9, 0), tzinfo=TORONTO),
    }


@pytest.fixture
def staff(test_session: Session, setup: dict) -> dict[str, str]:
    """Manages HavenView only."""
    return make_admin(test_session, ADMIN_ROLE_STAFF, [setup["own"].id])


@pytest.fixture
def owner(test_session: Session) -> dict[str, str]:
    return make_admin(test_session, ADMIN_ROLE_OWNER, [])


def create_walk_in(client: TestClient, headers: dict[str, str], **fields):
    body = {"first_name": "Amina", "last_name": "Khan", "phone": "416-555-0100"}
    body.update(fields)

    return client.post("/admin/patients", json=body, headers=headers)


def book(client: TestClient, headers, setup: dict, patient_id: int, **overrides):
    body = {
        "patient_id": patient_id,
        "clinic_id": setup["own"].id,
        "optometrist_id": setup["doctor"].id,
        "service_id": setup["service"].id,
        "start_at": setup["start"].isoformat(),
    }
    body.update(overrides)

    return client.post("/admin/appointments", json=body, headers=headers)


# --- creating patients -----------------------------------------------------


def test_creates_patient_without_login_and_normalizes_phone(
    client, staff, test_session
) -> None:
    response = create_walk_in(client, staff, phone="+1 (416) 555-0100")

    assert response.status_code == 201
    body = response.json()
    assert body["phone"] == "4165550100"
    assert body["email"] is None
    assert body["has_account"] is False

    patient = test_session.get(Patient, body["id"])
    assert patient.password_hash is None


def test_rejects_a_phone_that_is_not_ten_digits(client, staff) -> None:
    response = create_walk_in(client, staff, phone="555-0100")

    assert response.status_code == 422


def test_requires_a_phone(client, staff) -> None:
    response = client.post(
        "/admin/patients",
        json={"first_name": "Amina", "last_name": "Khan"},
        headers=staff,
    )

    assert response.status_code == 422


def test_refuses_a_second_patient_with_the_same_email(
    client, staff, test_session
) -> None:
    test_session.add(
        Patient(
            first_name="Existing",
            last_name="Patient",
            email="taken@example.com",
            password_hash=hash_password("SecurePassword123!"),
        )
    )
    test_session.flush()

    response = create_walk_in(client, staff, email="Taken@Example.com")

    assert response.status_code == 409


def test_creating_patients_requires_an_admin(client) -> None:
    response = client.post(
        "/admin/patients",
        json={"first_name": "A", "last_name": "B", "phone": "4165550100"},
    )

    assert response.status_code == 401


def test_database_refuses_a_patient_with_no_way_to_reach_them(
    test_session,
) -> None:
    test_session.add(Patient(first_name="No", last_name="Contact"))

    with pytest.raises(IntegrityError):
        test_session.flush()

    test_session.rollback()


# --- searching -------------------------------------------------------------


def test_finds_by_part_of_a_number_typed_with_punctuation(client, staff) -> None:
    created = create_walk_in(client, staff, phone="647-555-0199").json()

    response = client.get("/admin/patients", params={"q": "555-01"}, headers=staff)

    assert response.status_code == 200
    assert created["id"] in [patient["id"] for patient in response.json()]


def test_finds_by_first_last_or_full_name(client, staff) -> None:
    # letters only, so the surname is unique without looking like a number
    surname = "Zz" + uuid4().hex[:6].translate(
        str.maketrans("0123456789", "ghijklmnop")
    )
    created = create_walk_in(client, staff, last_name=surname).json()

    for query in (surname.lower(), "amina", f"Amina {surname}"):
        response = client.get("/admin/patients", params={"q": query}, headers=staff)

        assert created["id"] in [patient["id"] for patient in response.json()], query


def test_shared_number_returns_every_family_member(client, staff) -> None:
    number = "905-555-0123"
    parent = create_walk_in(client, staff, first_name="Parent", phone=number)
    child = create_walk_in(client, staff, first_name="Child", phone=number)

    response = client.get("/admin/patients", params={"q": number}, headers=staff)

    ids = [patient["id"] for patient in response.json()]
    assert parent.json()["id"] in ids
    assert child.json()["id"] in ids


def test_a_name_or_email_with_digits_is_not_a_phone_search(client, staff) -> None:
    created = create_walk_in(client, staff, email="amina2024@example.com").json()

    response = client.get("/admin/patients", params={"q": "amina2024"}, headers=staff)

    assert created["id"] in [patient["id"] for patient in response.json()]


def test_a_typed_wildcard_matches_only_itself(client, staff) -> None:
    create_walk_in(client, staff)

    response = client.get("/admin/patients", params={"q": "%%"}, headers=staff)

    assert response.status_code == 200
    assert response.json() == []


def test_search_skips_deactivated_patients(client, staff, test_session) -> None:
    created = create_walk_in(client, staff, last_name="Inactiveperson").json()
    test_session.get(Patient, created["id"]).is_active = False
    test_session.flush()

    response = client.get(
        "/admin/patients", params={"q": "inactiveperson"}, headers=staff
    )

    assert response.json() == []


def test_search_needs_at_least_two_characters(client, staff) -> None:
    response = client.get("/admin/patients", params={"q": "a"}, headers=staff)

    assert response.status_code == 422


# --- booking ---------------------------------------------------------------


def test_staff_books_at_own_clinic_and_is_recorded(
    client, staff, setup, test_session
) -> None:
    patient = create_walk_in(client, staff).json()

    response = book(client, staff, setup, patient["id"])

    assert response.status_code == 201
    appointment = test_session.get(Appointment, response.json()["id"])
    assert appointment.patient_id == patient["id"]
    assert appointment.booked_by_admin_id is not None
    assert appointment.appointment_price == Decimal("95.00")


def test_staff_booking_removes_the_slot_for_everyone(client, staff, setup) -> None:
    patient = create_walk_in(client, staff).json()
    book(client, staff, setup, patient["id"])

    response = client.get(
        "/availability",
        params={
            "clinic_id": setup["own"].id,
            "optometrist_id": setup["doctor"].id,
            "service_id": setup["service"].id,
            "appointment_date": setup["date"].isoformat(),
        },
    )

    starts = [
        datetime.fromisoformat(slot["start"]) for slot in response.json()["slots"]
    ]
    assert setup["start"] not in starts


def test_staff_cannot_book_at_another_clinic(client, staff, setup) -> None:
    patient = create_walk_in(client, staff).json()

    response = book(client, staff, setup, patient["id"], clinic_id=setup["other"].id)

    assert response.status_code == 403


def test_owner_books_at_any_clinic(client, owner, setup) -> None:
    patient = create_walk_in(client, owner).json()

    response = book(client, owner, setup, patient["id"])

    assert response.status_code == 201


def test_the_same_slot_cannot_be_booked_twice(client, staff, setup) -> None:
    first = create_walk_in(client, staff).json()
    second = create_walk_in(client, staff, first_name="Second").json()

    assert book(client, staff, setup, first["id"]).status_code == 201
    assert book(client, staff, setup, second["id"]).status_code == 409


def test_booking_outside_the_doctors_hours_is_refused(client, staff, setup) -> None:
    patient = create_walk_in(client, staff).json()
    late = setup["start"].replace(hour=15)

    response = book(client, staff, setup, patient["id"], start_at=late.isoformat())

    assert response.status_code == 422


def test_booking_an_unknown_patient_is_not_found(client, staff, setup) -> None:
    response = book(client, staff, setup, 999_999_999)

    assert response.status_code == 404


# --- the patient's own account ---------------------------------------------


def test_a_patient_with_no_password_cannot_sign_in(client, staff) -> None:
    create_walk_in(client, staff, email="walkin@example.com")

    response = client.post(
        "/auth/login",
        json={"email": "walkin@example.com", "password": "AnyPassword123!"},
    )

    # refused cleanly, not a server error from checking an empty hash
    assert response.status_code == 401


def test_a_phone_patient_claims_their_record_by_resetting_the_password(
    client, staff, setup, mailbox, test_session
) -> None:
    patient = create_walk_in(client, staff, email="claim@example.com").json()
    booking = book(client, staff, setup, patient["id"]).json()

    client.post("/auth/password-reset", json={"email": "claim@example.com"})
    body = mailbox.sent[-1].body
    token = body.split("token=")[1].split()[0]

    confirmed = client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "password": "ClaimedPassword123!"},
    )
    assert confirmed.status_code == 204

    login = client.post(
        "/auth/login",
        json={"email": "claim@example.com", "password": "ClaimedPassword123!"},
    )
    assert login.status_code == 200

    # the booking made by phone is now in their own history
    claimed = test_session.scalar(
        select(Appointment).where(Appointment.id == booking["id"])
    )
    assert claimed.patient_id == patient["id"]

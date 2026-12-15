"""The API behind the booking page, which books without the assistant.

Two pieces: the all-clinic search, and the price check on a patient
booking, so a patient is never charged a price they were not shown.
"""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.appointments import get_redis_client as get_appointments_redis
from optometry.api.appointments import router as appointments_router
from optometry.api.availability import get_redis_client as get_availability_redis
from optometry.api.availability import router as availability_router
from optometry.core.security import create_access_token, hash_password
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db

TORONTO = ZoneInfo("America/Toronto")
SECRET = "test-only-secret-not-for-production"

# a Monday morning well in the future, before any shift starts
MONDAY = date(2030, 1, 7)
NOW = datetime.combine(MONDAY, time(8, 0), tzinfo=TORONTO)


def make_clinic(db: Session, name: str) -> Clinic:
    clinic = Clinic(
        name=f"{name} {uuid4().hex[:6]}",
        address_line1="1 Main Street",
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


# HavenView on Mondays and Lawrence on Tuesdays, both with Dr. Shaikh
@pytest.fixture
def practice(test_session: Session) -> dict:
    havenview = make_clinic(test_session, "HavenView Optics")
    lawrence = make_clinic(test_session, "Lawrence Optical")
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Comprehensive Eye Exam {uuid4().hex[:6]}")
    test_session.add_all([doctor, service])
    test_session.flush()

    for clinic, weekday in ((havenview, 0), (lawrence, 1)):
        test_session.add(
            OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id)
        )
        test_session.flush()
        test_session.add(
            WorkingSchedule(
                clinic_id=clinic.id,
                optometrist_id=doctor.id,
                day_of_week=weekday,
                start_time=time(9, 0),
                end_time=time(12, 0),
                is_active=True,
            )
        )
        test_session.flush()

    return {
        "havenview": havenview,
        "lawrence": lawrence,
        "doctor": doctor,
        "service": service,
    }


@pytest.fixture
def patient(test_session: Session) -> Patient:
    record = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com",
        password_hash=hash_password("secure-test-password-123"),
    )
    test_session.add(record)
    test_session.flush()

    return record


@pytest.fixture
def client(
    test_session: Session,
    test_redis,
    patient: Patient,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", SECRET)
    # the search reads the clock through this function
    monkeypatch.setattr("optometry.api.availability.get_current_time", lambda: NOW)

    app = FastAPI()
    app.include_router(appointments_router)
    app.include_router(availability_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_appointments_redis] = lambda: test_redis
    app.dependency_overrides[get_availability_redis] = lambda: test_redis

    token = create_access_token(patient_id=patient.id, secret_key=SECRET)

    with TestClient(app) as test_client:
        test_client.headers.update({"Authorization": f"Bearer {token}"})
        yield test_client


def ours(data: dict, practice: dict) -> list[dict]:
    ids = {practice["havenview"].id, practice["lawrence"].id}

    return [option for option in data["options"] if option["clinic_id"] in ids]


# --- search ---------------------------------------------------------------


def test_the_search_covers_every_clinic(client: TestClient, practice: dict) -> None:
    response = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id},
    )

    assert response.status_code == 200
    data = response.json()

    assert [
        (option["clinic_name"], option["appointment_date"], option["weekday"])
        for option in ours(data, practice)
    ] == [
        (practice["havenview"].name, "2030-01-07", "Monday"),
        (practice["lawrence"].name, "2030-01-08", "Tuesday"),
    ]
    assert data["service_name"] == practice["service"].name
    assert practice["lawrence"].name in data["clinics_searched"]


def test_the_search_starts_today_by_default(client: TestClient, practice: dict) -> None:
    data = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id},
    ).json()

    assert data["from_date"] == "2030-01-07"
    assert data["to_date"] == "2030-01-13"


def test_the_search_moves_to_a_later_week(client: TestClient, practice: dict) -> None:
    data = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id, "start_date": "2030-01-14"},
    ).json()

    assert {option["appointment_date"] for option in ours(data, practice)} == {
        "2030-01-14",
        "2030-01-15",
    }


def test_the_search_can_be_limited_to_one_clinic(
    client: TestClient, practice: dict
) -> None:
    data = client.get(
        "/availability/search",
        params={
            "service_id": practice["service"].id,
            "clinic_id": practice["lawrence"].id,
        },
    ).json()

    assert {option["clinic_id"] for option in data["options"]} == {
        practice["lawrence"].id
    }


def test_the_search_sends_nothing_meant_for_the_model(
    client: TestClient, practice: dict
) -> None:
    data = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id},
    ).json()

    assert "next_step" not in data


def test_an_unknown_service_is_not_found(client: TestClient) -> None:
    response = client.get("/availability/search", params={"service_id": 999999})

    assert response.status_code == 404
    assert response.json()["detail"] == "Service not found"


@pytest.mark.parametrize("days", [0, 15])
def test_the_search_length_is_bounded(
    client: TestClient, practice: dict, days: int
) -> None:
    response = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id, "days": days},
    )

    assert response.status_code == 422


def test_the_search_needs_a_signed_in_patient(
    client: TestClient, practice: dict
) -> None:
    del client.headers["Authorization"]

    response = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id},
    )

    assert response.status_code == 401


# --- booking with the price the patient saw --------------------------------


def booking(practice: dict, **extra) -> dict:
    start = datetime.combine(MONDAY, time(9, 0), tzinfo=TORONTO)

    return {
        "clinic_id": practice["havenview"].id,
        "optometrist_id": practice["doctor"].id,
        "service_id": practice["service"].id,
        "start_at": start.isoformat(),
        **extra,
    }


def test_a_booking_at_the_price_shown_goes_through(
    client: TestClient, practice: dict, test_session: Session
) -> None:
    response = client.post(
        "/appointments",
        json=booking(practice, expected_price="95.00"),
    )

    assert response.status_code == 201
    assert response.json()["appointment_price"] == "95.00"


def test_a_changed_price_stops_the_booking(
    client: TestClient, practice: dict, test_session: Session
) -> None:
    response = client.post(
        "/appointments",
        json=booking(practice, expected_price="80.00"),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Appointment price changed. New confirmation required."
    )

    # nothing was booked
    assert (
        test_session.scalar(
            select(Appointment).where(Appointment.clinic_id == practice["havenview"].id)
        )
        is None
    )


def test_a_booking_without_a_price_still_works(
    client: TestClient, practice: dict
) -> None:
    response = client.post("/appointments", json=booking(practice))

    assert response.status_code == 201


def test_a_negative_price_is_rejected(client: TestClient, practice: dict) -> None:
    response = client.post(
        "/appointments",
        json=booking(practice, expected_price="-1.00"),
    )

    assert response.status_code == 422


# --- appointments carry names, never only ids --------------------------------


def book_monday(test_session: Session, practice: dict, patient: Patient) -> Appointment:
    start = datetime.combine(MONDAY, time(9, 0), tzinfo=TORONTO)

    appointment = Appointment(
        clinic_id=practice["havenview"].id,
        optometrist_id=practice["doctor"].id,
        service_id=practice["service"].id,
        patient_id=patient.id,
        start_at=start,
        end_at=start + timedelta(minutes=20),
        appointment_price=Decimal("95.00"),
        status="booked",
    )
    test_session.add(appointment)
    test_session.flush()

    return appointment


def test_my_appointments_name_the_clinic_doctor_and_service(
    client: TestClient,
    practice: dict,
    patient: Patient,
    test_session: Session,
) -> None:
    book_monday(test_session, practice, patient)

    [appointment] = client.get("/appointments").json()

    assert appointment["clinic_name"] == practice["havenview"].name
    assert appointment["optometrist_name"] == "Shahina Shaikh"
    assert appointment["service_name"] == practice["service"].name


def test_one_appointment_is_named_too(
    client: TestClient,
    practice: dict,
    patient: Patient,
    test_session: Session,
) -> None:
    appointment = book_monday(test_session, practice, patient)

    data = client.get(f"/appointments/{appointment.id}").json()

    assert data["clinic_name"] == practice["havenview"].name
    assert data["optometrist_name"] == "Shahina Shaikh"
    assert data["service_name"] == practice["service"].name


def test_a_deleted_clinic_keeps_its_name_on_past_visits(
    client: TestClient,
    practice: dict,
    patient: Patient,
    test_session: Session,
) -> None:
    book_monday(test_session, practice, patient)

    # what deleting a clinic with history does: hide it, keep the row
    practice["havenview"].deleted_at = datetime.now(TORONTO)
    practice["havenview"].is_active = False
    practice["doctor"].deleted_at = datetime.now(TORONTO)
    test_session.flush()

    [appointment] = client.get("/appointments").json()

    assert appointment["clinic_name"] == practice["havenview"].name
    assert appointment["optometrist_name"] == "Shahina Shaikh"


def test_no_appointments_is_an_empty_list(client: TestClient) -> None:
    assert client.get("/appointments").json() == []


# --- the search is rate limited per patient --------------------------------


def test_too_many_searches_are_refused(
    client: TestClient,
    practice: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("optometry.api.availability.SEARCH_RATE_LIMIT", 2)
    params = {"service_id": practice["service"].id}

    assert client.get("/availability/search", params=params).status_code == 200
    assert client.get("/availability/search", params=params).status_code == 200

    refused = client.get("/availability/search", params=params)

    assert refused.status_code == 429
    assert int(refused.headers["Retry-After"]) > 0


def test_the_limit_is_per_patient(
    client: TestClient,
    practice: dict,
    test_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("optometry.api.availability.SEARCH_RATE_LIMIT", 1)
    params = {"service_id": practice["service"].id}

    assert client.get("/availability/search", params=params).status_code == 200
    assert client.get("/availability/search", params=params).status_code == 429

    other = Patient(
        first_name="Omar",
        last_name="Ali",
        email=f"omar-{uuid4().hex}@example.com",
        password_hash=hash_password("secure-test-password-123"),
    )
    test_session.add(other)
    test_session.flush()

    token = create_access_token(patient_id=other.id, secret_key=SECRET)
    response = client.get(
        "/availability/search",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200


def test_searching_still_works_when_the_limiter_is_down(
    client: TestClient,
    practice: dict,
) -> None:
    # nothing listens on port 1, so every Redis call fails
    unreachable = Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.1)
    client.app.dependency_overrides[get_availability_redis] = lambda: unreachable

    response = client.get(
        "/availability/search",
        params={"service_id": practice["service"].id},
    )

    assert response.status_code == 200
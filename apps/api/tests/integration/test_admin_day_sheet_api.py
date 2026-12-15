"""The admin appointments list and staff cancellations."""

from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.api.admin_appointments import router as admin_appointments_router
from optometry.api.availability import get_redis_client as get_availability_redis
from optometry.api.availability import router as availability_router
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

TORONTO = ZoneInfo("America/Toronto")


@pytest.fixture
def client(
    test_session: Session,
    test_redis,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-not-for-production")

    app = FastAPI()
    app.include_router(admin_appointments_router)
    app.include_router(availability_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_availability_redis] = lambda: test_redis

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
    own = make_clinic(test_session, "HavenView Optics")
    other = make_clinic(test_session, "Lawrence Optical")
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Day Sheet Exam {uuid4().hex[:6]}")
    walk_in = Patient(first_name="Amina", last_name="Khan", phone="4165550100")
    online = Patient(
        first_name="Online",
        last_name="Patient",
        email=f"online-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
    )
    test_session.add_all([doctor, service, walk_in, online])
    test_session.flush()

    for clinic in (own, other):
        test_session.add(
            OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id)
        )
    test_session.flush()

    # a Monday at least three weeks out, so nothing has started yet
    target = datetime.now(UTC).date() + timedelta(days=21)
    target += timedelta(days=(0 - target.weekday()) % 7)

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

    return {
        "own": own,
        "other": other,
        "doctor": doctor,
        "service": service,
        "walk_in": walk_in,
        "online": online,
        "date": target,
    }


def add_appointment(
    db: Session,
    setup: dict,
    *,
    at: datetime,
    patient: Patient,
    clinic: Clinic | None = None,
    booked_by_admin_id: int | None = None,
    status: str = "booked",
) -> Appointment:
    appointment = Appointment(
        clinic_id=(clinic or setup["own"]).id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        start_at=at,
        end_at=at + timedelta(minutes=20),
        status=status,
        cancelled_at=datetime.now(UTC) if status == "cancelled" else None,
        appointment_price=Decimal("95.00"),
        patient_id=patient.id,
        booked_by_admin_id=booked_by_admin_id,
    )
    db.add(appointment)
    db.flush()

    return appointment


def toronto(setup: dict, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(setup["date"], time(hour, minute), tzinfo=TORONTO)


@pytest.fixture
def staff(test_session: Session, setup: dict) -> dict[str, str]:
    """Manages HavenView only."""
    return make_admin(test_session, ADMIN_ROLE_STAFF, [setup["own"].id])


@pytest.fixture
def owner(test_session: Session) -> dict[str, str]:
    return make_admin(test_session, ADMIN_ROLE_OWNER, [])


def day_sheet(client: TestClient, headers, setup: dict, clinic=None, **params):
    return client.get(
        "/admin/appointments",
        params={
            "clinic_id": (clinic or setup["own"]).id,
            "date": setup["date"].isoformat(),
            **params,
        },
        headers=headers,
    )


# --- the day sheet ---------------------------------------------------------


def test_lists_the_days_appointments_earliest_first(
    client, staff, setup, test_session
) -> None:
    booker = Admin(
        email=f"booker-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=ADMIN_ROLE_STAFF,
    )
    test_session.add(booker)
    test_session.flush()

    add_appointment(
        test_session, setup, at=toronto(setup, 9, 20), patient=setup["online"]
    )
    add_appointment(
        test_session,
        setup,
        at=toronto(setup, 9, 0),
        patient=setup["walk_in"],
        booked_by_admin_id=booker.id,
    )

    response = day_sheet(client, staff, setup)

    assert response.status_code == 200
    body = response.json()
    assert body["clinic_name"] == "HavenView Optics"

    first, second = body["appointments"]
    assert first["patient"]["last_name"] == "Khan"
    assert first["patient"]["phone"] == "4165550100"
    assert first["booked_by_staff"] is True
    assert first["optometrist_name"] == "Shahina Shaikh"
    assert second["patient"]["first_name"] == "Online"
    assert second["booked_by_staff"] is False


def test_a_late_evening_appointment_stays_on_its_toronto_day(
    client, staff, setup, test_session
) -> None:
    # 23:40 in Toronto is already the next day in UTC
    late = add_appointment(
        test_session, setup, at=toronto(setup, 23, 40), patient=setup["walk_in"]
    )

    today = day_sheet(client, staff, setup).json()["appointments"]
    tomorrow = client.get(
        "/admin/appointments",
        params={
            "clinic_id": setup["own"].id,
            "date": (setup["date"] + timedelta(days=1)).isoformat(),
        },
        headers=staff,
    ).json()["appointments"]

    assert late.id in [entry["id"] for entry in today]
    assert late.id not in [entry["id"] for entry in tomorrow]


def test_shows_only_the_requested_clinic(client, owner, setup, test_session) -> None:
    add_appointment(
        test_session, setup, at=toronto(setup, 9, 0), patient=setup["online"]
    )
    # a different time: the same doctor cannot be in two places at once
    elsewhere = add_appointment(
        test_session,
        setup,
        at=toronto(setup, 9, 20),
        patient=setup["walk_in"],
        clinic=setup["other"],
    )

    ids = [
        entry["id"] for entry in day_sheet(client, owner, setup).json()["appointments"]
    ]

    assert elsewhere.id not in ids


def test_cancelled_appointments_can_be_hidden(
    client, staff, setup, test_session
) -> None:
    cancelled = add_appointment(
        test_session,
        setup,
        at=toronto(setup, 9, 0),
        patient=setup["online"],
        status="cancelled",
    )

    shown = day_sheet(client, staff, setup).json()["appointments"]
    hidden = day_sheet(client, staff, setup, include_cancelled="false").json()[
        "appointments"
    ]

    assert cancelled.id in [entry["id"] for entry in shown]
    assert cancelled.id not in [entry["id"] for entry in hidden]


def test_staff_cannot_see_another_clinics_day(client, staff, setup) -> None:
    response = day_sheet(client, staff, setup, clinic=setup["other"])

    assert response.status_code == 403


def test_the_day_sheet_requires_an_admin(client, setup) -> None:
    response = client.get(
        "/admin/appointments",
        params={"clinic_id": setup["own"].id, "date": setup["date"].isoformat()},
    )

    assert response.status_code == 401


# --- cancelling ------------------------------------------------------------


def test_staff_cancels_at_own_clinic_and_the_slot_reopens(
    client, staff, setup, test_session
) -> None:
    appointment = add_appointment(
        test_session, setup, at=toronto(setup, 9, 0), patient=setup["online"]
    )

    response = client.post(
        f"/admin/appointments/{appointment.id}/cancel", headers=staff
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    slots = client.get(
        "/availability",
        params={
            "clinic_id": setup["own"].id,
            "optometrist_id": setup["doctor"].id,
            "service_id": setup["service"].id,
            "appointment_date": setup["date"].isoformat(),
        },
    ).json()["slots"]
    starts = [datetime.fromisoformat(slot["start"]) for slot in slots]
    assert toronto(setup, 9, 0) in starts


def test_staff_cannot_cancel_at_another_clinic(
    client, staff, setup, test_session
) -> None:
    appointment = add_appointment(
        test_session,
        setup,
        at=toronto(setup, 9, 0),
        patient=setup["online"],
        clinic=setup["other"],
    )

    response = client.post(
        f"/admin/appointments/{appointment.id}/cancel", headers=staff
    )

    assert response.status_code == 403
    test_session.refresh(appointment)
    assert appointment.status == "booked"


def test_cancelling_twice_is_a_conflict(client, staff, setup, test_session) -> None:
    appointment = add_appointment(
        test_session, setup, at=toronto(setup, 9, 0), patient=setup["online"]
    )
    path = f"/admin/appointments/{appointment.id}/cancel"

    assert client.post(path, headers=staff).status_code == 200
    assert client.post(path, headers=staff).status_code == 409


def test_an_appointment_that_has_started_cannot_be_cancelled(
    client, staff, setup, test_session
) -> None:
    past = datetime.now(UTC).replace(microsecond=0) - timedelta(days=1)
    appointment = add_appointment(test_session, setup, at=past, patient=setup["online"])

    response = client.post(
        f"/admin/appointments/{appointment.id}/cancel", headers=staff
    )

    assert response.status_code == 409


def test_cancelling_an_unknown_appointment_is_not_found(client, staff) -> None:
    response = client.post("/admin/appointments/999999999/cancel", headers=staff)

    assert response.status_code == 404

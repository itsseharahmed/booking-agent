"""The all-clinic appointment search.

The assistant used to check one clinic at a time and offered only the
first one. This search covers every bookable clinic and optometrist in
one call, so these tests pin down which clinics it includes and leaves
out.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from optometry.agent.tools.appointment_search import (
    MAX_SEARCH_DAYS,
    fetch_available_appointments,
    find_available_appointments,
)
from optometry.core.appointments import APPOINTMENT_DURATION_MINUTES
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule

TORONTO = ZoneInfo("America/Toronto")

# a Monday morning well in the future, before any shift starts
MONDAY = date(2030, 1, 7)
NOW = datetime.combine(MONDAY, time(8, 0), tzinfo=TORONTO)

# three hours of appointments
OPENINGS_PER_SHIFT = 180 // APPOINTMENT_DURATION_MINUTES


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


def shift(db: Session, clinic: Clinic, doctor: Optometrist, weekday: int) -> None:
    db.add(
        WorkingSchedule(
            clinic_id=clinic.id,
            optometrist_id=doctor.id,
            day_of_week=weekday,
            start_time=time(9, 0),
            end_time=time(12, 0),
            is_active=True,
        )
    )
    db.flush()


# HavenView on Mondays and Lawrence on Tuesdays, both with Dr. Shaikh
@pytest.fixture
def practice(test_session: Session) -> dict:
    havenview = make_clinic(test_session, "HavenView Optics")
    lawrence = make_clinic(test_session, "Lawrence Optical")
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Comprehensive Eye Exam {uuid4().hex[:6]}")
    test_session.add_all([doctor, service])
    test_session.flush()

    test_session.add_all(
        [
            OptometristClinic(optometrist_id=doctor.id, clinic_id=havenview.id),
            OptometristClinic(optometrist_id=doctor.id, clinic_id=lawrence.id),
        ]
    )
    test_session.flush()

    shift(test_session, havenview, doctor, weekday=0)
    shift(test_session, lawrence, doctor, weekday=1)

    return {
        "havenview": havenview,
        "lawrence": lawrence,
        "doctor": doctor,
        "service": service,
    }


def search(db: Session, practice: dict, **kwargs) -> dict:
    return fetch_available_appointments(
        db=db,
        service_id=practice["service"].id,
        start_date=kwargs.pop("start_date", MONDAY),
        now=NOW,
        **kwargs,
    )


# the test database may hold other clinics; only ours are checked
def ours(result: dict, practice: dict) -> list[dict]:
    ids = {practice["havenview"].id, practice["lawrence"].id}

    return [option for option in result["options"] if option["clinic_id"] in ids]


def test_every_clinic_is_searched(test_session: Session, practice: dict) -> None:
    result = search(test_session, practice)

    options = ours(result, practice)

    assert [
        (option["clinic_name"], option["appointment_date"]) for option in options
    ] == [
        (practice["havenview"].name, "2030-01-07"),
        (practice["lawrence"].name, "2030-01-08"),
    ]
    assert practice["havenview"].name in result["clinics_searched"]
    assert practice["lawrence"].name in result["clinics_searched"]


def test_an_option_carries_names_times_and_price(
    test_session: Session, practice: dict
) -> None:
    option = ours(search(test_session, practice), practice)[0]

    assert option == {
        "clinic_id": practice["havenview"].id,
        "clinic_name": practice["havenview"].name,
        "optometrist_id": practice["doctor"].id,
        "optometrist_name": "Shahina Shaikh",
        "appointment_date": "2030-01-07",
        "weekday": "Monday",
        "appointment_price": "95.00",
        "openings": OPENINGS_PER_SHIFT,
        "first_time": "9:00 AM",
        "last_time": option["last_time"],
    }
    assert option["last_time"].endswith("AM")


def test_the_result_names_the_service_and_the_range(
    test_session: Session, practice: dict
) -> None:
    result = search(test_session, practice, days=3)

    assert result["service_name"] == practice["service"].name
    assert result["from_date"] == "2030-01-07"
    assert result["to_date"] == "2030-01-09"
    assert "check_appointment_availability" in result["next_step"]


def test_a_chosen_clinic_limits_the_search(
    test_session: Session, practice: dict
) -> None:
    result = search(test_session, practice, clinic_id=practice["lawrence"].id)

    assert {option["clinic_id"] for option in result["options"]} == {
        practice["lawrence"].id
    }
    assert result["clinics_searched"] == [practice["lawrence"].name]


def test_a_named_weekday_searches_only_that_weekday(
    test_session: Session, practice: dict
) -> None:
    result = search(test_session, practice, days=14, requested_weekday="Tuesday")

    dates = {option["appointment_date"] for option in ours(result, practice)}

    assert dates == {"2030-01-08", "2030-01-15"}


def test_a_booked_slot_is_not_an_opening(test_session: Session, practice: dict) -> None:
    patient = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com",
        is_active=True,
    )
    test_session.add(patient)
    test_session.flush()

    start = datetime.combine(MONDAY, time(9, 0), tzinfo=TORONTO)
    test_session.add(
        Appointment(
            clinic_id=practice["havenview"].id,
            optometrist_id=practice["doctor"].id,
            service_id=practice["service"].id,
            patient_id=patient.id,
            start_at=start,
            end_at=start + timedelta(minutes=APPOINTMENT_DURATION_MINUTES),
            appointment_price=Decimal("95.00"),
            status="booked",
        )
    )
    test_session.flush()

    option = ours(search(test_session, practice, days=1), practice)[0]

    assert option["openings"] == OPENINGS_PER_SHIFT - 1
    assert option["first_time"] != "9:00 AM"


@pytest.mark.parametrize(
    "hide",
    [
        lambda practice: setattr(practice["lawrence"], "is_active", False),
        lambda practice: setattr(
            practice["lawrence"], "deleted_at", datetime.now(TORONTO)
        ),
    ],
    ids=["closed", "deleted"],
)
def test_a_closed_or_deleted_clinic_is_left_out(
    test_session: Session, practice: dict, hide
) -> None:
    hide(practice)
    test_session.flush()

    result = search(test_session, practice)

    assert [option["clinic_id"] for option in ours(result, practice)] == [
        practice["havenview"].id
    ]
    assert practice["lawrence"].name not in result["clinics_searched"]


def test_an_inactive_optometrist_has_no_openings(
    test_session: Session, practice: dict
) -> None:
    practice["doctor"].is_active = False
    test_session.flush()

    assert ours(search(test_session, practice), practice) == []


def test_a_clinic_with_no_openings_is_still_listed_as_searched(
    test_session: Session, practice: dict
) -> None:
    # Wednesday only: neither clinic works that day
    result = search(test_session, practice, requested_weekday="Wednesday")

    assert ours(result, practice) == []
    assert practice["lawrence"].name in result["clinics_searched"]


@pytest.mark.parametrize(
    "change",
    [
        lambda service: setattr(service, "is_active", False),
        lambda service: setattr(service, "deleted_at", datetime.now(TORONTO)),
    ],
    ids=["inactive", "deleted"],
)
def test_an_unavailable_service_is_not_found(
    test_session: Session, practice: dict, change
) -> None:
    change(practice["service"])
    test_session.flush()

    result = search(test_session, practice)

    assert result == {"error": "Service not found", "status_code": 404}


def test_a_search_never_starts_in_the_past(
    test_session: Session, practice: dict
) -> None:
    result = search(test_session, practice, start_date=MONDAY - timedelta(days=30))

    assert result["from_date"] == "2030-01-07"


@pytest.mark.parametrize("days", [0, MAX_SEARCH_DAYS + 1])
def test_the_search_length_is_bounded(
    test_session: Session, practice: dict, days: int
) -> None:
    with pytest.raises(ValueError):
        search(test_session, practice, days=days)


def test_the_tool_rejects_too_long_a_search() -> None:
    with pytest.raises(ValidationError):
        find_available_appointments.invoke(
            {
                "service_id": 1,
                "start_date": "2030-01-07",
                "days": MAX_SEARCH_DAYS + 1,
            }
        )


def test_the_tool_tells_the_model_to_search_every_clinic() -> None:
    clinic = find_available_appointments.args["clinic_id"]

    assert "every clinic" in clinic["description"]

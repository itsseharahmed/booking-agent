"""LangChain tool for appointment availability."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from langchain_core.tools import tool
from pydantic import Field
from sqlalchemy.orm import Session

from optometry.agent.tools.naming import booking_names, local_time
from optometry.availability.service import get_availability
from optometry.db.session import SessionLocal

TORONTO = ZoneInfo("America/Toronto")

Weekday = Literal[
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


# the first date on or after `start` that falls on `weekday`
def next_weekday(start: date, weekday: str) -> date:
    for offset in range(7):
        candidate = start + timedelta(days=offset)

        if candidate.strftime("%A") == weekday:
            return candidate

    raise ValueError(f"Unknown weekday: {weekday}")


# refuses a date whose weekday is not the one the patient asked for; the
# model works dates out wrongly often enough that this has to be checked
# in code rather than trusted
def weekday_mismatch(
    appointment_date: date,
    requested_weekday: str | None,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    if requested_weekday is None:
        return None

    actual = appointment_date.strftime("%A")

    if actual == requested_weekday:
        return None

    today = now.astimezone(TORONTO).date()
    suggested = next_weekday(today, requested_weekday)

    return {
        "error": (
            f"{appointment_date.isoformat()} is a {actual}, not a "
            f"{requested_weekday}. The next {requested_weekday} is "
            f"{suggested.isoformat()} ({requested_weekday} {suggested.day} "
            f"{suggested:%B}). Check that date instead, or ask the patient "
            "which date they mean."
        ),
        "status_code": 422,
        "suggested_date": suggested.isoformat(),
    }


# retrieves appointment availability using existing booking rules
def fetch_appointment_availability(
    *,
    db: Session,
    clinic_id: int,
    optometrist_id: int,
    service_id: int,
    appointment_date: date,
    now: datetime,
    requested_weekday: str | None = None,
) -> dict[str, Any]:
    mismatch = weekday_mismatch(appointment_date, requested_weekday, now=now)

    if mismatch is not None:
        return mismatch

    try:
        price, slots = get_availability(
            db=db,
            clinic_id=clinic_id,
            optometrist_id=optometrist_id,
            service_id=service_id,
            appointment_date=appointment_date,
            now=now,
        )
    except HTTPException as exc:
        return {
            "error": str(exc.detail),
            "status_code": exc.status_code,
        }

    return {
        "clinic_id": clinic_id,
        "optometrist_id": optometrist_id,
        "service_id": service_id,
        # names so the model has something to say other than an id
        **booking_names(
            db,
            clinic_id=clinic_id,
            optometrist_id=optometrist_id,
            service_id=service_id,
        ),
        "appointment_date": appointment_date.isoformat(),
        "weekday": appointment_date.strftime("%A"),
        "appointment_price": str(price),
        "slots": [
            {
                "start": slot.start.isoformat(),
                "end": slot.end.isoformat(),
                # clinic-local, so the model never converts a timezone
                "start_time": local_time(slot.start),
                "end_time": local_time(slot.end),
            }
            for slot in slots
        ],
    }


# exposes appointment availability to the booking agent


@tool
def check_appointment_availability(
    clinic_id: Annotated[int, Field(gt=0, description="Clinic ID")],
    optometrist_id: Annotated[int, Field(gt=0, description="Optometrist ID")],
    service_id: Annotated[int, Field(gt=0, description="Appointment service ID")],
    appointment_date: Annotated[date, Field(description="Date in YYYY-MM-DD format")],
    requested_weekday: Annotated[
        Weekday | None,
        Field(
            description=(
                "The weekday the patient named, such as Saturday, if they "
                "named one. The date is checked against it."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Check available appointment slots for a clinic, doctor, service, and date."""
    with SessionLocal() as db:
        return fetch_appointment_availability(
            db=db,
            clinic_id=clinic_id,
            optometrist_id=optometrist_id,
            service_id=service_id,
            appointment_date=appointment_date,
            now=datetime.now(UTC),
            requested_weekday=requested_weekday,
        )

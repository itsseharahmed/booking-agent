"""LangChain tool that searches every clinic for openings at once.

Checking availability one clinic, doctor and date at a time costs the
model a tool call for each, so in practice it checked whichever clinic
came first and offered only that one. This tool searches every active
clinic and optometrist over a range of dates in a single call, so the
patient hears about all of them.

It returns a summary per clinic, doctor and date (how many openings,
first and last time). The exact times for a chosen date still come from
check_appointment_availability, which keeps this result small.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from langchain_core.tools import tool
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.agent.tools.availability import Weekday
from optometry.agent.tools.naming import local_time
from optometry.availability.service import get_availability
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.session import SessionLocal

TORONTO = ZoneInfo("America/Toronto")

DEFAULT_SEARCH_DAYS = 7
# the prompt lists two weeks of dates, so a search never needs more
MAX_SEARCH_DAYS = 14

NEXT_STEP = (
    "Show the patient the options for every clinic listed. To get the "
    "exact times for the date they choose, call "
    "check_appointment_availability with that clinic, optometrist and date."
)


# every bookable clinic and doctor pair, with the names the patient hears
def _bookable_pairs(
    db: Session,
    *,
    clinic_id: int | None,
    optometrist_id: int | None,
) -> list[dict[str, Any]]:
    statement = (
        select(
            Clinic.id,
            Clinic.name,
            Optometrist.id,
            Optometrist.first_name,
            Optometrist.last_name,
        )
        .join(OptometristClinic, OptometristClinic.clinic_id == Clinic.id)
        .join(Optometrist, Optometrist.id == OptometristClinic.optometrist_id)
        .where(
            Clinic.is_active.is_(True),
            Clinic.deleted_at.is_(None),
            Optometrist.is_active.is_(True),
            Optometrist.deleted_at.is_(None),
        )
        .order_by(Clinic.name, Optometrist.last_name, Optometrist.first_name)
    )

    if clinic_id is not None:
        statement = statement.where(Clinic.id == clinic_id)

    if optometrist_id is not None:
        statement = statement.where(Optometrist.id == optometrist_id)

    return [
        {
            "clinic_id": row[0],
            "clinic_name": row[1],
            "optometrist_id": row[2],
            "optometrist_name": f"{row[3]} {row[4]}",
        }
        for row in db.execute(statement).all()
    ]


def fetch_available_appointments(
    *,
    db: Session,
    service_id: int,
    start_date: date,
    now: datetime,
    days: int = DEFAULT_SEARCH_DAYS,
    clinic_id: int | None = None,
    optometrist_id: int | None = None,
    requested_weekday: str | None = None,
) -> dict[str, Any]:
    if not 1 <= days <= MAX_SEARCH_DAYS:
        raise ValueError(f"days must be between 1 and {MAX_SEARCH_DAYS}")

    service = db.get(AppointmentService, service_id)

    if service is None or not service.is_active or service.deleted_at is not None:
        return {"error": "Service not found", "status_code": 404}

    # a search never starts in the past
    first_day = max(start_date, now.astimezone(TORONTO).date())
    last_day = first_day + timedelta(days=days - 1)

    pairs = _bookable_pairs(db, clinic_id=clinic_id, optometrist_id=optometrist_id)

    options: list[dict[str, Any]] = []

    for offset in range(days):
        day = first_day + timedelta(days=offset)

        if requested_weekday is not None and day.strftime("%A") != requested_weekday:
            continue

        for pair in pairs:
            try:
                price, slots = get_availability(
                    db=db,
                    clinic_id=pair["clinic_id"],
                    optometrist_id=pair["optometrist_id"],
                    service_id=service_id,
                    appointment_date=day,
                    now=now,
                )
            # a record removed mid-search is skipped, not reported
            except HTTPException:
                continue

            if not slots:
                continue

            options.append(
                {
                    **pair,
                    "appointment_date": day.isoformat(),
                    "weekday": day.strftime("%A"),
                    "appointment_price": str(price),
                    "openings": len(slots),
                    # clinic-local, so the model never converts a timezone
                    "first_time": local_time(slots[0].start),
                    "last_time": local_time(slots[-1].start),
                }
            )

    return {
        "service_id": service.id,
        "service_name": service.name,
        "from_date": first_day.isoformat(),
        "to_date": last_day.isoformat(),
        # every clinic searched, including any with no openings, so the
        # model can say which ones were full
        "clinics_searched": sorted({pair["clinic_name"] for pair in pairs}),
        "options": options,
        "next_step": NEXT_STEP,
    }


# exposes the all-clinic search to the booking agent
@tool
def find_available_appointments(
    service_id: Annotated[int, Field(gt=0, description="Appointment service ID")],
    start_date: Annotated[
        date,
        Field(description="First date to search, YYYY-MM-DD"),
    ],
    days: Annotated[
        int,
        Field(
            ge=1,
            le=MAX_SEARCH_DAYS,
            description="How many days to search from start_date",
        ),
    ] = DEFAULT_SEARCH_DAYS,
    clinic_id: Annotated[
        int | None,
        Field(
            gt=0,
            description=(
                "Only when the patient has chosen a clinic; leave it out "
                "to search every clinic"
            ),
        ),
    ] = None,
    optometrist_id: Annotated[
        int | None,
        Field(
            gt=0,
            description="Only when the patient has chosen an optometrist",
        ),
    ] = None,
    requested_weekday: Annotated[
        Weekday | None,
        Field(
            description=(
                "The weekday the patient named, such as Saturday; only "
                "dates on that weekday are searched"
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Find openings for a service at every clinic over a range of dates."""
    with SessionLocal() as db:
        return fetch_available_appointments(
            db=db,
            service_id=service_id,
            start_date=start_date,
            now=datetime.now(UTC),
            days=days,
            clinic_id=clinic_id,
            optometrist_id=optometrist_id,
            requested_weekday=requested_weekday,
        )

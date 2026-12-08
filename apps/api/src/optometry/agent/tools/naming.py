"""Human-readable names for the records a tool result refers to.

The agent's prompt tells it to refer to clinics, optometrists and
services by name and never to show a database identifier. That rule was
impossible to follow: the tool results carried ids and nothing else, so
the only handle the model had for a clinic was "clinic 1". It leaked
ids because ids were all it was given.

Every tool result a patient might see goes through here, so the model
always has a name to use instead.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist

TORONTO = ZoneInfo("America/Toronto")


# looks up the display names for one booking context
def booking_names(
    db: Session,
    *,
    clinic_id: int,
    optometrist_id: int | None = None,
    service_id: int | None = None,
) -> dict[str, str]:
    """Return the names the patient should hear, keyed for tool output.

    A missing record is left out rather than reported: the caller has
    already succeeded at whatever it was doing, and a name is a
    presentation detail, not something to fail a booking over.
    """
    names: dict[str, str] = {}

    clinic = db.get(Clinic, clinic_id)

    if clinic is not None:
        names["clinic_name"] = clinic.name

    if optometrist_id is not None:
        optometrist = db.get(Optometrist, optometrist_id)

        if optometrist is not None:
            names["optometrist_name"] = (
                f"{optometrist.first_name} {optometrist.last_name}"
            )

    if service_id is not None:
        service = db.get(AppointmentService, service_id)

        if service is not None:
            names["service_name"] = service.name

    return names


# renders an instant the way a patient reads it, in clinic time
def local_time(moment: datetime) -> str:
    """Format a stored UTC instant as clinic-local time.

    The model converted these correctly by hand, but a stored instant
    is not something it should be converting at all.

    %-I strips the leading zero on glibc and raises ValueError on
    Windows, so the hour is formatted and trimmed by hand instead.
    """
    local = moment.astimezone(TORONTO)
    hour = local.strftime("%I").lstrip("0") or "12"

    return f"{hour}:{local.strftime('%M %p')}"

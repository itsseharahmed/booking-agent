"""Writing audit events.

Every event is added to the caller's session and committed with the
change it describes, so a booking can never be saved without its record
and a record never describes a change that rolled back. Nothing here
commits.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from optometry.db.models.admin import Admin
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.audit_event import ACTOR_ADMIN, ACTOR_PATIENT, AuditEvent
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.patient import Patient
from optometry.db.models.working_schedule import WorkingSchedule

TORONTO = ZoneInfo("America/Toronto")

# how a booking or cancellation reached the system
CHANNEL_ONLINE = "online"
CHANNEL_ASSISTANT = "assistant"
CHANNEL_FRONT_DESK = "front_desk"


@dataclass(frozen=True)
class Actor:
    type: str
    id: int | None
    label: str


def admin_actor(admin: Admin) -> Actor:
    return Actor(type=ACTOR_ADMIN, id=admin.id, label=admin.email)


def patient_actor(patient: Patient) -> Actor:
    return Actor(type=ACTOR_PATIENT, id=patient.id, label=patient_name(patient))


def patient_name(patient: Patient) -> str:
    return f"{patient.first_name} {patient.last_name}"


# finds who did it from an id; a missing row still gets a readable label
def actor_from_ids(
    db: Session,
    *,
    admin_id: int | None,
    patient_id: int | None,
) -> Actor:
    if admin_id is not None:
        admin = db.get(Admin, admin_id)

        if admin is not None:
            return admin_actor(admin)

        return Actor(type=ACTOR_ADMIN, id=admin_id, label=f"Admin #{admin_id}")

    if patient_id is None:
        raise ValueError("An audit event needs an admin or a patient")

    patient = db.get(Patient, patient_id)

    if patient is not None:
        return patient_actor(patient)

    return Actor(type=ACTOR_PATIENT, id=patient_id, label=f"Patient #{patient_id}")


# turns a value into something JSON can hold, for change details
def jsonable(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value

    if isinstance(value, datetime | date | time):
        return value.isoformat()

    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}

    if isinstance(value, list | tuple):
        return [jsonable(item) for item in value]

    # Decimal and anything else: its text form keeps the exact value
    return str(value)


# adds one event to the session; the caller's commit saves it
def record_event(
    db: Session,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: int | None,
    summary: str,
    clinic_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_type=actor.type,
        actor_id=actor.id,
        # the column holds 254 characters; a label is never worth failing
        # the change it describes
        actor_label=actor.label[:254],
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        clinic_id=clinic_id,
        summary=summary,
        details={key: jsonable(value) for key, value in (details or {}).items()},
    )
    db.add(event)

    return event


# "Tue Dec 15, 2026 at 10:00 AM", in Toronto time
def local_moment(value: datetime) -> str:
    local = value.astimezone(TORONTO)
    hour = local.hour % 12 or 12
    meridiem = "AM" if local.hour < 12 else "PM"

    return (
        f"{local:%a %b} {local.day}, {local.year} at "
        f"{hour}:{local.minute:02d} {meridiem}"
    )


# one line naming who, with whom, what and when, with today's names
def describe_appointment(db: Session, appointment: Appointment) -> str:
    patient = (
        db.get(Patient, appointment.patient_id)
        if appointment.patient_id is not None
        else None
    )
    optometrist = db.get(Optometrist, appointment.optometrist_id)
    service = db.get(AppointmentService, appointment.service_id)
    clinic = db.get(Clinic, appointment.clinic_id)

    who = patient_name(patient) if patient else f"patient #{appointment.patient_id}"
    doctor = (
        f"{optometrist.first_name} {optometrist.last_name}"
        if optometrist
        else f"optometrist #{appointment.optometrist_id}"
    )
    what = service.name if service else f"service #{appointment.service_id}"
    where = clinic.name if clinic else f"clinic #{appointment.clinic_id}"

    return (
        f"{who} with {doctor} ({what}) at {where}, {local_moment(appointment.start_at)}"
    )


# the facts worth keeping about an appointment, by id
def appointment_details(appointment: Appointment, channel: str) -> dict[str, Any]:
    return {
        "channel": channel,
        "patient_id": appointment.patient_id,
        "optometrist_id": appointment.optometrist_id,
        "service_id": appointment.service_id,
        "start_at": appointment.start_at,
        "appointment_price": appointment.appointment_price,
    }


# records a booking; called inside the booking's own transaction
def record_appointment_booked(
    db: Session,
    appointment: Appointment,
    *,
    actor: Actor,
    channel: str,
) -> AuditEvent:
    return record_event(
        db,
        actor=actor,
        action="appointment.booked",
        entity_type="appointment",
        entity_id=appointment.id,
        clinic_id=appointment.clinic_id,
        summary=f"Booked {describe_appointment(db, appointment)}",
        details=appointment_details(appointment, channel),
    )


# records a cancellation; called inside the cancellation's transaction
def record_appointment_cancelled(
    db: Session,
    appointment: Appointment,
    *,
    actor: Actor,
    channel: str,
) -> AuditEvent:
    return record_event(
        db,
        actor=actor,
        action="appointment.cancelled",
        entity_type="appointment",
        entity_id=appointment.id,
        clinic_id=appointment.clinic_id,
        summary=f"Cancelled {describe_appointment(db, appointment)}",
        details=appointment_details(appointment, channel),
    )


# the fields that changed, as {"field": {"from": old, "to": new}}
def field_changes(
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    return {
        field: {"from": jsonable(before.get(field)), "to": jsonable(value)}
        for field, value in after.items()
        if before.get(field) != value
    }


# "name: Old → New; phone: (none) → 416..."
def describe_changes(changes: dict[str, dict[str, Any]]) -> str:
    def shown(value: Any) -> str:
        return "(none)" if value is None or value == "" else str(value)

    return "; ".join(
        f"{field.replace('_', ' ')}: {shown(change['from'])} → {shown(change['to'])}"
        for field, change in changes.items()
    )


# monday = 0, as in working_schedules
DAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


def optometrist_name(optometrist: Optometrist) -> str:
    return f"{optometrist.first_name} {optometrist.last_name}"


# "9:00 AM"
def clock(value: time) -> str:
    hour = value.hour % 12 or 12
    meridiem = "AM" if value.hour < 12 else "PM"

    return f"{hour}:{value.minute:02d} {meridiem}"


# "Shahina Shaikh, Monday 9:00 AM–5:00 PM at HavenView Optics (paused)"
def describe_shift(db: Session, schedule: WorkingSchedule) -> str:
    optometrist = db.get(Optometrist, schedule.optometrist_id)
    clinic = db.get(Clinic, schedule.clinic_id)

    doctor = (
        optometrist_name(optometrist)
        if optometrist
        else f"optometrist #{schedule.optometrist_id}"
    )
    where = clinic.name if clinic else f"clinic #{schedule.clinic_id}"
    paused = "" if schedule.is_active else " (paused)"

    return (
        f"{doctor}, {DAY_NAMES[schedule.day_of_week]} "
        f"{clock(schedule.start_time)}–{clock(schedule.end_time)} "
        f"at {where}{paused}"
    )


# the fields of a shift, for details and for comparing before and after
def shift_fields(schedule: WorkingSchedule) -> dict[str, Any]:
    return {
        "optometrist_id": schedule.optometrist_id,
        "clinic_id": schedule.clinic_id,
        "day_of_week": schedule.day_of_week,
        "start_time": schedule.start_time,
        "end_time": schedule.end_time,
        "is_active": schedule.is_active,
    }

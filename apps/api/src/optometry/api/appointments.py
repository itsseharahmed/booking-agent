# authenticated patient appointment endpoints.

from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.auth.dependencies import get_current_patient
from optometry.booking.service import (
    cancel_appointment,
    create_appointment,
    get_appointment,
    list_appointments,
)
from optometry.cache.availability_cache import invalidate_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.patient import Patient
from optometry.db.session import get_db
from optometry.notifications.appointments import (
    send_booking_confirmation,
    send_cancellation_notice,
)
from optometry.notifications.email import EmailSender, get_email_sender
from optometry.schemas.appointment import (
    AppointmentRead,
    PatientAppointmentCreate,
    PatientAppointmentRead,
)

# router for this api module.
router = APIRouter(
    prefix="/appointments",
    tags=["appointments"],
)

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]

# stores the authenticated user for this endpoint.
CurrentPatient = Annotated[Patient, Depends(get_current_patient)]


# provides redis for appointment cache invalidation
def get_redis_client() -> Redis:
    return get_shared_redis_client()


RedisClient = Annotated[Redis, Depends(get_redis_client)]

# swapped for a fake in tests, so no test ever sends a real email
Mailer = Annotated[EmailSender, Depends(get_email_sender)]
TORONTO = ZoneInfo("America/Toronto")


@router.post(
    "",
    response_model=AppointmentRead,
    status_code=201,
)
def create_booking(
    payload: PatientAppointmentCreate,
    db: DbSession,
    patient: CurrentPatient,
    redis_client: RedisClient,
    email_sender: Mailer,
) -> Appointment:
    # create and commit the appointment before invalidating availability
    appointment = create_appointment(
        db,
        payload,
        patient_id=patient.id,
        now=datetime.now(UTC),
        # refuses the booking if the price changed after the patient saw it
        expected_price=payload.expected_price,
    )

    # invalidate every service for this doctor and local appointment date
    invalidate_availability(
        client=redis_client,
        optometrist_id=appointment.optometrist_id,
        appointment_date=appointment.start_at.astimezone(TORONTO).date(),
    )

    # after the commit; a failed email is logged and never undoes it
    send_booking_confirmation(db, appointment, sender=email_sender)

    return appointment


# adds the clinic, optometrist and service names to each appointment. One
# query per kind of record, however many appointments there are. Hidden
# (soft-deleted) records are included on purpose: a past appointment
# keeps the name it was booked under.
def with_names(
    db: Session,
    appointments: list[Appointment],
) -> list[PatientAppointmentRead]:
    clinic_ids = {appointment.clinic_id for appointment in appointments}
    optometrist_ids = {appointment.optometrist_id for appointment in appointments}
    service_ids = {appointment.service_id for appointment in appointments}

    clinics: dict[int, str] = {}
    optometrists: dict[int, str] = {}
    services: dict[int, str] = {}

    if clinic_ids:
        clinics = {
            row.id: row.name
            for row in db.execute(
                select(Clinic.id, Clinic.name).where(Clinic.id.in_(clinic_ids))
            )
        }

    if optometrist_ids:
        optometrists = {
            row.id: f"{row.first_name} {row.last_name}"
            for row in db.execute(
                select(
                    Optometrist.id,
                    Optometrist.first_name,
                    Optometrist.last_name,
                ).where(Optometrist.id.in_(optometrist_ids))
            )
        }

    if service_ids:
        services = {
            row.id: row.name
            for row in db.execute(
                select(AppointmentService.id, AppointmentService.name).where(
                    AppointmentService.id.in_(service_ids)
                )
            )
        }

    return [
        PatientAppointmentRead.model_validate(appointment).model_copy(
            update={
                "clinic_name": clinics.get(appointment.clinic_id),
                "optometrist_name": optometrists.get(appointment.optometrist_id),
                "service_name": services.get(appointment.service_id),
            }
        )
        for appointment in appointments
    ]


@router.get("", response_model=list[PatientAppointmentRead])
# loads the bookings record.
def get_bookings(
    db: DbSession,
    patient: CurrentPatient,
    clinic_id: Annotated[int | None, Query(gt=0)] = None,
    optometrist_id: Annotated[int | None, Query(gt=0)] = None,
    status: Literal["booked", "cancelled"] | None = None,
) -> list[PatientAppointmentRead]:
    # return the patient's appointment history, optionally filtered by clinic, doctor, or status.
    appointments = list_appointments(
        db,
        patient_id=patient.id,
        clinic_id=clinic_id,
        optometrist_id=optometrist_id,
        status=status,
    )

    return with_names(db, appointments)


@router.get(
    "/{appointment_id}",
    response_model=PatientAppointmentRead,
)
# loads the booking record.
def get_booking(
    appointment_id: int,
    db: DbSession,
    patient: CurrentPatient,
) -> PatientAppointmentRead:
    # fetch one appointment for the current patient, ensuring ownership is enforced.
    appointment = get_appointment(
        db,
        appointment_id,
        patient_id=patient.id,
    )

    return with_names(db, [appointment])[0]


@router.post(
    "/{appointment_id}/cancel",
    response_model=AppointmentRead,
)
def cancel_booking(
    appointment_id: int,
    db: DbSession,
    patient: CurrentPatient,
    redis_client: RedisClient,
    email_sender: Mailer,
) -> Appointment:
    # commit the cancellation before invalidating availability
    appointment = cancel_appointment(
        db,
        appointment_id,
        patient_id=patient.id,
        now=datetime.now(UTC),
    )

    # invalidate the affected doctor and appointment date
    invalidate_availability(
        client=redis_client,
        optometrist_id=appointment.optometrist_id,
        appointment_date=appointment.start_at.astimezone(TORONTO).date(),
    )

    send_cancellation_notice(db, appointment, sender=email_sender)

    return appointment

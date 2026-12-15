# bookings the front desk makes on a patient's behalf.

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import ensure_clinic_access, get_current_admin
from optometry.booking.service import cancel_appointment, create_appointment
from optometry.cache.availability_cache import invalidate_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.admin import Admin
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
from optometry.schemas.appointment import AppointmentCreate, StaffAppointmentResult
from optometry.schemas.day_sheet import DaySheet, DaySheetEntry, DaySheetPatient
from optometry.schemas.front_desk import StaffAppointmentCreate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/appointments", tags=["admin-appointments"])

DbSession = Annotated[Session, Depends(get_db)]
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]
Mailer = Annotated[EmailSender, Depends(get_email_sender)]

TORONTO = ZoneInfo("America/Toronto")


@router.post(
    "",
    response_model=StaffAppointmentResult,
    status_code=status.HTTP_201_CREATED,
)
# books an appointment for a patient, at a clinic this admin manages.
def create_staff_booking(
    payload: StaffAppointmentCreate,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
    email_sender: Mailer,
) -> StaffAppointmentResult:
    """Uses the same booking rules as a patient booking online.

    The slot, price and clash checks all live in create_appointment, so
    the front desk cannot double-book or book outside a doctor's hours.
    """
    ensure_clinic_access(db, admin, payload.clinic_id)

    patient = db.get(Patient, payload.patient_id)

    if patient is None or not patient.is_active:
        raise HTTPException(status_code=404, detail="Patient not found")

    appointment = create_appointment(
        db,
        AppointmentCreate(
            clinic_id=payload.clinic_id,
            optometrist_id=payload.optometrist_id,
            service_id=payload.service_id,
            start_at=payload.start_at,
        ),
        patient_id=patient.id,
        now=datetime.now(UTC),
        booked_by_admin_id=admin.id,
    )

    # the slot is gone for everyone, including patients booking online
    invalidate_availability(
        client=redis_client,
        optometrist_id=appointment.optometrist_id,
        appointment_date=appointment.start_at.astimezone(TORONTO).date(),
    )

    logger.info(
        "Admin %s booked appointment %s for patient %s",
        admin.id,
        appointment.id,
        patient.id,
    )

    # the front desk sees whether the patient was emailed, so it knows
    # whether to tell them the details on the phone
    email_status = send_booking_confirmation(db, appointment, sender=email_sender)

    return StaffAppointmentResult.build(appointment, email_status)


@router.get("", response_model=DaySheet)
# lists one clinic's appointments for one day, earliest first.
def get_day_sheet(
    db: DbSession,
    admin: Annotated[Admin, Depends(get_current_admin)],
    clinic_id: Annotated[int, Query(gt=0)],
    day: Annotated[date, Query(alias="date")],
    include_cancelled: bool = True,
) -> DaySheet:
    """One clinic at a time: that is how a front desk works the day, and
    it keeps staff inside the clinics they manage without filtering."""
    ensure_clinic_access(db, admin, clinic_id)

    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        raise HTTPException(status_code=404, detail="Clinic not found")

    # the day runs midnight to midnight in Toronto, not in UTC, or evening
    # appointments would land on the next day's sheet
    day_start = datetime.combine(day, time.min, tzinfo=TORONTO)
    day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=TORONTO)

    query = (
        select(Appointment, Patient, Optometrist, AppointmentService)
        .outerjoin(Patient, Patient.id == Appointment.patient_id)
        .join(Optometrist, Optometrist.id == Appointment.optometrist_id)
        .join(AppointmentService, AppointmentService.id == Appointment.service_id)
        .where(
            Appointment.clinic_id == clinic_id,
            Appointment.start_at >= day_start,
            Appointment.start_at < day_end,
        )
        .order_by(Appointment.start_at, Optometrist.last_name, Appointment.id)
    )

    if not include_cancelled:
        query = query.where(Appointment.status == "booked")

    entries = [
        DaySheetEntry(
            id=appointment.id,
            start_at=appointment.start_at.astimezone(TORONTO),
            end_at=appointment.end_at.astimezone(TORONTO),
            status=appointment.status,
            cancelled_at=appointment.cancelled_at,
            appointment_price=appointment.appointment_price,
            patient=(
                DaySheetPatient(
                    id=patient.id,
                    first_name=patient.first_name,
                    last_name=patient.last_name,
                    phone=patient.phone,
                    email=patient.email,
                )
                if patient is not None
                else None
            ),
            optometrist_id=optometrist.id,
            optometrist_name=f"{optometrist.first_name} {optometrist.last_name}",
            service_name=service.name,
            booked_by_staff=appointment.booked_by_admin_id is not None,
        )
        for appointment, patient, optometrist, service in db.execute(query)
    ]

    return DaySheet(
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        date=day,
        timezone="America/Toronto",
        appointments=entries,
    )


@router.post("/{appointment_id}/cancel", response_model=StaffAppointmentResult)
# cancels a booking at a clinic this admin manages.
def cancel_staff_booking(
    appointment_id: int,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
    email_sender: Mailer,
) -> StaffAppointmentResult:
    existing = db.get(Appointment, appointment_id)

    if existing is None:
        raise HTTPException(status_code=404, detail="Appointment not found")

    # checked before anything changes, so staff cannot cancel elsewhere
    ensure_clinic_access(db, admin, existing.clinic_id)

    # the same checks a patient gets: not already cancelled, not started
    appointment = cancel_appointment(
        db,
        appointment_id,
        patient_id=None,
        now=datetime.now(UTC),
        cancelled_by_admin_id=admin.id,
    )

    # the slot is free again for everyone
    invalidate_availability(
        client=redis_client,
        optometrist_id=appointment.optometrist_id,
        appointment_date=appointment.start_at.astimezone(TORONTO).date(),
    )

    logger.info("Admin %s cancelled appointment %s", admin.id, appointment.id)

    email_status = send_cancellation_notice(db, appointment, sender=email_sender)

    return StaffAppointmentResult.build(appointment, email_status)

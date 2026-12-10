# bookings the front desk makes on a patient's behalf.

import logging
from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from redis import Redis
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import ensure_clinic_access, get_current_admin
from optometry.booking.service import create_appointment
from optometry.cache.availability_cache import invalidate_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.admin import Admin
from optometry.db.models.appointment import Appointment
from optometry.db.models.patient import Patient
from optometry.db.session import get_db
from optometry.schemas.appointment import AppointmentCreate, AppointmentRead
from optometry.schemas.front_desk import StaffAppointmentCreate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/appointments", tags=["admin-appointments"])

DbSession = Annotated[Session, Depends(get_db)]
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]

TORONTO = ZoneInfo("America/Toronto")


@router.post(
    "",
    response_model=AppointmentRead,
    status_code=status.HTTP_201_CREATED,
)
# books an appointment for a patient, at a clinic this admin manages.
def create_staff_booking(
    payload: StaffAppointmentCreate,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> Appointment:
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

    return appointment

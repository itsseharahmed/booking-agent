"""Emails about a patient's appointments: confirmations, cancellations
and reminders.

Each sender is called after the change is committed and never raises:
the booking or cancellation has already happened, and an email problem
must not turn it into an error the patient or front desk sees. The
outcome is returned instead, so the front desk can say whether the
patient was told.
"""

import logging
from collections.abc import Callable
from typing import Final, Literal

from sqlalchemy.orm import Session

from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.patient import Patient
from optometry.notifications.email import EmailMessage, EmailSender
from optometry.notifications.messages import (
    AppointmentEmailDetails,
    appointment_cancellation,
    appointment_confirmation,
    appointment_reminder,
)

logger = logging.getLogger(__name__)

EMAIL_SENT: Final = "sent"
EMAIL_FAILED: Final = "failed"
# a walk-in booked with a phone number only
EMAIL_NO_ADDRESS: Final = "no_email"

EmailOutcome = Literal["sent", "failed", "no_email"]


# "1 Test Street, Unit 2, Toronto, ON M1A 1A1"
def clinic_address(clinic: Clinic) -> str:
    street = ", ".join(
        part for part in (clinic.address_line1, clinic.address_line2) if part
    )

    return f"{street}, {clinic.city}, {clinic.province} {clinic.postal_code}"


# looks up what the email says; None when there is nobody to email
def appointment_email_details(
    db: Session,
    appointment: Appointment,
) -> AppointmentEmailDetails | None:
    patient = (
        db.get(Patient, appointment.patient_id)
        if appointment.patient_id is not None
        else None
    )

    if patient is None or not patient.email:
        return None

    clinic = db.get(Clinic, appointment.clinic_id)
    optometrist = db.get(Optometrist, appointment.optometrist_id)
    service = db.get(AppointmentService, appointment.service_id)

    if clinic is None or optometrist is None or service is None:
        # the foreign keys make this impossible; an email with holes in
        # it would be worse than none
        raise LookupError(f"Appointment {appointment.id} is missing related records")

    return AppointmentEmailDetails(
        to=patient.email,
        first_name=patient.first_name,
        start_at=appointment.start_at,
        timezone=clinic.timezone,
        service_name=service.name,
        optometrist_name=f"{optometrist.first_name} {optometrist.last_name}",
        clinic_name=clinic.name,
        clinic_address=clinic_address(clinic),
        clinic_phone=clinic.phone,
        price=appointment.appointment_price,
        can_sign_in=patient.password_hash is not None,
    )


def _send(
    db: Session,
    appointment: Appointment,
    *,
    sender: EmailSender,
    build: Callable[[AppointmentEmailDetails], EmailMessage],
    kind: str,
) -> EmailOutcome:
    try:
        details = appointment_email_details(db, appointment)

        if details is None:
            return EMAIL_NO_ADDRESS

        sender.send(build(details))

    # broad on purpose: whatever went wrong, the appointment change is
    # already saved and must not be reported as a failure
    except Exception:
        logger.exception(
            "Could not send the %s email for appointment %s",
            kind,
            appointment.id,
        )
        return EMAIL_FAILED

    logger.info("Sent the %s email for appointment %s", kind, appointment.id)

    return EMAIL_SENT


# emails the patient that their booking is confirmed
def send_booking_confirmation(
    db: Session,
    appointment: Appointment,
    *,
    sender: EmailSender,
) -> EmailOutcome:
    return _send(
        db,
        appointment,
        sender=sender,
        build=appointment_confirmation,
        kind="confirmation",
    )


# emails the patient that their appointment was cancelled
def send_cancellation_notice(
    db: Session,
    appointment: Appointment,
    *,
    sender: EmailSender,
) -> EmailOutcome:
    return _send(
        db,
        appointment,
        sender=sender,
        build=appointment_cancellation,
        kind="cancellation",
    )


# emails the patient a reminder of an upcoming appointment
def send_appointment_reminder(
    db: Session,
    appointment: Appointment,
    *,
    sender: EmailSender,
) -> EmailOutcome:
    return _send(
        db,
        appointment,
        sender=sender,
        build=appointment_reminder,
        kind="reminder",
    )

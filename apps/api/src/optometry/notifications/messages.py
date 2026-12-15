"""The text of the emails this app sends.

Kept apart from the transport so the wording can be reviewed without
reading provider code, and so tests can assert on a message without
touching HTTP.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from optometry.auth.admin_invites import INVITE_TTL_DAYS
from optometry.auth.password_reset import RESET_TOKEN_TTL_MINUTES
from optometry.core.config import get_app_base_url
from optometry.notifications.email import EmailMessage

PATIENT_RESET_PATH = "/reset-password"
ADMIN_RESET_PATH = "/admin/reset-password"
ADMIN_INVITE_PATH = "/admin/accept-invite"
PATIENT_APPOINTMENTS_PATH = "/appointments"


# builds the patient password reset email
def patient_password_reset(*, to: str, raw_token: str) -> EmailMessage:
    link = f"{get_app_base_url()}{PATIENT_RESET_PATH}?token={raw_token}"

    return EmailMessage(
        to=to,
        subject="Reset your password",
        body=(
            "Someone asked to reset the password for this email address.\n\n"
            f"To choose a new password, open:\n{link}\n\n"
            f"The link works once and expires in "
            f"{RESET_TOKEN_TTL_MINUTES} minutes.\n\n"
            "If you did not ask for this, you can ignore this email. "
            "Your password has not changed."
        ),
    )


# builds the admin password reset email
def admin_password_reset(*, to: str, raw_token: str) -> EmailMessage:
    link = f"{get_app_base_url()}{ADMIN_RESET_PATH}?token={raw_token}"

    return EmailMessage(
        to=to,
        subject="Reset your administrator password",
        body=(
            "Someone asked to reset the administrator password for this "
            "email address.\n\n"
            f"To choose a new password, open:\n{link}\n\n"
            f"The link works once and expires in "
            f"{RESET_TOKEN_TTL_MINUTES} minutes. Resetting it will sign "
            "you out on every device.\n\n"
            "If you did not ask for this, you can ignore this email, but "
            "tell the practice owner that someone tried."
        ),
    )


# builds the email inviting a new staff administrator
def admin_invitation(*, to: str, raw_token: str, invited_by: str) -> EmailMessage:
    link = f"{get_app_base_url()}{ADMIN_INVITE_PATH}?token={raw_token}"

    return EmailMessage(
        to=to,
        subject="You have been invited to manage the practice",
        body=(
            f"{invited_by} has invited you to become an administrator for "
            "the practice's booking system.\n\n"
            f"To accept and choose your password, open:\n{link}\n\n"
            f"The link works once and expires in {INVITE_TTL_DAYS} days.\n\n"
            "If you were not expecting this, you can ignore this email. "
            "No account is created unless you accept."
        ),
    )


@dataclass(frozen=True)
class AppointmentEmailDetails:
    """Everything an appointment email says, already looked up."""

    to: str
    first_name: str
    start_at: datetime
    # the clinic's own time zone; every time in the email is shown in it
    timezone: str
    service_name: str
    optometrist_name: str
    clinic_name: str
    clinic_address: str
    clinic_phone: str | None
    price: Decimal
    # walk-ins booked by the front desk have no password, so pointing
    # them at a sign-in page would be a dead end
    can_sign_in: bool


# "Tuesday, December 15, 2026 at 10:00 AM", in the clinic's time zone
def appointment_moment(details: AppointmentEmailDetails) -> str:
    local = details.start_at.astimezone(ZoneInfo(details.timezone))
    hour = local.hour % 12 or 12
    meridiem = "AM" if local.hour < 12 else "PM"

    return (
        f"{local:%A, %B} {local.day}, {local.year} at "
        f"{hour}:{local.minute:02d} {meridiem}"
    )


# "Dec 15 at 10:00 AM", short enough for a subject line
def appointment_short_moment(details: AppointmentEmailDetails) -> str:
    local = details.start_at.astimezone(ZoneInfo(details.timezone))
    hour = local.hour % 12 or 12
    meridiem = "AM" if local.hour < 12 else "PM"

    return f"{local:%b} {local.day} at {hour}:{local.minute:02d} {meridiem}"


def _appointment_block(details: AppointmentEmailDetails) -> str:
    return (
        f"  When:     {appointment_moment(details)}\n"
        f"  Service:  {details.service_name}\n"
        f"  With:     {details.optometrist_name}\n"
        f"  Where:    {details.clinic_name}\n"
        f"            {details.clinic_address}\n"
        f"  Price:    ${details.price:.2f}\n"
    )


# how to change or cancel, for this patient
def _how_to_change(details: AppointmentEmailDetails) -> str:
    ways = []

    if details.can_sign_in:
        ways.append(f"sign in at {get_app_base_url()}{PATIENT_APPOINTMENTS_PATH}")

    if details.clinic_phone:
        ways.append(f"call the clinic at {details.clinic_phone}")

    if not ways:
        return "To cancel or change it, please contact the clinic."

    return f"To cancel or change it, {' or '.join(ways)}."


# builds the email confirming a new booking
def appointment_confirmation(details: AppointmentEmailDetails) -> EmailMessage:
    return EmailMessage(
        to=details.to,
        subject=f"Appointment confirmed: {appointment_short_moment(details)}",
        body=(
            f"Hi {details.first_name},\n\n"
            "Your appointment is booked.\n\n"
            f"{_appointment_block(details)}\n"
            # no reminder promise: one is only sent when the booking was
            # made well ahead, and only where reminders are switched on
            f"{_how_to_change(details)}"
        ),
    )


# builds the email confirming a cancellation
def appointment_cancellation(details: AppointmentEmailDetails) -> EmailMessage:
    return EmailMessage(
        to=details.to,
        subject=f"Appointment cancelled: {appointment_short_moment(details)}",
        body=(
            f"Hi {details.first_name},\n\n"
            "This appointment has been cancelled:\n\n"
            f"{_appointment_block(details)}\n"
            "If you did not expect this, or would like to book another "
            "time, please contact the clinic"
            f"{f' at {details.clinic_phone}' if details.clinic_phone else ''}."
        ),
    )


# builds the reminder sent the day before
def appointment_reminder(details: AppointmentEmailDetails) -> EmailMessage:
    return EmailMessage(
        to=details.to,
        subject=f"Reminder: your appointment on {appointment_short_moment(details)}",
        body=(
            f"Hi {details.first_name},\n\n"
            "This is a reminder of your upcoming appointment.\n\n"
            f"{_appointment_block(details)}\n"
            f"{_how_to_change(details)}"
        ),
    )

"""The text of the emails this app sends.

Kept apart from the transport so the wording can be reviewed without
reading provider code, and so tests can assert on a message without
touching HTTP.
"""

from optometry.auth.admin_invites import INVITE_TTL_DAYS
from optometry.auth.password_reset import RESET_TOKEN_TTL_MINUTES
from optometry.core.config import get_app_base_url
from optometry.notifications.email import EmailMessage

PATIENT_RESET_PATH = "/reset-password"
ADMIN_RESET_PATH = "/admin/reset-password"
ADMIN_INVITE_PATH = "/admin/accept-invite"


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
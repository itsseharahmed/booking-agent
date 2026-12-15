"""Changing the password of a signed-in patient or admin.

Shared by both account types, because the rules are the same:

- The current password is required. A stolen access token lasts up to
  30 minutes; without this check it would be enough to take the account
  over for good.
- The new password must differ from the current one, so a "change" that
  changes nothing does not quietly sign every other device out.
- The account's token version is bumped, which retires every refresh
  token issued before the change: other devices are signed out at their
  next renewal. The caller issues a fresh cookie for the current device.
"""

from optometry.core.security import hash_password, verify_password
from optometry.db.models.admin import Admin
from optometry.db.models.patient import Patient

WRONG_PASSWORD_MESSAGE = "Your current password is incorrect."
SAME_PASSWORD_MESSAGE = "Choose a password different from your current one."


class PasswordChangeError(Exception):
    """Raised with a message that is safe to show the account holder."""


# sets a new password after checking the current one; the caller commits
def change_password(
    account: Patient | Admin,
    *,
    current_password: str,
    new_password: str,
) -> None:
    # a patient booked by the front desk has no password yet; they set one
    # through "Forgot password", which proves they own the email
    if account.password_hash is None or not verify_password(
        current_password, account.password_hash
    ):
        raise PasswordChangeError(WRONG_PASSWORD_MESSAGE)

    if verify_password(new_password, account.password_hash):
        raise PasswordChangeError(SAME_PASSWORD_MESSAGE)

    account.password_hash = hash_password(new_password)
    account.token_version += 1

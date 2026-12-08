"""Password reset issuing and redemption.

The rules this enforces, each for a reason worth stating:

- Only a SHA-256 hash of the token is stored, so a database leak yields
  no working reset links.
- A token is valid for 30 minutes and once only.
- Issuing a token supersedes that account's outstanding ones, so an
  older email cannot be replayed after a newer request.
- A completed reset bumps the account's token_version, which signs out
  every device. Someone resetting a password they fear is compromised
  expects exactly that.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from optometry.core.security import hash_password
from optometry.db.models.admin import Admin
from optometry.db.models.password_reset_token import PasswordResetToken
from optometry.db.models.patient import Patient

# short enough that a leaked inbox is rarely still useful, long enough
# that a patient reading email on a phone is not rushed
RESET_TOKEN_TTL_MINUTES = 30

# 32 bytes is 256 bits of entropy, which is not brute-forceable
TOKEN_BYTES = 32


class ResetTokenError(Exception):
    """Raised when a token is unknown, expired or already used."""


# hashes a raw token the way it is stored
def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# issues a token for a patient, superseding any outstanding ones
def issue_patient_reset_token(
    db: Session,
    patient: Patient,
    *,
    now: datetime | None = None,
) -> str:
    return _issue(db, patient_id=patient.id, admin_id=None, now=now)


# issues a token for an admin, superseding any outstanding ones
def issue_admin_reset_token(
    db: Session,
    admin: Admin,
    *,
    now: datetime | None = None,
) -> str:
    return _issue(db, patient_id=None, admin_id=admin.id, now=now)


def _issue(
    db: Session,
    *,
    patient_id: int | None,
    admin_id: int | None,
    now: datetime | None,
) -> str:
    issued_at = now or datetime.now(UTC)

    # an older email must stop working the moment a new one is sent,
    # otherwise two valid links exist and only one is in the user's hands
    column = (
        PasswordResetToken.patient_id
        if patient_id is not None
        else PasswordResetToken.admin_id
    )
    subject_id = patient_id if patient_id is not None else admin_id

    db.execute(
        update(PasswordResetToken)
        .where(
            column == subject_id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=issued_at)
    )

    raw_token = secrets.token_urlsafe(TOKEN_BYTES)

    db.add(
        PasswordResetToken(
            token_hash=hash_reset_token(raw_token),
            patient_id=patient_id,
            admin_id=admin_id,
            expires_at=issued_at + timedelta(minutes=RESET_TOKEN_TTL_MINUTES),
        )
    )
    db.flush()

    return raw_token


# loads a usable token record, or raises
def load_usable_token(
    db: Session,
    raw_token: str,
    *,
    now: datetime | None = None,
) -> PasswordResetToken:
    checked_at = now or datetime.now(UTC)

    record = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == hash_reset_token(raw_token)
        )
    )

    # every failure gives the same error, so a caller cannot tell an
    # unknown token from an expired or spent one
    if record is None:
        raise ResetTokenError("This reset link is not valid.")

    if record.used_at is not None:
        raise ResetTokenError("This reset link is not valid.")

    if record.expires_at <= checked_at:
        raise ResetTokenError("This reset link is not valid.")

    return record


# redeems a patient token and sets the new password
def reset_patient_password(
    db: Session,
    raw_token: str,
    new_password: str,
    *,
    now: datetime | None = None,
) -> Patient:
    applied_at = now or datetime.now(UTC)
    record = load_usable_token(db, raw_token, now=applied_at)

    if record.patient_id is None:
        raise ResetTokenError("This reset link is not valid.")

    patient = db.get(Patient, record.patient_id)

    if patient is None or not patient.is_active:
        raise ResetTokenError("This reset link is not valid.")

    patient.password_hash = hash_password(new_password)
    # signs out every device, which is the point of resetting a
    # password you believe someone else knows
    patient.token_version += 1
    record.used_at = applied_at
    db.flush()

    return patient


# redeems an admin token and sets the new password
def reset_admin_password(
    db: Session,
    raw_token: str,
    new_password: str,
    *,
    now: datetime | None = None,
) -> Admin:
    applied_at = now or datetime.now(UTC)
    record = load_usable_token(db, raw_token, now=applied_at)

    if record.admin_id is None:
        raise ResetTokenError("This reset link is not valid.")

    admin = db.get(Admin, record.admin_id)

    if admin is None or not admin.is_active:
        raise ResetTokenError("This reset link is not valid.")

    admin.password_hash = hash_password(new_password)
    admin.token_version += 1
    record.used_at = applied_at
    db.flush()

    return admin

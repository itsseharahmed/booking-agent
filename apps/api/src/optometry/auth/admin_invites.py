"""Issuing, listing, revoking and accepting administrator invitations.

The rules this enforces:

- Only the owner can invite (checked by the router's dependency).
- Only a SHA-256 hash of the token is stored.
- An invitation is valid for 7 days and once only.
- A new invitation to the same address revokes the outstanding one, so
  an older email cannot be used after a newer one is sent.
- Accepting creates a staff account limited to the invited clinics.
  The command-line tool remains the only way to create an owner.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.core.security import hash_password
from optometry.db.models.admin import ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.admin_invite import AdminInvite, AdminInviteClinic
from optometry.db.models.clinic import Clinic

# long enough to survive a weekend away from email
INVITE_TTL_DAYS = 7

# 32 bytes is 256 bits of entropy, which is not brute-forceable
TOKEN_BYTES = 32

INVALID_INVITE_MESSAGE = "This invitation is not valid."
EXISTING_ADMIN_MESSAGE = "An administrator with this email already exists."


class InviteError(Exception):
    """Raised when a token is unknown, expired, revoked or used."""


class InviteConflictError(Exception):
    """Raised when the address already belongs to an administrator."""


class UnknownClinicError(Exception):
    """Raised when an invitation names clinics that do not exist."""

    def __init__(self, clinic_ids: list[int]) -> None:
        self.clinic_ids = clinic_ids
        super().__init__(f"Unknown clinic ids: {clinic_ids}")


# hashes a raw token the way it is stored
def hash_invite_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _admin_exists(db: Session, email: str) -> bool:
    return (
        db.scalar(select(Admin.id).where(func.lower(Admin.email) == email)) is not None
    )


# returns the clinic ids an invitation grants, smallest first
def invite_clinic_ids(db: Session, invite_id: int) -> list[int]:
    return list(
        db.scalars(
            select(AdminInviteClinic.clinic_id)
            .where(AdminInviteClinic.invite_id == invite_id)
            .order_by(AdminInviteClinic.clinic_id)
        )
    )


# creates an invitation and returns it with the raw token for the email
def issue_invite(
    db: Session,
    *,
    email: str,
    clinic_ids: list[int],
    invited_by: Admin,
    now: datetime | None = None,
) -> tuple[AdminInvite, str]:
    issued_at = now or datetime.now(UTC)
    normalized = email.strip().lower()

    if _admin_exists(db, normalized):
        raise InviteConflictError(EXISTING_ADMIN_MESSAGE)

    requested = sorted(set(clinic_ids))
    # a deleted clinic counts as unknown: nobody can be invited to it
    found = set(
        db.scalars(
            select(Clinic.id).where(
                Clinic.id.in_(requested),
                Clinic.deleted_at.is_(None),
            )
        )
    )
    missing = [clinic_id for clinic_id in requested if clinic_id not in found]

    if missing:
        raise UnknownClinicError(missing)

    # only one usable invitation per address at a time
    db.execute(
        update(AdminInvite)
        .where(
            func.lower(AdminInvite.email) == normalized,
            AdminInvite.accepted_at.is_(None),
            AdminInvite.revoked_at.is_(None),
        )
        .values(revoked_at=issued_at)
    )

    raw_token = secrets.token_urlsafe(TOKEN_BYTES)

    invite = AdminInvite(
        email=normalized,
        token_hash=hash_invite_token(raw_token),
        invited_by_admin_id=invited_by.id,
        expires_at=issued_at + timedelta(days=INVITE_TTL_DAYS),
    )
    db.add(invite)
    db.flush()

    db.add_all(
        AdminInviteClinic(invite_id=invite.id, clinic_id=clinic_id)
        for clinic_id in requested
    )
    db.flush()

    return invite, raw_token


# lists invitations that can still be accepted, newest first
def list_pending_invites(
    db: Session,
    *,
    now: datetime | None = None,
) -> list[AdminInvite]:
    checked_at = now or datetime.now(UTC)

    return list(
        db.scalars(
            select(AdminInvite)
            .where(
                AdminInvite.accepted_at.is_(None),
                AdminInvite.revoked_at.is_(None),
                AdminInvite.expires_at > checked_at,
            )
            .order_by(AdminInvite.created_at.desc(), AdminInvite.id.desc())
        )
    )


# revokes a pending invitation; False if there was nothing to revoke
def revoke_invite(
    db: Session,
    invite_id: int,
    *,
    now: datetime | None = None,
) -> bool:
    revoked_at = now or datetime.now(UTC)
    invite = db.get(AdminInvite, invite_id)

    if (
        invite is None
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= revoked_at
    ):
        return False

    invite.revoked_at = revoked_at
    db.flush()

    return True


# redeems an invitation and creates the staff account
def accept_invite(
    db: Session,
    raw_token: str,
    password: str,
    *,
    now: datetime | None = None,
) -> Admin:
    accepted_at = now or datetime.now(UTC)

    # the row lock stops two simultaneous submissions both succeeding
    invite = db.scalar(
        select(AdminInvite)
        .where(AdminInvite.token_hash == hash_invite_token(raw_token))
        .with_for_update()
    )

    # one answer for unknown, expired, revoked and used links
    if (
        invite is None
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= accepted_at
    ):
        raise InviteError(INVALID_INVITE_MESSAGE)

    if _admin_exists(db, invite.email):
        raise InviteConflictError(EXISTING_ADMIN_MESSAGE)

    # hashing comes after the token check, so an invalid link costs the
    # server nothing
    admin = Admin(
        email=invite.email,
        password_hash=hash_password(password),
        role=ADMIN_ROLE_STAFF,
        is_active=True,
    )

    try:
        with db.begin_nested():
            db.add(admin)
            db.flush()
    except IntegrityError as exc:
        # the unique email index caught an account created in between
        raise InviteConflictError(EXISTING_ADMIN_MESSAGE) from exc

    db.add_all(
        AdminClinic(admin_id=admin.id, clinic_id=clinic_id)
        for clinic_id in invite_clinic_ids(db, invite.id)
    )

    invite.accepted_at = accepted_at
    invite.accepted_admin_id = admin.id
    db.flush()

    return admin

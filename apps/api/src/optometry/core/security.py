"""Password hashing and JWT access tokens."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

# build a strong password hasher once so all auth checks use the same settings.
password_hasher = PasswordHash.recommended()

# how long the access token stays valid before expiring.
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# how long a refresh token stays valid; it only ever travels in a cookie.
REFRESH_TOKEN_EXPIRE_DAYS = 14

# jwt signing method used for all generated tokens.
JWT_ALGORITHM = "HS256"


# hashes a plain-text password before saving it in the database.
def hash_password(password: str) -> str:
    return password_hasher.hash(password)


# checks whether a submitted password matches the stored hash.
def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


# creates a JWT for a patient after successful login.
def create_access_token(
    *,
    patient_id: int,
    secret_key: str,
    now: datetime | None = None,
) -> str:
    # use the current UTC time unless a test or caller supplies a specific timestamp.
    issued_at = now or datetime.now(UTC)

    # store the user identity and expiry time in the token payload.
    payload: dict[str, Any] = {
        "sub": str(patient_id),
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "type": "access",
    }

    return jwt.encode(
        payload,
        secret_key,
        algorithm=JWT_ALGORITHM,
    )


# creates a JWT for an admin with an extra role claim for permission checks.
def create_admin_access_token(
    *,
    admin_id: int,
    secret_key: str,
    now: datetime | None = None,
) -> str:
    # use the current UTC time unless a test or caller supplies a specific timestamp.
    issued_at = now or datetime.now(UTC)

    # include the admin id and role so downstream auth can tell who is logged in.
    payload: dict[str, Any] = {
        "sub": str(admin_id),
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "type": "access",
        "role": "admin",
    }

    return jwt.encode(
        payload,
        secret_key,
        algorithm=JWT_ALGORITHM,
    )


# creates the long-lived token that is stored in an httpOnly cookie.
# One function serves patients and admins because the only difference
# is the role claim, and two near-identical copies would drift apart.
def create_refresh_token(
    *,
    subject_id: int,
    token_version: int,
    secret_key: str,
    role: str | None = None,
    now: datetime | None = None,
) -> str:
    issued_at = now or datetime.now(UTC)

    payload: dict[str, Any] = {
        "sub": str(subject_id),
        "iat": issued_at,
        "exp": issued_at + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        "type": "refresh",
        "tv": token_version,
    }

    if role is not None:
        payload["role"] = role

    return jwt.encode(payload, secret_key, algorithm=JWT_ALGORITHM)


@dataclass(frozen=True)
class RefreshClaims:
    """What a refresh token asserts about its owner."""

    subject_id: int
    token_version: int


# reads a refresh token and returns the claims it carries.
def decode_refresh_token(
    token: str,
    *,
    secret_key: str,
    expected_role: str | None = None,
) -> RefreshClaims:
    """Return the token's claims, or raise InvalidTokenError.

    The type and role claims are both checked. Without the type check an
    access token would be accepted here, and without the role check a
    patient's refresh token would mint an admin access token.

    The token version is returned rather than checked, because only the
    caller can read the account's current version from the database.
    """
    payload = jwt.decode(
        token,
        secret_key,
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "exp", "iat"]},
    )

    if payload.get("type") != "refresh":
        raise jwt.InvalidTokenError("Not a refresh token")

    if payload.get("role") != expected_role:
        raise jwt.InvalidTokenError("Refresh token role mismatch")

    subject = payload.get("sub")

    if not isinstance(subject, str) or not subject.isdecimal():
        raise jwt.InvalidTokenError("Refresh token subject is not an id")

    subject_id = int(subject)

    if subject_id <= 0:
        raise jwt.InvalidTokenError("Refresh token subject is not an id")

    token_version = payload.get("tv")

    # a token minted before token versioning existed carries no tv and
    # must not be honoured, or the revocation check would be bypassed
    if not isinstance(token_version, int) or isinstance(token_version, bool):
        raise jwt.InvalidTokenError("Refresh token has no version")

    return RefreshClaims(subject_id=subject_id, token_version=token_version)

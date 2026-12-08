"""Refresh token claims and the checks that keep them separate."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from optometry.core.security import (
    REFRESH_TOKEN_EXPIRE_DAYS,
    create_access_token,
    create_admin_access_token,
    create_refresh_token,
    decode_refresh_token,
)

SECRET = "unit-test-secret"


# checks a patient refresh token round-trips to its subject id
def test_patient_refresh_token_round_trip() -> None:
    token = create_refresh_token(
        subject_id=42,
        token_version=3,
        secret_key=SECRET,
    )

    claims = decode_refresh_token(token, secret_key=SECRET)

    assert claims.subject_id == 42
    assert claims.token_version == 3


# checks an admin refresh token carries the role claim
def test_admin_refresh_token_round_trip() -> None:
    token = create_refresh_token(
        subject_id=7,
        token_version=0,
        secret_key=SECRET,
        role="admin",
    )

    claims = decode_refresh_token(
        token,
        secret_key=SECRET,
        expected_role="admin",
    )

    assert claims.subject_id == 7


# checks a patient token cannot be redeemed for admin access
def test_patient_refresh_token_is_rejected_as_admin() -> None:
    token = create_refresh_token(subject_id=42, token_version=0, secret_key=SECRET)

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(token, secret_key=SECRET, expected_role="admin")


# checks an admin token is not accepted on the patient endpoint
def test_admin_refresh_token_is_rejected_as_patient() -> None:
    token = create_refresh_token(
        subject_id=7,
        token_version=0,
        secret_key=SECRET,
        role="admin",
    )

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(token, secret_key=SECRET)


# checks an access token cannot be used where a refresh token belongs
def test_access_token_is_not_a_refresh_token() -> None:
    access = create_access_token(patient_id=42, secret_key=SECRET)

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(access, secret_key=SECRET)


# checks an admin access token is not a refresh token either
def test_admin_access_token_is_not_a_refresh_token() -> None:
    access = create_admin_access_token(admin_id=7, secret_key=SECRET)

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(access, secret_key=SECRET, expected_role="admin")


# checks a token signed with another key is refused
def test_wrong_secret_is_rejected() -> None:
    token = create_refresh_token(subject_id=42, token_version=0, secret_key=SECRET)

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(token, secret_key="a-different-secret")


# checks an expired refresh token is refused
def test_expired_refresh_token_is_rejected() -> None:
    issued = datetime.now(UTC) - timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS + 1)
    token = create_refresh_token(
        subject_id=42,
        token_version=0,
        secret_key=SECRET,
        now=issued,
    )

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_refresh_token(token, secret_key=SECRET)


# checks a refresh token outlives an access token, which is the point
def test_refresh_token_outlives_the_access_token() -> None:
    now = datetime.now(UTC)

    access = jwt.decode(
        create_access_token(patient_id=1, secret_key=SECRET, now=now),
        SECRET,
        algorithms=["HS256"],
    )
    refresh = jwt.decode(
        create_refresh_token(subject_id=1, token_version=0, secret_key=SECRET, now=now),
        SECRET,
        algorithms=["HS256"],
    )

    assert refresh["exp"] > access["exp"]


# checks a tampered subject is refused rather than coerced
@pytest.mark.parametrize("subject", ["abc", "", "-1", "1.5"])
def test_non_numeric_subject_is_rejected(subject: str) -> None:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": subject,
            "tv": 0,
            "iat": now,
            "exp": now + timedelta(days=1),
            "type": "refresh",
        },
        SECRET,
        algorithm="HS256",
    )

    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(token, secret_key=SECRET)


# checks a token predating the version claim is refused outright
def test_refresh_token_without_a_version_is_rejected() -> None:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "42",
            "iat": now,
            "exp": now + timedelta(days=1),
            "type": "refresh",
        },
        SECRET,
        algorithm="HS256",
    )

    # honouring it would let an old token skip the revocation check
    with pytest.raises(jwt.InvalidTokenError):
        decode_refresh_token(token, secret_key=SECRET)


# checks the version is carried through rather than normalised away
def test_refresh_token_carries_its_version() -> None:
    token = create_refresh_token(
        subject_id=42,
        token_version=17,
        secret_key=SECRET,
    )

    assert decode_refresh_token(token, secret_key=SECRET).token_version == 17

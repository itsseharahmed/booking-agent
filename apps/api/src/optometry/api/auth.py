# patient registration and login endpoints.

from typing import Annotated

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from optometry.auth.rate_limit import (
    enforce_login_rate_limit,
    enforce_refresh_rate_limit,
    enforce_register_rate_limit,
)
from optometry.auth.service import authenticate_patient, register_patient
from optometry.core.config import get_jwt_secret_key
from optometry.core.cookies import (
    PATIENT_REFRESH_COOKIE,
    PATIENT_REFRESH_PATH,
    clear_refresh_cookie,
    set_refresh_cookie,
)
from optometry.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from optometry.db.models.patient import Patient
from optometry.db.session import get_db
from optometry.schemas.auth import (
    PatientLogin,
    PatientRead,
    PatientRegister,
    TokenRead,
)

# router for this api module.
router = APIRouter(prefix="/auth", tags=["authentication"])

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/register",
    response_model=PatientRead,
    status_code=201,
    dependencies=[Depends(enforce_register_rate_limit)],
)
# handles the register workflow.
def register(
    payload: PatientRegister,
    db: DbSession,
) -> Patient:
    # calls the service that hashes the password and saves the patient.
    return register_patient(db, payload)


@router.post(
    "/login",
    response_model=TokenRead,
    dependencies=[Depends(enforce_login_rate_limit)],
)
# logs the user in and returns a token.
def login(
    payload: PatientLogin,
    db: DbSession,
    response: Response,
) -> TokenRead:
    # validates the email and password before issuing a token.
    patient = authenticate_patient(db, payload)

    secret_key = get_jwt_secret_key()

    # creates the JWT with the patient id for later requests.
    token = create_access_token(
        patient_id=patient.id,
        secret_key=secret_key,
    )

    # the refresh token survives a page reload; the access token does not
    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=patient.id,
            token_version=patient.token_version,
            secret_key=secret_key,
        ),
        name=PATIENT_REFRESH_COOKIE,
        path=PATIENT_REFRESH_PATH,
    )

    return TokenRead(access_token=token)


@router.post(
    "/refresh",
    response_model=TokenRead,
    dependencies=[Depends(enforce_refresh_rate_limit)],
)
# exchanges the refresh cookie for a new access token.
def refresh(
    db: DbSession,
    response: Response,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokenRead:
    """Issue a new access token from the refresh cookie.

    The frontend calls this once on load, which is what makes a reload
    keep the session. A 401 here is normal for a visitor who has never
    signed in, so the caller treats it as "not logged in" rather than
    as an error.
    """
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or missing refresh token",
    )

    if refresh_token is None:
        raise unauthorized

    try:
        claims = decode_refresh_token(
            refresh_token,
            secret_key=get_jwt_secret_key(),
        )
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc

    patient = db.get(Patient, claims.subject_id)

    if patient is None or not patient.is_active:
        raise unauthorized

    # a sign-out or password change bumps the account's version, which
    # retires every token minted before it
    if claims.token_version != patient.token_version:
        raise unauthorized

    secret_key = get_jwt_secret_key()

    # rotate the cookie so an active session does not expire mid-use
    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=patient.id,
            token_version=patient.token_version,
            secret_key=secret_key,
        ),
        name=PATIENT_REFRESH_COOKIE,
        path=PATIENT_REFRESH_PATH,
    )

    return TokenRead(
        access_token=create_access_token(
            patient_id=patient.id,
            secret_key=secret_key,
        )
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
# clears the refresh cookie and retires the tokens behind it.
def logout(
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> Response:
    """Sign out everywhere and remove the refresh cookie.

    Bumping the account's token version retires every refresh token it
    has issued, so a token copied off the machine stops working
    immediately rather than lasting until it expires. The cost is that
    signing out on one device signs out the others too.

    An unreadable cookie still gets cleared: there is no account to
    retire, and refusing would leave a dead cookie in the browser.
    """
    # the header has to go on the response that is actually returned,
    # so build it here rather than mutating an injected one
    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    clear_refresh_cookie(
        response,
        name=PATIENT_REFRESH_COOKIE,
        path=PATIENT_REFRESH_PATH,
    )

    if refresh_token is None:
        return response

    try:
        claims = decode_refresh_token(
            refresh_token,
            secret_key=get_jwt_secret_key(),
        )
    except jwt.InvalidTokenError:
        return response

    patient = db.get(Patient, claims.subject_id)

    if patient is not None:
        patient.token_version += 1
        db.commit()

    return response

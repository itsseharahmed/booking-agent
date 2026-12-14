# patient registration and login endpoints.

import logging
from typing import Annotated

import jwt
from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from optometry.auth.dependencies import get_current_patient
from optometry.auth.password_change import PasswordChangeError, change_password
from optometry.auth.password_reset import (
    ResetTokenError,
    issue_patient_reset_token,
    reset_patient_password,
)
from optometry.auth.rate_limit import (
    enforce_login_rate_limit,
    enforce_password_reset_rate_limit,
    enforce_refresh_rate_limit,
    enforce_register_rate_limit,
    get_auth_redis,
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
from optometry.notifications.email import (
    EmailDeliveryError,
    EmailSender,
    get_email_sender,
)
from optometry.notifications.messages import patient_password_reset
from optometry.schemas.auth import (
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    PatientLogin,
    PatientRead,
    PatientRegister,
    TokenRead,
)

logger = logging.getLogger(__name__)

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


@router.post(
    "/password-reset",
    status_code=status.HTTP_202_ACCEPTED,
)
# emails a reset link if the address belongs to an active patient.
def request_password_reset(
    payload: PasswordResetRequest,
    db: DbSession,
    request: Request,
    redis_client: Annotated[Redis, Depends(get_auth_redis)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> Response:
    """Always answer 202, whether or not the address has an account.

    Any difference in the response would turn this endpoint into an
    account lookup: an attacker could enumerate which of a list of
    addresses are registered patients. The caller is told only that a
    request was accepted.
    """
    enforce_password_reset_rate_limit(request, redis_client, payload.email)

    # must match login exactly: an address login accepts has to be one
    # reset accepts, or a patient can sign in but never recover access
    email = str(payload.email).strip().lower()
    patient = db.scalar(select(Patient).where(func.lower(Patient.email) == email))

    # the email check never fails after an email match; it is here so the
    # type checker knows patient.email is a string below
    if patient is None or not patient.is_active or patient.email is None:
        # the response stays 202 so callers cannot probe for accounts, but
        # the server log is trusted and should say what happened; the
        # address is left out because it may belong to nobody
        logger.info("Password reset requested; no active patient matched")
        return Response(status_code=status.HTTP_202_ACCEPTED)

    raw_token = issue_patient_reset_token(db, patient)
    db.commit()

    try:
        email_sender.send(patient_password_reset(to=patient.email, raw_token=raw_token))

    except EmailDeliveryError:
        # the token is already stored, so a retry by the patient
        # supersedes it; surfacing this would leak the account
        logger.exception("Could not send a reset email to patient %s", patient.id)

    else:
        logger.info("Password reset link issued to patient %s", patient.id)

    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
# redeems a reset link and sets the new password.
def confirm_password_reset(
    payload: PasswordResetConfirm,
    db: DbSession,
) -> Response:
    """Set the new password and sign the patient out everywhere.

    Every failure returns the same 400, so a caller cannot tell an
    unknown token from an expired or already-used one.
    """
    try:
        reset_patient_password(db, payload.token, payload.password)

    except ResetTokenError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()

    # the browser's refresh cookie is already dead because the account's
    # token version moved; clearing it saves a pointless refresh call
    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    clear_refresh_cookie(
        response,
        name=PATIENT_REFRESH_COOKIE,
        path=PATIENT_REFRESH_PATH,
    )

    return response



@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    # shares the login limit: a wrong current password is a login guess
    dependencies=[Depends(enforce_login_rate_limit)],
)
# changes a signed-in patient's password and signs out their other devices.
def change_patient_password(
    payload: PasswordChange,
    db: DbSession,
    patient: Annotated[Patient, Depends(get_current_patient)],
) -> Response:
    try:
        change_password(
            patient,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except PasswordChangeError as exc:
        # nothing has been written when this is raised, so there is
        # nothing to roll back
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()
    logger.info("Patient %s changed their password", patient.id)

    # the version bump retired this device's cookie too; replace it so
    # changing the password does not sign the patient out here
    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=patient.id,
            token_version=patient.token_version,
            secret_key=get_jwt_secret_key(),
        ),
        name=PATIENT_REFRESH_COOKIE,
        path=PATIENT_REFRESH_PATH,
    )

    return response
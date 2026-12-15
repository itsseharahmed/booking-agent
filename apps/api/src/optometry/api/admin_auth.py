# administrator login endpoint.

import logging
from typing import Annotated

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import get_current_admin
from optometry.auth.admin_service import authenticate_admin
from optometry.auth.password_change import PasswordChangeError, change_password
from optometry.auth.password_reset import (
    ResetTokenError,
    issue_admin_reset_token,
    reset_admin_password,
)
from optometry.auth.rate_limit import (
    enforce_admin_login_rate_limit,
    enforce_password_reset_rate_limit,
    enforce_refresh_rate_limit,
    get_auth_redis,
)
from optometry.core.config import get_jwt_secret_key
from optometry.core.cookies import (
    ADMIN_REFRESH_COOKIE,
    ADMIN_REFRESH_PATH,
    clear_refresh_cookie,
    set_refresh_cookie,
)
from optometry.core.security import (
    create_admin_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from optometry.db.models.admin import Admin
from optometry.db.session import get_db
from optometry.notifications.email import (
    EmailDeliveryError,
    EmailSender,
    get_email_sender,
)
from optometry.notifications.messages import admin_password_reset
from optometry.schemas.admin import AdminLogin
from optometry.schemas.auth import (
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    TokenRead,
)

logger = logging.getLogger(__name__)

# the role claim that separates an admin refresh token from a patient one
ADMIN_ROLE = "admin"

# router for this api module.
router = APIRouter(prefix="/admin/auth", tags=["admin-authentication"])

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/login",
    response_model=TokenRead,
    dependencies=[Depends(enforce_admin_login_rate_limit)],
)
# logs the user in and returns a token.
def login(
    payload: AdminLogin,
    db: DbSession,
    response: Response,
) -> TokenRead:
    # validate the supplied admin credentials against the configured auth service.
    admin = authenticate_admin(db, payload)

    secret_key = get_jwt_secret_key()

    # issue a JWT containing the authenticated admin ID for downstream authorization checks.
    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=secret_key,
    )

    # the refresh token survives a page reload; the access token does not
    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=admin.id,
            token_version=admin.token_version,
            secret_key=secret_key,
            role=ADMIN_ROLE,
        ),
        name=ADMIN_REFRESH_COOKIE,
        path=ADMIN_REFRESH_PATH,
    )

    return TokenRead(access_token=token)


@router.post(
    "/refresh",
    response_model=TokenRead,
    dependencies=[Depends(enforce_refresh_rate_limit)],
)
# exchanges the admin refresh cookie for a new access token.
def refresh(
    db: DbSession,
    response: Response,
    admin_refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokenRead:
    """Issue a new admin access token from the refresh cookie.

    The role claim is checked inside decode_refresh_token, so a
    patient's refresh token cannot be presented here to obtain admin
    access.
    """
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or missing refresh token",
    )

    if admin_refresh_token is None:
        raise unauthorized

    try:
        claims = decode_refresh_token(
            admin_refresh_token,
            secret_key=get_jwt_secret_key(),
            expected_role=ADMIN_ROLE,
        )
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc

    admin = db.get(Admin, claims.subject_id)

    if admin is None or not admin.is_active:
        raise unauthorized

    # a sign-out or password change bumps the account's version, which
    # retires every token minted before it
    if claims.token_version != admin.token_version:
        raise unauthorized

    secret_key = get_jwt_secret_key()

    # rotate the cookie so an active session does not expire mid-use
    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=admin.id,
            token_version=admin.token_version,
            secret_key=secret_key,
            role=ADMIN_ROLE,
        ),
        name=ADMIN_REFRESH_COOKIE,
        path=ADMIN_REFRESH_PATH,
    )

    return TokenRead(
        access_token=create_admin_access_token(
            admin_id=admin.id,
            secret_key=secret_key,
        )
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
# clears the admin refresh cookie and retires the tokens behind it.
def logout(
    db: DbSession,
    admin_refresh_token: Annotated[str | None, Cookie()] = None,
) -> Response:
    """Sign out everywhere and remove the admin refresh cookie.

    This matters more for admins than for patients: a clinic front desk
    is a shared machine, and signing out has to actually end the
    session rather than only hiding it.
    """
    # the header has to go on the response that is actually returned,
    # so build it here rather than mutating an injected one
    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    clear_refresh_cookie(
        response,
        name=ADMIN_REFRESH_COOKIE,
        path=ADMIN_REFRESH_PATH,
    )

    if admin_refresh_token is None:
        return response

    try:
        claims = decode_refresh_token(
            admin_refresh_token,
            secret_key=get_jwt_secret_key(),
            expected_role=ADMIN_ROLE,
        )
    except jwt.InvalidTokenError:
        return response

    admin = db.get(Admin, claims.subject_id)

    if admin is not None:
        admin.token_version += 1
        db.commit()

    return response


@router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
# emails a reset link if the address belongs to an active admin.
def request_admin_password_reset(
    payload: PasswordResetRequest,
    db: DbSession,
    request: Request,
    redis_client: Annotated[Redis, Depends(get_auth_redis)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> Response:
    """Always answer 202, whether or not the address is an admin.

    Telling a caller which addresses are administrators would hand them
    the shortlist worth attacking.
    """
    enforce_password_reset_rate_limit(request, redis_client, payload.email)

    # must match admin login exactly, for the same reason as the patient
    # endpoint: an address that signs in has to be one that can reset
    email = str(payload.email).strip().lower()
    admin = db.scalar(select(Admin).where(func.lower(Admin.email) == email))

    if admin is None or not admin.is_active:
        logger.info("Admin password reset requested; no active admin matched")
        return Response(status_code=status.HTTP_202_ACCEPTED)

    raw_token = issue_admin_reset_token(db, admin)
    db.commit()

    try:
        email_sender.send(admin_password_reset(to=admin.email, raw_token=raw_token))

    except EmailDeliveryError:
        logger.exception("Could not send a reset email to admin %s", admin.id)

    else:
        logger.info("Password reset link issued to admin %s", admin.id)

    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
# redeems an admin reset link and sets the new password.
def confirm_admin_password_reset(
    payload: PasswordResetConfirm,
    db: DbSession,
) -> Response:
    """Set the new password and sign the admin out everywhere."""
    try:
        reset_admin_password(db, payload.token, payload.password)

    except ResetTokenError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()

    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    clear_refresh_cookie(
        response,
        name=ADMIN_REFRESH_COOKIE,
        path=ADMIN_REFRESH_PATH,
    )

    return response


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    # shares the login limit: a wrong current password is a login guess
    dependencies=[Depends(enforce_admin_login_rate_limit)],
)
# changes a signed-in admin's password and signs out their other devices.
def change_admin_password(
    payload: PasswordChange,
    db: DbSession,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> Response:
    try:
        change_password(
            admin,
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except PasswordChangeError as exc:
        # nothing has been written when this is raised, so there is
        # nothing to roll back
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()
    logger.info("Admin %s changed their password", admin.id)

    # the version bump retired this device's cookie too; replace it so
    # changing the password does not sign the admin out here
    response = Response(status_code=status.HTTP_204_NO_CONTENT)

    set_refresh_cookie(
        response,
        create_refresh_token(
            subject_id=admin.id,
            token_version=admin.token_version,
            secret_key=get_jwt_secret_key(),
            role=ADMIN_ROLE,
        ),
        name=ADMIN_REFRESH_COOKIE,
        path=ADMIN_REFRESH_PATH,
    )

    return response

"""Refresh cookie handling.

The refresh token is the one credential the browser stores, so it never
goes anywhere JavaScript can read it. httpOnly keeps it out of reach of
any script on the page, which is the whole reason it is not in
localStorage.

Patients and admins get separate cookie names and separate paths. The
paths mean the browser only sends each cookie to the endpoints that use
it, and the separation lets one browser hold both sessions without
either overwriting the other.
"""

from fastapi import Response

from optometry.core.config import get_cookie_samesite, get_cookie_secure
from optometry.core.security import REFRESH_TOKEN_EXPIRE_DAYS

PATIENT_REFRESH_COOKIE = "refresh_token"
PATIENT_REFRESH_PATH = "/auth"

ADMIN_REFRESH_COOKIE = "admin_refresh_token"
ADMIN_REFRESH_PATH = "/admin/auth"

REFRESH_COOKIE_MAX_AGE = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60


# stores the refresh token in a cookie the page cannot read.
def set_refresh_cookie(
    response: Response,
    token: str,
    *,
    name: str,
    path: str,
) -> None:
    response.set_cookie(
        key=name,
        value=token,
        max_age=REFRESH_COOKIE_MAX_AGE,
        path=path,
        httponly=True,
        secure=get_cookie_secure(),
        samesite=get_cookie_samesite(),  # type: ignore[arg-type]
    )


# removes the refresh cookie on sign out.
def clear_refresh_cookie(
    response: Response,
    *,
    name: str,
    path: str,
) -> None:
    # the attributes have to match the ones used to set it or the
    # browser keeps the original cookie alongside the deletion
    response.delete_cookie(
        key=name,
        path=path,
        httponly=True,
        secure=get_cookie_secure(),
        samesite=get_cookie_samesite(),  # type: ignore[arg-type]
    )

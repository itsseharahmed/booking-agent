"""Rate limiting for unauthenticated authentication endpoints.

These endpoints are reachable by anyone, so the counter is keyed on the
caller's address rather than on an account.
"""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from redis import Redis

from optometry.cache.rate_limit import (
    RateLimitUnavailableError,
    consume_rate_limit,
)
from optometry.cache.redis_client import get_shared_redis_client

logger = logging.getLogger(__name__)

LOGIN_SCOPE = "auth-login"
LOGIN_LIMIT = 10
LOGIN_WINDOW_SECONDS = 60

REGISTER_SCOPE = "auth-register"
REGISTER_LIMIT = 5
REGISTER_WINDOW_SECONDS = 60

ADMIN_LOGIN_SCOPE = "admin-auth-login"
ADMIN_LOGIN_LIMIT = 5
ADMIN_LOGIN_WINDOW_SECONDS = 60

# refresh is cheap but it mints access tokens, so it is not unlimited.
# The ceiling is high because every open tab refreshes on load.
REFRESH_SCOPE = "auth-refresh"
REFRESH_LIMIT = 30
REFRESH_WINDOW_SECONDS = 60

UNKNOWN_CLIENT = "unknown"


# provides redis for authentication rate limiting
def get_auth_redis() -> Redis:
    return get_shared_redis_client()


AuthRedis = Annotated[Redis, Depends(get_auth_redis)]


def client_identity(request: Request) -> str:
    """Identify the caller by network address.

    Deliberately ignores X-Forwarded-For: a caller can set that header
    freely, so trusting it would hand an attacker an unlimited supply of
    identities. Behind a reverse proxy this must be revisited together
    with a trusted-proxy configuration.
    """
    if request.client is None:
        return UNKNOWN_CLIENT

    return request.client.host or UNKNOWN_CLIENT


def _enforce(
    request: Request,
    client: Redis,
    *,
    scope: str,
    limit: int,
    window_seconds: int,
) -> None:
    try:
        allowed, retry_after = consume_rate_limit(
            client,
            scope=scope,
            identity=client_identity(request),
            limit=limit,
            window_seconds=window_seconds,
        )

    except RateLimitUnavailableError:
        # fail open: a cache outage must not lock every patient out of
        # their account. The chat limiter fails closed instead, because
        # there the risk is unbounded spend rather than lost access.
        logger.warning("Auth rate limiter unavailable; allowing request")
        return

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )


# limits patient login attempts per caller
def enforce_login_rate_limit(request: Request, client: AuthRedis) -> None:
    _enforce(
        request,
        client,
        scope=LOGIN_SCOPE,
        limit=LOGIN_LIMIT,
        window_seconds=LOGIN_WINDOW_SECONDS,
    )


# limits account creation per caller
def enforce_register_rate_limit(request: Request, client: AuthRedis) -> None:
    _enforce(
        request,
        client,
        scope=REGISTER_SCOPE,
        limit=REGISTER_LIMIT,
        window_seconds=REGISTER_WINDOW_SECONDS,
    )


# limits admin login attempts per caller
def enforce_admin_login_rate_limit(
    request: Request,
    client: AuthRedis,
) -> None:
    _enforce(
        request,
        client,
        scope=ADMIN_LOGIN_SCOPE,
        limit=ADMIN_LOGIN_LIMIT,
        window_seconds=ADMIN_LOGIN_WINDOW_SECONDS,
    )


# limits access-token minting per caller
def enforce_refresh_rate_limit(request: Request, client: AuthRedis) -> None:
    _enforce(
        request,
        client,
        scope=REFRESH_SCOPE,
        limit=REFRESH_LIMIT,
        window_seconds=REFRESH_WINDOW_SECONDS,
    )

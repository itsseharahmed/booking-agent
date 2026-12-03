"""Service metadata, liveness and readiness endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from optometry.cache.redis_client import get_shared_redis_client, redis_is_available
from optometry.db.session import get_db

router = APIRouter(tags=["system"])


# provides redis for the readiness probe
def get_readiness_redis() -> Redis:
    return get_shared_redis_client()


DbSession = Annotated[Session, Depends(get_db)]
ReadinessRedis = Annotated[Redis, Depends(get_readiness_redis)]


# reports whether the database answers a trivial query
def database_is_available(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return False

    return True


@router.get("/")
# returns the landing-page response for the api.
def home() -> dict[str, str]:
    return {
        "message": "Optometry Booking Agent API",
        "status": "running",
        "docs": "/docs",
    }


@router.get("/health")
# checks whether the service is healthy.
def health_check() -> dict[str, str]:
    # report whether api process is running
    return {
        "status": "ok",
        "service": "optometry-booking-api",
    }


@router.get("/health/ready")
# checks whether the service can serve requests that need its dependencies
def readiness_check(db: DbSession, cache: ReadinessRedis) -> JSONResponse:
    database_ok = database_is_available(db)
    cache_ok = redis_is_available(cache)
    ready = database_ok and cache_ok

    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "unavailable",
            "service": "optometry-booking-api",
            "database": "ok" if database_ok else "unavailable",
            "cache": "ok" if cache_ok else "unavailable",
        },
    )

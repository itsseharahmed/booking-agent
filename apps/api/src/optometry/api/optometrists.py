# API endpoints for managing optometrists.

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.audit.service import admin_actor, optometrist_name, record_event
from optometry.auth.admin_dependencies import (
    ensure_clinic_access,
    get_current_admin,
    require_clinic_access,
    require_owner,
)
from optometry.cache.admin_invalidation import invalidate_admin_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.catalog.deletion import (
    DeletionBlocked,
    delete_optometrist,
    get_live,
)
from optometry.db.models.admin import Admin
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.session import get_db
from optometry.schemas.optometrist import (
    OptometristCreate,
    OptometristRead,
    OptometristUpdate,
)
from optometry.schemas.optometrist_clinic import (
    OptometristClinicCreate,
    OptometristClinicRead,
)

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]

# router for this api module.
router = APIRouter(prefix="/optometrists", tags=["Optometrists"])

# provides redis for administrative cache invalidation
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]


@router.post(
    "",
    response_model=OptometristRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_owner)],
)
# creates a new optometrist.
def create_optometrist(
    payload: OptometristCreate, db: DbSession, redis_client: RedisClient
) -> Optometrist:
    """Create an optometrist."""

    optometrist = Optometrist(**payload.model_dump())

    db.add(optometrist)
    db.commit()
    # invalidate availability for the affected optometrist
    invalidate_admin_availability(
        redis_client,
        optometrist_id=optometrist.id,
    )
    db.refresh(optometrist)

    return optometrist


@router.get("", response_model=list[OptometristRead])
# lists all optometrists records.
def list_optometrists(
    db: DbSession,
) -> list[Optometrist]:
    """Retrieve optometrists ordered by ID."""

    # deleted optometrists are gone for everyone; only their past
    # appointments still refer to them
    statement = (
        select(Optometrist)
        .where(Optometrist.deleted_at.is_(None))
        .order_by(Optometrist.id)
    )

    return list(db.scalars(statement).all())


@router.post(
    "/{optometrist_id}/clinics",
    response_model=OptometristClinicRead,
    status_code=status.HTTP_201_CREATED,
)
# handles the assign optometrist to clinic workflow.
def assign_optometrist_to_clinic(
    optometrist_id: int,
    payload: OptometristClinicCreate,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> OptometristClinic:
    """Assign an existing optometrist to an existing clinic.

    Staff may assign any doctor, but only to a clinic they manage.
    """

    # the clinic arrives in the body, so it is checked here rather than
    # by a path dependency
    ensure_clinic_access(db, admin, payload.clinic_id)

    optometrist = get_live(db, Optometrist, optometrist_id)

    if optometrist is None:
        raise HTTPException(
            status_code=404,
            detail="Optometrist not found",
        )

    clinic = get_live(db, Clinic, payload.clinic_id)

    if clinic is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found",
        )

    if not clinic.is_active:
        raise HTTPException(
            status_code=409,
            detail="Cannot assign optometrist to an inactive clinic",
        )

    existing_assignment = db.get(
        OptometristClinic,
        (optometrist_id, payload.clinic_id),
    )

    if existing_assignment is not None:
        raise HTTPException(
            status_code=409,
            detail="Optometrist is already assigned to this clinic",
        )

    assignment = OptometristClinic(
        optometrist_id=optometrist_id,
        clinic_id=payload.clinic_id,
    )

    db.add(assignment)
    db.commit()
    # invalidate availability for the affected optometrist
    invalidate_admin_availability(
        redis_client,
        optometrist_id=optometrist_id,
    )
    return assignment


@router.get(
    "/{optometrist_id}/clinics",
    response_model=list[OptometristClinicRead],
)
# lists the clinics an optometrist is assigned to.
def list_optometrist_clinics(
    optometrist_id: int,
    db: DbSession,
) -> list[OptometristClinic]:
    """Return every clinic assignment for this optometrist."""

    optometrist = get_live(db, Optometrist, optometrist_id)

    if optometrist is None:
        raise HTTPException(
            status_code=404,
            detail="Optometrist not found",
        )

    # an assignment to a deleted clinic can survive for its history, but
    # it is not one to show
    statement = (
        select(OptometristClinic)
        .join(Clinic, Clinic.id == OptometristClinic.clinic_id)
        .where(
            OptometristClinic.optometrist_id == optometrist_id,
            Clinic.deleted_at.is_(None),
        )
        .order_by(OptometristClinic.clinic_id)
    )

    return list(db.scalars(statement).all())


@router.delete(
    "/{optometrist_id}/clinics/{clinic_id}",
    status_code=204,
    dependencies=[Depends(require_clinic_access)],
)
# removes an optometrist's assignment to a clinic.
def unassign_optometrist_from_clinic(
    optometrist_id: int,
    clinic_id: int,
    db: DbSession,
    redis_client: RedisClient,
) -> Response:
    """Remove a clinic assignment, unless shifts still depend on it."""

    assignment = db.get(
        OptometristClinic,
        (optometrist_id, clinic_id),
    )

    if assignment is None:
        raise HTTPException(
            status_code=404,
            detail="Optometrist is not assigned to this clinic",
        )

    # working_schedules references the assignment, so the shifts have to
    # go first; removing them here would silently delete the doctor's hours
    try:
        with db.begin_nested():
            db.delete(assignment)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Remove the shifts at this clinic before unassigning",
        ) from exc

    db.commit()
    # invalidate availability for the affected optometrist
    invalidate_admin_availability(
        redis_client,
        optometrist_id=optometrist_id,
    )
    return Response(status_code=204)


@router.patch(
    "/{optometrist_id}",
    response_model=OptometristRead,
)
# updates the optometrist record.
def update_optometrist(
    optometrist_id: int,
    payload: OptometristUpdate,
    db: DbSession,
    redis_client: RedisClient,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Optometrist:
    # a deleted optometrist cannot be edited or switched back on
    optometrist = get_live(db, Optometrist, optometrist_id)

    if optometrist is None:
        raise HTTPException(status_code=404, detail="Optometrist not found")

    was_active = optometrist.is_active

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(optometrist, field, value)

    # only turning an optometrist on or off is recorded: it opens or
    # removes every one of their slots at once
    if optometrist.is_active != was_active:
        state = "activated" if optometrist.is_active else "deactivated"

        record_event(
            db,
            actor=admin_actor(owner),
            action=f"optometrist.{state}",
            entity_type="optometrist",
            entity_id=optometrist.id,
            summary=f"{state.capitalize()} {optometrist_name(optometrist)}",
            details={"is_active": optometrist.is_active},
        )

    db.commit()
    # invalidate availability for the affected optometrist
    invalidate_admin_availability(
        redis_client,
        optometrist_id=optometrist_id,
    )
    db.refresh(optometrist)
    return optometrist


@router.delete(
    "/{optometrist_id}",
    status_code=204,
)
# deletes an optometrist with no upcoming appointments; owner only.
def remove_optometrist(
    optometrist_id: int,
    db: DbSession,
    redis_client: RedisClient,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Response:
    optometrist = get_live(db, Optometrist, optometrist_id)

    if optometrist is None:
        raise HTTPException(status_code=404, detail="Optometrist not found")

    try:
        delete_optometrist(db, optometrist, admin=owner, now=datetime.now(UTC))
    except DeletionBlocked as exc:
        # nothing has been written when this is raised
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    db.commit()
    # invalidate availability for the affected optometrist
    invalidate_admin_availability(
        redis_client,
        optometrist_id=optometrist_id,
    )
    return Response(status_code=204)

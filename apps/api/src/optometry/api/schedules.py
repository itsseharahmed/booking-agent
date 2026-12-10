# API endpoints for weekly working schedules.

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import ensure_clinic_access, get_current_admin
from optometry.cache.admin_invalidation import invalidate_admin_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.admin import Admin
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.schemas.working_schedule import (
    WorkingScheduleCreate,
    WorkingScheduleRead,
    WorkingScheduleUpdate,
)

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]

# router for this api module.
router = APIRouter(prefix="/schedules", tags=["Schedules"])

# provides redis for administrative cache invalidation
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]


@router.post(
    "",
    response_model=WorkingScheduleRead,
    status_code=status.HTTP_201_CREATED,
)
# creates a new schedule.
def create_schedule(
    payload: WorkingScheduleCreate,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> WorkingSchedule:
    """Create a weekly shift at an assigned clinic."""

    ensure_clinic_access(db, admin, payload.clinic_id)

    assignment = db.get(
        OptometristClinic,
        (payload.optometrist_id, payload.clinic_id),
    )

    if assignment is None:
        raise HTTPException(
            status_code=422,
            detail="Optometrist is not assigned to this clinic",
        )

    schedule = WorkingSchedule(**payload.model_dump())

    db.add(schedule)

    try:
        db.commit()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Schedule conflicts with an existing shift",
        ) from exc
    # invalidate availability for the doctor's schedules
    invalidate_admin_availability(
        redis_client,
        optometrist_id=schedule.optometrist_id,
    )
    db.refresh(schedule)

    return schedule


@router.get("", response_model=list[WorkingScheduleRead])
# lists all schedules records.
def list_schedules(
    db: DbSession,
    optometrist_id: int | None = None,
    clinic_id: int | None = None,
    active_only: bool = False,
) -> list[WorkingSchedule]:
    """List weekly shifts, optionally filtered."""

    query = select(WorkingSchedule)

    if optometrist_id is not None:
        query = query.where(WorkingSchedule.optometrist_id == optometrist_id)

    if clinic_id is not None:
        query = query.where(WorkingSchedule.clinic_id == clinic_id)

    if active_only:
        query = query.where(WorkingSchedule.is_active.is_(True))

    query = query.order_by(
        WorkingSchedule.day_of_week,
        WorkingSchedule.start_time,
        WorkingSchedule.id,
    )

    return list(db.scalars(query).all())


@router.patch(
    "/{schedule_id}",
    response_model=WorkingScheduleRead,
)
# updates the schedule record.
def update_schedule(
    schedule_id: int,
    payload: WorkingScheduleUpdate,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> WorkingSchedule:
    """Update a shift while preserving scheduling constraints."""

    schedule = db.get(WorkingSchedule, schedule_id)

    if schedule is None:
        raise HTTPException(
            status_code=404,
            detail="Schedule not found",
        )

    changes = payload.model_dump(exclude_unset=True)

    new_clinic_id = changes.get("clinic_id", schedule.clinic_id)

    # moving a shift needs access at both ends, or staff could pull a
    # shift out of a clinic they do not manage, or push one into it
    ensure_clinic_access(db, admin, schedule.clinic_id)
    ensure_clinic_access(db, admin, new_clinic_id)

    new_start = changes.get("start_time", schedule.start_time)
    new_end = changes.get("end_time", schedule.end_time)

    if new_start >= new_end:
        raise HTTPException(
            status_code=422,
            detail="End time must be after start time",
        )

    if new_clinic_id != schedule.clinic_id:
        assignment = db.get(
            OptometristClinic,
            (schedule.optometrist_id, new_clinic_id),
        )

        if assignment is None:
            raise HTTPException(
                status_code=422,
                detail="Optometrist is not assigned to this clinic",
            )

    for field_name, value in changes.items():
        setattr(schedule, field_name, value)

    try:
        db.commit()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Schedule conflicts with an existing shift",
        ) from exc
    # invalidate availability for the doctor's schedules
    invalidate_admin_availability(
        redis_client,
        optometrist_id=schedule.optometrist_id,
    )
    db.refresh(schedule)
    return schedule


@router.delete(
    "/{schedule_id}",
    status_code=204,
)
# deletes the schedule record.
def delete_schedule(
    schedule_id: int,
    db: DbSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> Response:
    schedule = db.get(WorkingSchedule, schedule_id)

    if schedule is None:
        raise HTTPException(
            status_code=404,
            detail="Working schedule not found",
        )

    ensure_clinic_access(db, admin, schedule.clinic_id)

    db.delete(schedule)
    db.commit()
    # invalidate availability for the doctor's schedules
    invalidate_admin_availability(
        redis_client,
        optometrist_id=schedule.optometrist_id,
    )

    return Response(status_code=204)

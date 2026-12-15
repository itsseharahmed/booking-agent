# API endpoints for weekly working schedules.

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.audit.service import (
    admin_actor,
    describe_shift,
    field_changes,
    record_event,
    shift_fields,
)
from optometry.auth.admin_dependencies import ensure_clinic_access, get_current_admin
from optometry.cache.admin_invalidation import invalidate_admin_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.catalog.deletion import get_live
from optometry.db.models.admin import Admin
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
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


# the assignment, unless it is missing or either side has been deleted; a
# deleted record can keep an assignment for its past appointments, but
# must never get a new shift through it
def _usable_assignment(
    db: Session,
    optometrist_id: int,
    clinic_id: int,
) -> OptometristClinic | None:
    if get_live(db, Optometrist, optometrist_id) is None:
        return None

    if get_live(db, Clinic, clinic_id) is None:
        return None

    return db.get(OptometristClinic, (optometrist_id, clinic_id))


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

    assignment = _usable_assignment(db, payload.optometrist_id, payload.clinic_id)

    if assignment is None:
        raise HTTPException(
            status_code=422,
            detail="Optometrist is not assigned to this clinic",
        )

    schedule = WorkingSchedule(**payload.model_dump())

    db.add(schedule)

    # flush, not commit: the conflict checks run here, and the shift needs
    # its id before the audit record is written in the same transaction
    try:
        db.flush()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Schedule conflicts with an existing shift",
        ) from exc

    record_event(
        db,
        actor=admin_actor(admin),
        action="schedule.created",
        entity_type="schedule",
        entity_id=schedule.id,
        clinic_id=schedule.clinic_id,
        summary=f"Added a shift: {describe_shift(db, schedule)}",
        details=shift_fields(schedule),
    )

    db.commit()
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
        assignment = _usable_assignment(db, schedule.optometrist_id, new_clinic_id)

        if assignment is None:
            raise HTTPException(
                status_code=422,
                detail="Optometrist is not assigned to this clinic",
            )

    # read before the change, so the record can say what it was
    before = shift_fields(schedule)
    before_text = describe_shift(db, schedule)

    for field_name, value in changes.items():
        setattr(schedule, field_name, value)

    # flush, not commit: the conflict checks run here, before anything
    # is recorded
    try:
        db.flush()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Schedule conflicts with an existing shift",
        ) from exc

    changed = field_changes(before, shift_fields(schedule))

    # saving a shift unchanged is not worth a record
    if changed:
        record_event(
            db,
            actor=admin_actor(admin),
            action="schedule.updated",
            entity_type="schedule",
            entity_id=schedule.id,
            # where the shift is now; a move between clinics keeps the
            # old clinic in details
            clinic_id=schedule.clinic_id,
            summary=(
                f"Changed a shift: {before_text} → {describe_shift(db, schedule)}"
            ),
            details={"changes": changed},
        )

    db.commit()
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

    # recorded before the delete, while the shift can still be described
    record_event(
        db,
        actor=admin_actor(admin),
        action="schedule.deleted",
        entity_type="schedule",
        entity_id=schedule.id,
        clinic_id=schedule.clinic_id,
        summary=f"Removed a shift: {describe_shift(db, schedule)}",
        details=shift_fields(schedule),
    )

    db.delete(schedule)
    db.commit()
    # invalidate availability for the doctor's schedules
    invalidate_admin_availability(
        redis_client,
        optometrist_id=schedule.optometrist_id,
    )

    return Response(status_code=204)

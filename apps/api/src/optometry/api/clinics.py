# API endpoints for managing optometry clinic locations.

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.audit.service import (
    admin_actor,
    describe_changes,
    field_changes,
    record_event,
)
from optometry.auth.admin_dependencies import require_clinic_access, require_owner
from optometry.cache.admin_invalidation import invalidate_admin_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.admin import ADMIN_ROLE_OWNER, Admin
from optometry.db.models.clinic import Clinic
from optometry.db.session import get_db
from optometry.schemas.clinic import (
    ClinicAppointmentPriceUpdate,
    ClinicCreate,
    ClinicRead,
    ClinicUpdate,
)

# router for this api module.
router = APIRouter(prefix="/clinics", tags=["Clinics"])

# fastAPI injects a database session into each endpoint.
DatabaseSession = Annotated[Session, Depends(get_db)]

# provides redis for administrative cache invalidation
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]


@router.post(
    "",
    response_model=ClinicRead,
    status_code=status.HTTP_201_CREATED,
)
# creates a new clinic; owner only, since it widens the practice.
def create_clinic(
    clinic_data: ClinicCreate,
    db: DatabaseSession,
    redis_client: RedisClient,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Clinic:
    """Create a clinic and persist it to PostgreSQL."""
    clinic = Clinic(**clinic_data.model_dump())

    db.add(clinic)
    # the id is needed for the audit record, saved in the same commit
    db.flush()

    record_event(
        db,
        actor=admin_actor(owner),
        action="clinic.created",
        entity_type="clinic",
        entity_id=clinic.id,
        clinic_id=clinic.id,
        summary=f"Added clinic {clinic.name}",
        details={"name": clinic.name, "city": clinic.city},
    )

    db.commit()
    # invalidate availability after the clinic change is committed
    invalidate_admin_availability(
        redis_client,
        clinic_id=clinic.id,
    )
    db.refresh(clinic)

    return clinic


@router.get("", response_model=list[ClinicRead])
# lists all clinics records.
def list_clinics(
    db: DatabaseSession,
    active_only: bool = False,
) -> list[Clinic]:
    """Return all clinics, optionally filtering for active locations."""

    statement = select(Clinic)

    # exclude inactive clinics when requested.
    if active_only:
        statement = statement.where(Clinic.is_active.is_(True))

    # keep results ordered consistently by clinic ID.
    statement = statement.order_by(Clinic.id)

    return list(db.scalars(statement).all())


@router.get("/{clinic_id}", response_model=ClinicRead)
# loads the clinic record.
def get_clinic(clinic_id: int, db: DatabaseSession) -> Clinic:
    """Retrieve a clinic by ID or return a 404 response."""
    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinic not found",
        )

    return clinic


@router.patch(
    "/{clinic_id}/appointment-price",
    response_model=ClinicRead,
)
# updates the clinic appointment price; owner only, since it is a
# business decision rather than clinic upkeep.
def update_clinic_appointment_price(
    clinic_id: int,
    payload: ClinicAppointmentPriceUpdate,
    db: Annotated[Session, Depends(get_db)],
    redis_client: RedisClient,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Clinic:
    """Update the standard price for every appointment at a clinic."""

    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found",
        )

    old_price = clinic.appointment_price
    clinic.appointment_price = payload.appointment_price

    # saving the same price again is not a change worth a record
    if old_price != payload.appointment_price:
        record_event(
            db,
            actor=admin_actor(owner),
            action="clinic.price_changed",
            entity_type="clinic",
            entity_id=clinic.id,
            clinic_id=clinic.id,
            summary=(
                f"Changed the appointment price at {clinic.name} from "
                f"${old_price} to ${payload.appointment_price}"
            ),
            details={"from": old_price, "to": payload.appointment_price},
        )

    db.commit()
    # invalidate availability after the clinic change is committed
    invalidate_admin_availability(
        redis_client,
        clinic_id=clinic_id,
    )
    db.refresh(clinic)

    return clinic


@router.patch(
    "/{clinic_id}",
    response_model=ClinicRead,
)
# updates the clinic record; staff may edit the clinics they manage.
def update_clinic(
    clinic_id: int,
    payload: ClinicUpdate,
    db: DatabaseSession,
    redis_client: RedisClient,
    admin: Annotated[Admin, Depends(require_clinic_access)],
) -> Clinic:
    changes = payload.model_dump(exclude_unset=True)

    # closing a clinic stops every booking there, so it is the owner's
    # decision even though staff may edit the clinic's other details
    if "is_active" in changes and admin.role != ADMIN_ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the practice owner can open or close a clinic",
        )

    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        raise HTTPException(status_code=404, detail="Clinic not found")

    before = {field: getattr(clinic, field) for field in changes}
    old_name = clinic.name

    for field, value in changes.items():
        setattr(clinic, field, value)

    _record_clinic_update(db, admin, clinic, field_changes(before, changes), old_name)

    db.commit()
    # invalidate availability after the clinic change is committed
    invalidate_admin_availability(
        redis_client,
        clinic_id=clinic_id,
    )
    db.refresh(clinic)
    return clinic


@router.delete(
    "/{clinic_id}",
    status_code=204,
)
# deletes the clinic record; owner only.
def delete_clinic(
    clinic_id: int,
    db: DatabaseSession,
    redis_client: RedisClient,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Response:
    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        raise HTTPException(status_code=404, detail="Clinic not found")

    # read before the row is gone
    name = clinic.name

    try:
        with db.begin_nested():
            db.delete(clinic)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Clinic has related records; deactivate it instead",
        ) from exc

    record_event(
        db,
        actor=admin_actor(owner),
        action="clinic.deleted",
        entity_type="clinic",
        entity_id=clinic_id,
        clinic_id=clinic_id,
        summary=f"Deleted clinic {name}",
        details={"name": name},
    )

    db.commit()
    # invalidate availability after the clinic change is committed
    invalidate_admin_availability(
        redis_client,
        clinic_id=clinic_id,
    )
    return Response(status_code=204)


# records a clinic edit; opening or closing gets its own event, because
# it stops or restarts every booking there and is what people search for
def _record_clinic_update(
    db: Session,
    admin: Admin,
    clinic: Clinic,
    changes: dict[str, dict[str, object]],
    old_name: str,
) -> None:
    actor = admin_actor(admin)
    status_change = changes.pop("is_active", None)

    if status_change is not None:
        opened = bool(status_change["to"])

        record_event(
            db,
            actor=actor,
            action="clinic.opened" if opened else "clinic.closed",
            entity_type="clinic",
            entity_id=clinic.id,
            clinic_id=clinic.id,
            summary=f"{'Opened' if opened else 'Closed'} clinic {clinic.name}",
            details={"is_active": opened},
        )

    if changes:
        record_event(
            db,
            actor=actor,
            action="clinic.updated",
            entity_type="clinic",
            entity_id=clinic.id,
            clinic_id=clinic.id,
            # the old name, so a rename reads "Updated Old: name: Old → New"
            summary=f"Updated {old_name}: {describe_changes(changes)}",
            details={"changes": changes},
        )
# Appointment service catalog API.

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import require_owner
from optometry.cache.admin_invalidation import invalidate_admin_availability
from optometry.cache.redis_client import get_shared_redis_client
from optometry.catalog.deletion import DeletionBlocked, delete_service, get_live
from optometry.db.models.admin import Admin
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.session import get_db
from optometry.knowledge.embeddings import Embedder
from optometry.knowledge.refresh import get_knowledge_embedder, refresh_practice_index
from optometry.schemas.appointment_service import (
    AppointmentServiceCreate,
    AppointmentServiceRead,
    AppointmentServiceUpdate,
)

# router for this api module.
router = APIRouter(prefix="/services", tags=["Services"])

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]

# provides redis for administrative cache invalidation
RedisClient = Annotated[Redis, Depends(get_shared_redis_client)]


# provides the embedder used to refresh the service fragments
def get_service_embedder() -> Embedder:
    return get_knowledge_embedder()


ServiceEmbedder = Annotated[Embedder, Depends(get_service_embedder)]


@router.post(
    "",
    response_model=AppointmentServiceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_owner)],
)
# creates a new service.
def create_service(
    payload: AppointmentServiceCreate,
    db: DbSession,
    redis_client: RedisClient,
    embedder: ServiceEmbedder,
) -> AppointmentService:
    service = AppointmentService(**payload.model_dump())
    db.add(service)

    try:
        db.commit()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Service name already exists",
        ) from exc

    service_id = service.id

    # the assistant answers from the index, so it has to follow the write
    refresh_practice_index(db, embedder)

    # invalidate availability for the affected service
    invalidate_admin_availability(
        redis_client,
        service_id=service_id,
    )
    db.refresh(service)
    return service


@router.get("", response_model=list[AppointmentServiceRead])
# lists all services records.
def list_services(
    db: DbSession,
    active_only: bool = False,
) -> list[AppointmentService]:
    # deleted services are gone for everyone; only their past
    # appointments still refer to them
    query = select(AppointmentService).where(AppointmentService.deleted_at.is_(None))

    if active_only:
        query = query.where(AppointmentService.is_active.is_(True))

    query = query.order_by(AppointmentService.name, AppointmentService.id)
    return list(db.scalars(query).all())


@router.get("/{service_id}", response_model=AppointmentServiceRead)
# loads the service record.
def get_service(
    service_id: int,
    db: DbSession,
) -> AppointmentService:
    service = get_live(db, AppointmentService, service_id)

    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")

    return service


@router.patch(
    "/{service_id}",
    response_model=AppointmentServiceRead,
    dependencies=[Depends(require_owner)],
)
# updates the service record.
def update_service(
    service_id: int,
    payload: AppointmentServiceUpdate,
    db: DbSession,
    redis_client: RedisClient,
    embedder: ServiceEmbedder,
) -> AppointmentService:
    # a deleted service cannot be edited or switched back on
    service = get_live(db, AppointmentService, service_id)

    if service is None:
        raise HTTPException(status_code=404, detail="Service not found")

    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(service, field_name, value)

    try:
        db.commit()

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Service name already exists",
        ) from exc

    # the assistant answers from the index, so it has to follow the write
    refresh_practice_index(db, embedder)

    # invalidate availability for the affected service
    invalidate_admin_availability(
        redis_client,
        service_id=service_id,
    )
    db.refresh(service)
    return service


@router.delete(
    "/{service_id}",
    status_code=204,
)
# deletes a service with no upcoming appointments; owner only.
def remove_service(
    service_id: int,
    db: DbSession,
    redis_client: RedisClient,
    embedder: ServiceEmbedder,
    owner: Annotated[Admin, Depends(require_owner)],
) -> Response:
    service = get_live(db, AppointmentService, service_id)

    if service is None:
        raise HTTPException(
            status_code=404,
            detail="Appointment service not found",
        )

    try:
        delete_service(db, service, admin=owner, now=datetime.now(UTC))
    except DeletionBlocked as exc:
        # nothing has been written when this is raised
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    db.commit()

    # the assistant answers from the index, so it has to follow the write
    refresh_practice_index(db, embedder)

    # invalidate availability for the affected service
    invalidate_admin_availability(
        redis_client,
        service_id=service_id,
    )
    return Response(status_code=204)

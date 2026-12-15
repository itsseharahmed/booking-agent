# the practice owner's view of who booked, cancelled or changed what.

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import require_owner
from optometry.db.models.audit_event import AuditEvent
from optometry.db.session import get_db
from optometry.schemas.audit import AuditEventPage, AuditEventRead

# the frontend page is /admin/activity, which this prefix never matches
router = APIRouter(prefix="/admin/audit", tags=["admin-audit"])

DbSession = Annotated[Session, Depends(get_db)]

# what the log can be narrowed to; each is the start of an action name
Category = Literal[
    "appointment",
    "patient",
    "clinic",
    "schedule",
    "optometrist",
    "service",
    "invite",
]


@router.get(
    "",
    response_model=AuditEventPage,
    # owner only: the log shows what every staff member did, and staff
    # are not each other's supervisors
    dependencies=[Depends(require_owner)],
)
# lists events newest first, a page at a time.
def list_audit_events(
    db: DbSession,
    clinic_id: Annotated[int | None, Query(gt=0)] = None,
    category: Category | None = None,
    # the id of the oldest event already shown; ids only ever grow, so
    # paging by id never skips or repeats an event written meanwhile
    before_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditEventPage:
    query = select(AuditEvent)

    if clinic_id is not None:
        query = query.where(AuditEvent.clinic_id == clinic_id)

    if category is not None:
        query = query.where(AuditEvent.action.startswith(f"{category}."))

    if before_id is not None:
        query = query.where(AuditEvent.id < before_id)

    # one extra row says whether another page exists
    rows = list(db.scalars(query.order_by(AuditEvent.id.desc()).limit(limit + 1)))

    page = rows[:limit]

    return AuditEventPage(
        events=[AuditEventRead.model_validate(event) for event in page],
        next_before_id=page[-1].id if len(rows) > limit else None,
    )

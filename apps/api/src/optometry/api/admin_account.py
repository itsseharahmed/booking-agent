# the signed-in administrator's own account.

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import get_current_admin
from optometry.db.models.admin import Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.session import get_db
from optometry.schemas.admin_invites import AdminMeRead

router = APIRouter(prefix="/admin", tags=["admin-account"])

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]


@router.get("/me", response_model=AdminMeRead)
# tells the frontend who is signed in, so it can show owner-only pages.
def read_me(
    db: DbSession,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> AdminMeRead:
    clinic_ids = list(
        db.scalars(
            select(AdminClinic.clinic_id)
            .where(AdminClinic.admin_id == admin.id)
            .order_by(AdminClinic.clinic_id)
        )
    )

    return AdminMeRead(
        id=admin.id,
        email=admin.email,
        # the database only allows these two values (ck_admins_role), and
        # pydantic checks again when the response is built
        role=cast(Literal["owner", "staff"], admin.role),
        clinic_ids=clinic_ids,
    )

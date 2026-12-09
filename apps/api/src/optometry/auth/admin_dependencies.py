# FastAPI dependencies for authenticated administrators.

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from optometry.core.config import get_jwt_secret_key
from optometry.core.security import JWT_ALGORITHM
from optometry.db.models.admin import ADMIN_ROLE_OWNER, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)

# database session dependency used by this module.
DbSession = Annotated[Session, Depends(get_db)]


# loads the current admin record.
def get_current_admin(
    db: DbSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> Admin:
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise unauthorized

    try:
        payload = jwt.decode(
            credentials.credentials,
            get_jwt_secret_key(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc

    if payload.get("type") != "access":
        raise unauthorized

    # a valid patient token must never authorize an admin operation.
    if payload.get("role") != "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator privileges required",
        )

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.isdecimal():
        raise unauthorized

    admin_id = int(subject)
    if admin_id <= 0:
        raise unauthorized

    admin = db.get(Admin, admin_id)

    if admin is None or not admin.is_active:
        raise unauthorized

    return admin


# allows only the practice owner through.
def require_owner(
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> Admin:
    # the role is read from the database on every request, not from the
    # token, so a demotion takes effect immediately
    if admin.role != ADMIN_ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the practice owner can do this",
        )

    return admin


# whether this admin may manage the given clinic.
def can_manage_clinic(db: Session, admin: Admin, clinic_id: int) -> bool:
    # owners manage every clinic, including ones added later
    if admin.role == ADMIN_ROLE_OWNER:
        return True

    return db.get(AdminClinic, (admin.id, clinic_id)) is not None


# raises 403 unless this admin may manage the given clinic.
def ensure_clinic_access(db: Session, admin: Admin, clinic_id: int) -> None:
    """Check access for a clinic id that arrives in a body or a record.

    Staff get the same 403 for a clinic that does not exist as for one
    they do not manage, so they cannot probe which ids exist.
    """
    if not can_manage_clinic(db, admin, clinic_id):
        raise HTTPException(
            status_code=403,
            detail="You do not manage this clinic",
        )


# allows the admin through only for a clinic_id in the path they manage.
def require_clinic_access(
    clinic_id: int,
    db: DbSession,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> Admin:
    ensure_clinic_access(db, admin, clinic_id)

    return admin


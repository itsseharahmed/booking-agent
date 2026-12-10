# create administrator accounts securely.

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.core.security import hash_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLES, Admin


# creates a new admin.
def create_admin(
    *,
    db: Session,
    email: str,
    password: str,
    role: str = ADMIN_ROLE_OWNER,
) -> Admin:
    """Create an admin directly, bypassing invitations.

    Defaults to owner because this runs from the server's command line,
    which already implies full control. Staff normally arrive by
    invitation instead.
    """
    if role not in ADMIN_ROLES:
        raise ValueError(f"Role must be one of {', '.join(ADMIN_ROLES)}")

    normalized_email = email.strip().lower()  # normalize to prevent duplicates

    # check for invalid addresses
    if (
        not normalized_email
        or normalized_email.count("@") != 1
        or "." not in normalized_email.split("@")[-1]
    ):
        raise ValueError("Invalid email address")

    # check length
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must be at least 12 and at most 128 characters")

    # look for an existing email
    existing = db.scalar(
        select(Admin.id).where(func.lower(Admin.email) == normalized_email)
    )

    # if email already exists
    if existing is not None:
        raise ValueError("Administrator with this email already exists")

    # hash password and store
    admin = Admin(
        email=normalized_email,
        password_hash=hash_password(password),
        role=role,
        is_active=True,
    )

    try:
        with db.begin_nested():
            db.add(admin)
            db.flush()
    except IntegrityError as exc:
        raise ValueError("Administrator with this email already exists") from exc

    db.commit()
    db.refresh(admin)

    return admin

"""Administrator accounts."""
# this file contains the src / optometry / db / models / admin.py logic.

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base

# the owner runs the practice: invites admins and sees every clinic
ADMIN_ROLE_OWNER = "owner"

# staff manage only the clinics they were invited to
ADMIN_ROLE_STAFF = "staff"

ADMIN_ROLES = (ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF)


# handles the Admin workflow.
class Admin(Base):
    __tablename__ = "admins"

    __table_args__ = (
        Index("uq_admins_email_lower", text("lower(email)"), unique=True),
        CheckConstraint(
            "role IN ('owner', 'staff')",
            name="ck_admins_role",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    email: Mapped[str] = mapped_column(String(254), nullable=False)

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # defaults to the narrower role, so a forgotten argument never
    # creates an owner by accident
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ADMIN_ROLE_STAFF,
        server_default=ADMIN_ROLE_STAFF,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="true",
    )

    # bumped on sign out so every outstanding refresh token for this
    # account stops working
    token_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

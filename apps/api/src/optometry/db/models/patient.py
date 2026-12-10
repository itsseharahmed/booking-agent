"""Patient accounts."""
# this file contains the src / optometry / db / models / patient.py logic.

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


# handles the Patient workflow.
class Patient(Base):
    __tablename__ = "patients"

    __table_args__ = (
        Index(
            "uq_patients_email_lower",
            text("lower(email)"),
            unique=True,
        ),
        # the front desk must be able to reach every patient somehow
        CheckConstraint(
            "email IS NOT NULL OR phone IS NOT NULL",
            name="ck_patients_contact_required",
        ),
        # signing in is by email, so a password without one is unusable
        CheckConstraint(
            "password_hash IS NULL OR email IS NOT NULL",
            name="ck_patients_login_needs_email",
        ),
        # family members often share a number, so this is a lookup index,
        # not a unique one
        Index("ix_patients_phone", "phone"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    first_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    last_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # null for a patient booked by phone who gave no email
    email: Mapped[str | None] = mapped_column(
        String(254),
        nullable=True,
    )

    # null until the patient sets a password: walk-in and phone patients
    # have a record but no login
    password_hash: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # ten digits, no punctuation; see patients.phone.normalize_phone
    phone: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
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

"""Persisted appointment bookings."""
# this file contains the src / optometry / db / models / appointment.py logic.

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


# handles the Appointment workflow.
class Appointment(Base):
    __tablename__ = "appointments"

    __table_args__ = (
        ForeignKeyConstraint(
            ["optometrist_id", "clinic_id"],
            [
                "optometrist_clinics.optometrist_id",
                "optometrist_clinics.clinic_id",
            ],
            name="fk_appointments_optometrist_clinic",
        ),
        CheckConstraint(
            "end_at > start_at",
            name="ck_appointments_positive_interval",
        ),
        CheckConstraint(
            "appointment_price >= 0",
            name="ck_appointments_nonnegative_price",
        ),
        CheckConstraint(
            "status IN ('booked', 'cancelled')",
            name="ck_appointments_valid_status",
        ),
        CheckConstraint(
            "end_at - start_at = INTERVAL '20 minutes'",
            name="ck_appointments_twenty_minutes",
        ),
        CheckConstraint(
            "(status = 'cancelled' AND cancelled_at IS NOT NULL) "
            "OR (status = 'booked' AND cancelled_at IS NULL)",
            name="ck_appointments_cancellation_consistency",
        ),
        Index(
            "ix_appointments_clinic_start",
            "clinic_id",
            "start_at",
        ),
        Index(
            "ix_appointments_optometrist_start",
            "optometrist_id",
            "start_at",
        ),
        # only appointments still waiting for a reminder, so the check
        # stays fast however many past appointments pile up
        Index(
            "ix_appointments_reminder_due",
            "start_at",
            postgresql_where=text("status = 'booked' AND reminder_sent_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    clinic_id: Mapped[int] = mapped_column(
        ForeignKey("clinics.id"),
        nullable=False,
    )

    optometrist_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    service_id: Mapped[int] = mapped_column(
        ForeignKey("appointment_services.id"),
        nullable=False,
    )

    start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="booked",
    )

    appointment_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # when the reminder email was claimed for sending; null until then, and
    # reset to null if the send fails so the next run tries again
    reminder_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    patient_id: Mapped[int | None] = mapped_column(
        ForeignKey("patients.id", name="fk_appointments_patient_id"),
        nullable=True,
    )

    # the admin who booked on the patient's behalf; null when the patient
    # booked themselves
    booked_by_admin_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "admins.id",
            name="fk_appointments_booked_by_admin_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

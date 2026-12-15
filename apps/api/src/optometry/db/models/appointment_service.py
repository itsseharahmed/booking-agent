"""Global appointment service catalog."""
# this file contains the src / optometry / db / models / appointment_service.py logic.

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


# handles the AppointmentService workflow.
class AppointmentService(Base):
    """An appointment type offered at every clinic."""

    __tablename__ = "appointment_services"

    id: Mapped[int] = mapped_column(primary_key=True)

    # unique among services that still exist; see the index below
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    # one line, used when listing every service at once
    summary: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="true",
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

    # set when a service with appointment history is deleted; it is gone
    # everywhere, but past appointments still point at it
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        # a deleted service frees its name for reuse
        Index(
            "uq_appointment_services_name_lower",
            func.lower(name),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

"""Which clinics a staff administrator may manage."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


class AdminClinic(Base):
    """One clinic one staff administrator may manage.

    Owners have no rows here: an owner manages every clinic, including
    ones added after they were created.
    """

    __tablename__ = "admin_clinics"

    admin_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("admins.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # deleting a clinic removes the access with it
    clinic_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clinics.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

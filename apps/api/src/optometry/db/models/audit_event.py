"""Append-only record of who booked, cancelled or changed what."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base

ACTOR_PATIENT = "patient"
ACTOR_ADMIN = "admin"


# one thing someone did; never updated or deleted (a trigger enforces it)
class AuditEvent(Base):
    __tablename__ = "audit_events"

    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('patient', 'admin')",
            name="ck_audit_events_actor_type",
        ),
        # newest first is how the log is read
        Index("ix_audit_events_occurred_at", "occurred_at"),
        Index("ix_audit_events_clinic_occurred_at", "clinic_id", "occurred_at"),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)

    # no foreign keys on purpose: the log must outlive the rows it
    # describes, and must never stop a clinic or account being deleted
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # who it was at the time, so a later rename or deletion keeps the
    # record readable
    actor_label: Mapped[str] = mapped_column(String(254), nullable=False)

    # e.g. appointment.booked, clinic.closed
    action: Mapped[str] = mapped_column(String(50), nullable=False)

    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)

    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # set for anything tied to one clinic, so the log filters by clinic
    clinic_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # written at the time, with the names as they were then
    summary: Mapped[str] = mapped_column(Text, nullable=False)

    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

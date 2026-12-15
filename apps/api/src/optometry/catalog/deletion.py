"""Deleting clinics, optometrists and services.

Only upcoming bookings stop a delete: those patients are expecting to
be seen, so the owner has to cancel or move them first. Everything else
that points at the record is setup, and is cleared as part of the
delete: weekly shifts, clinic assignments, staff access to a clinic,
pending invitations to it, and the clinic information the assistant
answers from.

Past and cancelled appointments are records and are kept. A record that
appears in any of them cannot leave the database without breaking that
history, so it is hidden instead: deleted_at is set and it is switched
off, which takes it out of every list, every booking path and the
assistant, and nothing can switch it back on. A record with no history
is removed outright.

Nothing here commits; the caller commits once, so a delete is all or
nothing.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import TypeVar

from sqlalchemy import ColumnElement, and_, delete, exists, func, select
from sqlalchemy.orm import Session

from optometry.audit.service import admin_actor, optometrist_name, record_event
from optometry.db.models.admin import Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.admin_invite import AdminInviteClinic
from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.working_schedule import WorkingSchedule

Catalogued = TypeVar("Catalogued", Clinic, Optometrist, AppointmentService)

DELETED = "deleted"
# kept in the database because past appointments refer to it
HIDDEN = "hidden"


class DeletionBlocked(Exception):
    """Raised with a message the owner can act on."""


@dataclass(frozen=True)
class DeletionResult:
    outcome: str
    # past or cancelled appointments that still refer to the record
    history: int


def _upcoming(db: Session, condition: ColumnElement[bool], *, now: datetime) -> int:
    count = db.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(
            condition,
            Appointment.status == "booked",
            Appointment.start_at > now,
        )
    )

    return count or 0


def _history(db: Session, condition: ColumnElement[bool]) -> int:
    count = db.scalar(select(func.count()).select_from(Appointment).where(condition))

    return count or 0


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _refuse_if_booked(name: str, upcoming: int) -> None:
    if upcoming:
        raise DeletionBlocked(
            f"{name} has {_plural(upcoming, 'upcoming appointment')}. "
            "Cancel them first, then delete."
        )


# removes assignments no appointment refers to; a referenced one has to
# stay, because past appointments point at the doctor-clinic pair
def _remove_unused_assignments(db: Session, condition: ColumnElement[bool]) -> None:
    used = exists().where(
        and_(
            Appointment.optometrist_id == OptometristClinic.optometrist_id,
            Appointment.clinic_id == OptometristClinic.clinic_id,
        )
    )

    db.execute(delete(OptometristClinic).where(condition, ~used))


def _summary(name: str, history: int) -> str:
    if not history:
        return f"Deleted {name}"

    return f"Deleted {name} (kept for {_plural(history, 'past appointment')})"


def _finish(
    db: Session,
    record: Clinic | Optometrist | AppointmentService,
    *,
    history: int,
    now: datetime,
) -> DeletionResult:
    if history:
        record.deleted_at = now
        # switched off too, so every path that already skips inactive
        # records skips this one without knowing about deletion
        record.is_active = False
        db.flush()

        return DeletionResult(outcome=HIDDEN, history=history)

    db.delete(record)
    db.flush()

    return DeletionResult(outcome=DELETED, history=0)


def delete_optometrist(
    db: Session,
    optometrist: Optometrist,
    *,
    admin: Admin,
    now: datetime,
) -> DeletionResult:
    name = optometrist_name(optometrist)
    mine = Appointment.optometrist_id == optometrist.id

    _refuse_if_booked(name, _upcoming(db, mine, now=now))

    db.execute(
        delete(WorkingSchedule).where(WorkingSchedule.optometrist_id == optometrist.id)
    )
    _remove_unused_assignments(db, OptometristClinic.optometrist_id == optometrist.id)

    history = _history(db, mine)

    record_event(
        db,
        actor=admin_actor(admin),
        action="optometrist.deleted",
        entity_type="optometrist",
        entity_id=optometrist.id,
        summary=_summary(name, history),
        details={"name": name, "past_appointments": history},
    )

    return _finish(db, optometrist, history=history, now=now)


def delete_clinic(
    db: Session,
    clinic: Clinic,
    *,
    admin: Admin,
    now: datetime,
) -> DeletionResult:
    name = clinic.name
    mine = Appointment.clinic_id == clinic.id

    _refuse_if_booked(name, _upcoming(db, mine, now=now))

    db.execute(delete(WorkingSchedule).where(WorkingSchedule.clinic_id == clinic.id))
    _remove_unused_assignments(db, OptometristClinic.clinic_id == clinic.id)

    # staff lose access, invitations stop granting it, and the assistant
    # stops answering about it
    db.execute(delete(AdminClinic).where(AdminClinic.clinic_id == clinic.id))
    db.execute(
        delete(AdminInviteClinic).where(AdminInviteClinic.clinic_id == clinic.id)
    )
    db.execute(
        delete(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id == clinic.id)
    )
    db.execute(delete(ClinicKnowledge).where(ClinicKnowledge.clinic_id == clinic.id))

    history = _history(db, mine)

    record_event(
        db,
        actor=admin_actor(admin),
        action="clinic.deleted",
        entity_type="clinic",
        entity_id=clinic.id,
        clinic_id=clinic.id,
        summary=_summary(f"clinic {name}", history),
        details={"name": name, "past_appointments": history},
    )

    return _finish(db, clinic, history=history, now=now)


def delete_service(
    db: Session,
    service: AppointmentService,
    *,
    admin: Admin,
    now: datetime,
) -> DeletionResult:
    name = service.name
    mine = Appointment.service_id == service.id

    _refuse_if_booked(name, _upcoming(db, mine, now=now))

    history = _history(db, mine)

    record_event(
        db,
        actor=admin_actor(admin),
        action="service.deleted",
        entity_type="service",
        entity_id=service.id,
        summary=_summary(f"service {name}", history),
        details={"name": name, "past_appointments": history},
    )

    return _finish(db, service, history=history, now=now)


# the record, or None when it never existed or has been deleted
def get_live(
    db: Session,
    model: type[Catalogued],
    record_id: int,
) -> Catalogued | None:
    record = db.get(model, record_id)

    if record is None or record.deleted_at is not None:
        return None

    return record

"""Reminder emails, sent the day before an appointment.

Run either inside the API (REMINDERS_ENABLED=true starts a background
timer) or once from the command line:

    python -m optometry.notifications.reminders

Each appointment is claimed before its email goes out: an UPDATE that
only succeeds while reminder_sent_at is still empty. Two copies of the
API, or the timer and the command at once, therefore never send the
same reminder twice. A failed send releases the claim, so the next run
tries again, for as long as the appointment is still ahead.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from optometry.db.models.appointment import Appointment
from optometry.db.models.patient import Patient
from optometry.notifications.appointments import (
    EMAIL_SENT,
    send_appointment_reminder,
)
from optometry.notifications.email import EmailSender

logger = logging.getLogger(__name__)

# reminders go out for appointments starting within this window
REMINDER_LEAD = timedelta(hours=24)

# a booking made less than this far ahead already got its confirmation
# recently, so a reminder hours later would only be noise
MINIMUM_NOTICE = timedelta(hours=36)

# how many reminders one run handles; the rest wait for the next run
BATCH_SIZE = 100


@dataclass(frozen=True)
class ReminderRun:
    sent: int
    failed: int


# the appointments that need a reminder now, soonest first
def due_reminder_ids(db: Session, *, now: datetime) -> list[int]:
    query = (
        select(Appointment.id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(
            Appointment.status == "booked",
            Appointment.reminder_sent_at.is_(None),
            Appointment.start_at > now,
            Appointment.start_at <= now + REMINDER_LEAD,
            Appointment.created_at <= Appointment.start_at - MINIMUM_NOTICE,
            # a walk-in with no email has nobody to remind
            Patient.email.is_not(None),
        )
        .order_by(Appointment.start_at)
        .limit(BATCH_SIZE)
    )

    return list(db.scalars(query))


# marks one appointment as being reminded; False if someone else got it
def claim_reminder(db: Session, appointment_id: int, *, now: datetime) -> bool:
    claimed = db.execute(
        update(Appointment)
        .where(
            Appointment.id == appointment_id,
            Appointment.reminder_sent_at.is_(None),
            # cancelled since it was picked: nothing to remind about
            Appointment.status == "booked",
        )
        .values(reminder_sent_at=now)
        .returning(Appointment.id)
    ).first()

    db.commit()

    return claimed is not None


# lets the next run try again after a failed send
def release_reminder(db: Session, appointment_id: int) -> None:
    db.execute(
        update(Appointment)
        .where(Appointment.id == appointment_id)
        .values(reminder_sent_at=None)
    )
    db.commit()


# sends every reminder that is due; safe to run from several places
def send_due_reminders(
    db: Session,
    *,
    sender: EmailSender,
    now: datetime,
) -> ReminderRun:
    sent = 0
    failed = 0

    for appointment_id in due_reminder_ids(db, now=now):
        if not claim_reminder(db, appointment_id, now=now):
            continue

        appointment = db.get(Appointment, appointment_id)

        if appointment is None:
            continue

        if send_appointment_reminder(db, appointment, sender=sender) == EMAIL_SENT:
            sent += 1
        else:
            failed += 1
            release_reminder(db, appointment_id)

    if sent or failed:
        logger.info("Reminder run: %s sent, %s failed", sent, failed)

    return ReminderRun(sent=sent, failed=failed)


class ReminderWorker:
    """Runs the reminder check on a timer in a background thread.

    A thread rather than an asyncio task: the database and email code
    are synchronous, and blocking the event loop would stall every
    request while an email is being sent.
    """

    def __init__(
        self,
        *,
        interval_seconds: int,
        run_once: Callable[[], object],
    ) -> None:
        self._interval = interval_seconds
        self._run_once = run_once
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._loop,
            name="reminder-worker",
            daemon=True,
        )
        self._thread.start()
        logger.info("Reminder emails on; checking every %s seconds", self._interval)

    def stop(self) -> None:
        self._stop.set()

        if self._thread is not None:
            self._thread.join(timeout=30)

    def _loop(self) -> None:
        # wait() doubles as the sleep, so stop() takes effect at once
        while not self._stop.is_set():
            try:
                self._run_once()
            # one bad run (database down, a bug) must not end the timer
            except Exception:
                logger.exception("Reminder run failed")

            self._stop.wait(self._interval)


class RunOnce:
    """One reminder run with a fresh session and the configured sender."""

    def __call__(self) -> ReminderRun:
        # imported here so importing this module never opens a database
        from optometry.db.session import SessionLocal
        from optometry.notifications.email import get_email_sender

        with SessionLocal() as db:
            return send_due_reminders(
                db,
                sender=get_email_sender(),
                now=datetime.now(UTC),
            )


def main() -> None:
    from optometry.core.logging import configure_logging

    configure_logging()
    result = RunOnce()()
    print(f"Reminders sent: {result.sent}, failed: {result.failed}")


if __name__ == "__main__":
    main()

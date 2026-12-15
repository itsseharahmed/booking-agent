"""Reminder emails: which appointments get one, exactly once."""

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.db.models.appointment import Appointment
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.patient import Patient
from optometry.notifications.email import EmailDeliveryError, EmailMessage
from optometry.notifications.reminders import (
    ReminderWorker,
    claim_reminder,
    send_due_reminders,
)

TORONTO = ZoneInfo("America/Toronto")


class RecordingSender:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class FailingSender:
    def send(self, message: EmailMessage) -> None:
        raise EmailDeliveryError("Gmail said no")


@pytest.fixture
def setup(test_session: Session) -> dict:
    clinic = Clinic(
        name=f"HavenView Optics {uuid4().hex[:6]}",
        address_line1="1 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        timezone="America/Toronto",
        appointment_price=Decimal("95.00"),
        is_active=True,
    )
    doctor = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    service = AppointmentService(name=f"Eye Exam {uuid4().hex[:6]}")
    test_session.add_all([clinic, doctor, service])
    test_session.flush()

    test_session.add(OptometristClinic(optometrist_id=doctor.id, clinic_id=clinic.id))
    test_session.flush()

    # three weeks out, so these rows never meet anything real
    day = datetime.now(UTC).date() + timedelta(days=21)

    return {"clinic": clinic, "doctor": doctor, "service": service, "day": day}


def make_patient(db: Session, *, email: bool = True) -> Patient:
    patient = Patient(
        first_name="Amina",
        last_name="Khan",
        email=f"amina-{uuid4().hex}@example.com" if email else None,
        phone=None if email else "4165550199",
        is_active=True,
    )
    db.add(patient)
    db.flush()

    return patient


def make_appointment(
    db: Session,
    setup: dict,
    *,
    hour: int = 10,
    patient: Patient | None = None,
    booked_ahead: timedelta = timedelta(days=7),
    status: str = "booked",
) -> Appointment:
    patient = patient or make_patient(db)
    start = datetime.combine(setup["day"], time(hour), tzinfo=TORONTO)

    appointment = Appointment(
        clinic_id=setup["clinic"].id,
        optometrist_id=setup["doctor"].id,
        service_id=setup["service"].id,
        patient_id=patient.id,
        start_at=start,
        end_at=start + timedelta(minutes=20),
        appointment_price=Decimal("95.00"),
        status=status,
        cancelled_at=start - timedelta(days=1) if status == "cancelled" else None,
        created_at=start - booked_ahead,
    )
    db.add(appointment)
    db.flush()

    return appointment


# the moment the reminder check runs: a day before 10:00 AM, plus a bit
def run_time(setup: dict, hours_before: float = 23) -> datetime:
    start = datetime.combine(setup["day"], time(10), tzinfo=TORONTO)

    return start - timedelta(hours=hours_before)


def recipients(sender: RecordingSender) -> list[str]:
    return [message.to for message in sender.sent]


def test_an_appointment_tomorrow_gets_a_reminder(setup, test_session) -> None:
    appointment = make_appointment(test_session, setup)
    patient = test_session.get(Patient, appointment.patient_id)
    sender = RecordingSender()

    result = send_due_reminders(test_session, sender=sender, now=run_time(setup))

    assert result.sent == 1
    assert recipients(sender) == [patient.email]
    assert sender.sent[0].subject.startswith("Reminder: your appointment on")
    test_session.refresh(appointment)
    assert appointment.reminder_sent_at is not None


def test_a_reminder_is_sent_only_once(setup, test_session) -> None:
    make_appointment(test_session, setup)
    sender = RecordingSender()

    send_due_reminders(test_session, sender=sender, now=run_time(setup, 23))
    send_due_reminders(test_session, sender=sender, now=run_time(setup, 22))

    assert len(sender.sent) == 1


@pytest.mark.parametrize("hours_before", [30, 0, -1])
def test_only_appointments_in_the_next_day_are_reminded(
    setup, test_session, hours_before
) -> None:
    # 30 hours ahead is too early; at or after the start is too late
    make_appointment(test_session, setup)
    sender = RecordingSender()

    send_due_reminders(test_session, sender=sender, now=run_time(setup, hours_before))

    assert sender.sent == []


def test_a_booking_made_shortly_before_gets_no_reminder(setup, test_session) -> None:
    # booked 30 hours ahead: the confirmation is still recent
    make_appointment(test_session, setup, booked_ahead=timedelta(hours=30))
    sender = RecordingSender()

    send_due_reminders(test_session, sender=sender, now=run_time(setup))

    assert sender.sent == []


def test_cancelled_appointments_get_no_reminder(setup, test_session) -> None:
    make_appointment(test_session, setup, status="cancelled")
    sender = RecordingSender()

    send_due_reminders(test_session, sender=sender, now=run_time(setup))

    assert sender.sent == []


def test_walk_ins_without_email_are_skipped(setup, test_session) -> None:
    walk_in = make_patient(test_session, email=False)
    appointment = make_appointment(test_session, setup, patient=walk_in)
    sender = RecordingSender()

    result = send_due_reminders(test_session, sender=sender, now=run_time(setup))

    assert result.sent == 0
    assert result.failed == 0
    assert appointment.reminder_sent_at is None


def test_a_failed_reminder_is_tried_again_next_run(setup, test_session) -> None:
    appointment = make_appointment(test_session, setup)

    failed = send_due_reminders(
        test_session, sender=FailingSender(), now=run_time(setup, 23)
    )

    assert failed.failed == 1
    test_session.refresh(appointment)
    assert appointment.reminder_sent_at is None

    sender = RecordingSender()
    retried = send_due_reminders(test_session, sender=sender, now=run_time(setup, 22))

    assert retried.sent == 1
    assert len(sender.sent) == 1


def test_several_appointments_are_reminded_soonest_first(setup, test_session) -> None:
    later = make_appointment(test_session, setup, hour=11)
    sooner = make_appointment(test_session, setup, hour=9)
    sender = RecordingSender()

    send_due_reminders(test_session, sender=sender, now=run_time(setup, 22))

    expected = [
        test_session.get(Patient, sooner.patient_id).email,
        test_session.get(Patient, later.patient_id).email,
    ]
    assert recipients(sender) == expected


def test_a_claimed_reminder_cannot_be_claimed_again(setup, test_session) -> None:
    # what stops two copies of the API sending the same reminder
    appointment = make_appointment(test_session, setup)
    now = run_time(setup)

    assert claim_reminder(test_session, appointment.id, now=now) is True
    assert claim_reminder(test_session, appointment.id, now=now) is False


# --- the timer -------------------------------------------------------------


def test_worker_runs_until_stopped_and_survives_a_bad_run() -> None:
    calls = 0
    second_run = threading.Event()

    def run_once() -> None:
        nonlocal calls
        calls += 1

        if calls == 1:
            raise RuntimeError("database down")

        second_run.set()

    worker = ReminderWorker(interval_seconds=0, run_once=run_once)
    worker.start()

    # the first run failed, yet the timer carried on to a second
    assert second_run.wait(timeout=5)

    worker.stop()
    stopped_at = calls

    assert worker._thread is not None
    assert not worker._thread.is_alive()
    assert calls == stopped_at


def test_the_app_starts_the_timer_only_when_switched_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from optometry import main

    started: list[int] = []
    stopped: list[bool] = []

    class FakeWorker:
        def __init__(self, *, interval_seconds: int, run_once) -> None:
            started.append(interval_seconds)

        def start(self) -> None:
            return None

        def stop(self) -> None:
            stopped.append(True)

    monkeypatch.setattr(main, "ReminderWorker", FakeWorker)

    with TestClient(main.create_app()):
        pass

    assert started == []

    monkeypatch.setenv("REMINDERS_ENABLED", "true")
    monkeypatch.setenv("REMINDER_INTERVAL_SECONDS", "120")

    with TestClient(main.create_app()):
        assert started == [120]

    assert stopped == [True]


@pytest.mark.parametrize("value", ["abc", "30"])
def test_a_bad_reminder_interval_is_an_error(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    from optometry.core.config import get_reminder_interval_seconds

    monkeypatch.setenv("REMINDER_INTERVAL_SECONDS", value)

    with pytest.raises(RuntimeError, match="REMINDER_INTERVAL_SECONDS"):
        get_reminder_interval_seconds()


@pytest.fixture(autouse=True)
def _no_leftover_threads() -> Iterator[None]:
    yield
    assert not [t for t in threading.enumerate() if t.name == "reminder-worker"]

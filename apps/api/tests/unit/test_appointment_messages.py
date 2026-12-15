"""The wording of appointment emails."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from optometry.notifications.messages import (
    AppointmentEmailDetails,
    appointment_cancellation,
    appointment_confirmation,
    appointment_reminder,
)

DETAILS = AppointmentEmailDetails(
    to="amina@example.com",
    first_name="Amina",
    # 3:00 PM UTC is 10:00 AM in Toronto in December
    start_at=datetime(2026, 12, 22, 15, 0, tzinfo=UTC),
    timezone="America/Toronto",
    service_name="Comprehensive Eye Exam",
    optometrist_name="Shahina Shaikh",
    clinic_name="HavenView Optics",
    clinic_address="1 Test Street, Toronto, ON M1A 1A1",
    clinic_phone="416-555-0100",
    price=Decimal("95.00"),
    can_sign_in=True,
)


@pytest.fixture(autouse=True)
def base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_BASE_URL", "https://booking.example.com")


def test_confirmation_has_every_detail_in_clinic_time() -> None:
    message = appointment_confirmation(DETAILS)

    assert message.to == "amina@example.com"
    assert message.subject == "Appointment confirmed: Dec 22 at 10:00 AM"
    assert message.body.startswith("Hi Amina,")
    for expected in (
        "Tuesday, December 22, 2026 at 10:00 AM",
        "Comprehensive Eye Exam",
        "Shahina Shaikh",
        "HavenView Optics",
        "1 Test Street, Toronto, ON M1A 1A1",
        "$95.00",
    ):
        assert expected in message.body


def test_patients_with_an_account_are_sent_to_sign_in() -> None:
    body = appointment_confirmation(DETAILS).body

    assert (
        "To cancel or change it, sign in at "
        "https://booking.example.com/appointments or call the clinic at "
        "416-555-0100." in body
    )


def test_walk_ins_are_not_sent_to_a_sign_in_page() -> None:
    body = appointment_confirmation(replace(DETAILS, can_sign_in=False)).body

    assert "sign in" not in body
    assert "call the clinic at 416-555-0100" in body


def test_with_no_way_to_sign_in_or_call_it_says_to_contact_the_clinic() -> None:
    body = appointment_confirmation(
        replace(DETAILS, can_sign_in=False, clinic_phone=None)
    ).body

    assert "please contact the clinic" in body


def test_cancellation_names_the_appointment() -> None:
    message = appointment_cancellation(DETAILS)

    assert message.subject == "Appointment cancelled: Dec 22 at 10:00 AM"
    assert "This appointment has been cancelled" in message.body
    assert "Tuesday, December 22, 2026 at 10:00 AM" in message.body
    assert "contact the clinic at 416-555-0100." in message.body


def test_reminder_names_the_appointment() -> None:
    message = appointment_reminder(DETAILS)

    assert message.subject == "Reminder: your appointment on Dec 22 at 10:00 AM"
    assert "reminder of your upcoming appointment" in message.body
    assert "HavenView Optics" in message.body


def test_evening_times_use_pm() -> None:
    # 11:40 PM UTC is 6:40 PM in Toronto
    evening = replace(DETAILS, start_at=datetime(2026, 12, 22, 23, 40, tzinfo=UTC))

    assert "at 6:40 PM" in appointment_confirmation(evening).body

"""Patient database integrity tests."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from optometry.db.models.patient import Patient


# handles the make patient workflow.
def make_patient(
    *,
    email: str = "patient@example.com",
) -> Patient:
    return Patient(
        first_name="Test",
        last_name="Patient",
        email=email,
        password_hash="test-only-placeholder-not-a-real-hash",
    )


# checks that create patient works as expected.
def test_create_patient(test_session: Session) -> None:
    patient = make_patient()
    test_session.add(patient)
    test_session.flush()

    assert patient.id is not None
    assert patient.email == "patient@example.com"
    assert patient.is_active is True


# checks that patient email case insensitive unique works as expected.
def test_patient_email_case_insensitive_unique(
    test_session: Session,
) -> None:
    first = make_patient(email="Patient@Example.com")
    test_session.add(first)
    test_session.flush()

    second = make_patient(email="patient@example.com")

    with pytest.raises(IntegrityError), test_session.begin_nested():
        test_session.add(second)
        test_session.flush()


# checks that multiple patients allowed works as expected.
def test_multiple_patients_allowed(
    test_session: Session,
) -> None:
    first = make_patient(email="first@example.com")
    second = make_patient(email="second@example.com")

    test_session.add_all([first, second])
    test_session.flush()

    assert first.id != second.id


# checks that patient can be deactivated works as expected.
def test_patient_can_be_deactivated(
    test_session: Session,
) -> None:
    patient = make_patient()
    test_session.add(patient)
    test_session.flush()

    patient.is_active = False
    test_session.flush()

    stored = test_session.scalar(select(Patient).where(Patient.id == patient.id))

    assert stored is not None
    assert stored.is_active is False


# a phone or walk-in patient has a record but no password yet.
def test_patient_may_have_no_password(
    test_session: Session,
) -> None:
    patient = make_patient()
    patient.password_hash = None

    test_session.add(patient)
    test_session.flush()

    assert patient.id is not None


# signing in is by email, so a password without one is refused.
def test_patient_password_requires_email(
    test_session: Session,
) -> None:
    patient = make_patient()
    patient.email = None
    patient.phone = "4165550100"

    with pytest.raises(IntegrityError), test_session.begin_nested():
        test_session.add(patient)
        test_session.flush()


# every patient needs an email or a phone so the clinic can reach them.
def test_patient_requires_email_or_phone(
    test_session: Session,
) -> None:
    patient = make_patient()
    patient.email = None
    patient.password_hash = None

    with pytest.raises(IntegrityError), test_session.begin_nested():
        test_session.add(patient)
        test_session.flush()


# a phone alone is enough for a patient with no login.
def test_patient_with_phone_only(
    test_session: Session,
) -> None:
    patient = make_patient()
    patient.email = None
    patient.password_hash = None
    patient.phone = "4165550100"

    test_session.add(patient)
    test_session.flush()

    assert patient.id is not None

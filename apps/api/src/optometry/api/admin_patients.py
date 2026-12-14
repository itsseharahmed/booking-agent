# patients the front desk finds or creates, for phone and walk-in bookings.

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from optometry.audit.service import admin_actor, patient_name, record_event
from optometry.auth.admin_dependencies import get_current_admin
from optometry.db.models.admin import Admin
from optometry.db.models.patient import Patient
from optometry.db.session import get_db
from optometry.patients.phone import phone_digits
from optometry.schemas.front_desk import PatientSummary, WalkInPatientCreate

logger = logging.getLogger(__name__)

# the frontend page is /admin/front-desk, which this prefix never matches
router = APIRouter(prefix="/admin/patients", tags=["admin-patients"])

DbSession = Annotated[Session, Depends(get_db)]

# enough for a front desk to pick from; more means the search was too vague
SEARCH_LIMIT = 20

# a phone search needs this many digits before it is worth running
MIN_PHONE_DIGITS = 3


def _summary(patient: Patient) -> PatientSummary:
    return PatientSummary(
        id=patient.id,
        first_name=patient.first_name,
        last_name=patient.last_name,
        phone=patient.phone,
        email=patient.email,
        has_account=patient.password_hash is not None,
    )


# escapes LIKE wildcards so a typed % or _ matches itself
def _like_fragment(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    return f"%{escaped}%"


@router.get("", response_model=list[PatientSummary])
# finds patients by part of a phone number or a name.
def search_patients(
    db: DbSession,
    _admin: Annotated[Admin, Depends(get_current_admin)],
    q: Annotated[str, Query(min_length=2, max_length=100)],
) -> list[PatientSummary]:
    """Any admin may search every patient.

    Patients are not tied to one clinic: someone seen at HavenView may
    phone Lawrence next, so each clinic's front desk needs to find them.
    """
    term = q.strip()
    digits = phone_digits(term)

    condition: ColumnElement[bool]

    # any letter makes it a name or email search, so "amina2@mail.com" is
    # never mistaken for a number; otherwise it is digits and punctuation
    is_phone_search = len(digits) >= MIN_PHONE_DIGITS and not any(
        character.isalpha() for character in term
    )

    if is_phone_search:
        condition = Patient.phone.like(_like_fragment(digits), escape="\\")
    else:
        pattern = _like_fragment(term.lower())
        full_name = func.lower(Patient.first_name + " " + Patient.last_name)

        condition = or_(
            func.lower(Patient.first_name).like(pattern, escape="\\"),
            func.lower(Patient.last_name).like(pattern, escape="\\"),
            full_name.like(pattern, escape="\\"),
            func.lower(Patient.email).like(pattern, escape="\\"),
        )

    patients = db.scalars(
        select(Patient)
        .where(Patient.is_active.is_(True), condition)
        .order_by(Patient.last_name, Patient.first_name, Patient.id)
        .limit(SEARCH_LIMIT)
    )

    return [_summary(patient) for patient in patients]


@router.post(
    "",
    response_model=PatientSummary,
    status_code=status.HTTP_201_CREATED,
)
# creates a patient record with no login, for a phone or walk-in booking.
def create_walk_in_patient(
    payload: WalkInPatientCreate,
    db: DbSession,
    admin: Annotated[Admin, Depends(get_current_admin)],
) -> PatientSummary:
    email = str(payload.email).lower() if payload.email else None

    # an email can belong to only one patient, so point the front desk at
    # the existing record instead of creating a second one
    if email is not None:
        existing = db.scalar(select(Patient).where(func.lower(Patient.email) == email))

        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail="A patient with this email already exists. Search for them instead.",
            )

    patient = Patient(
        first_name=payload.first_name,
        last_name=payload.last_name,
        phone=payload.phone,
        email=email,
        password_hash=None,
        is_active=True,
    )
    db.add(patient)
    # the id is needed for the audit record, saved in the same commit
    db.flush()

    record_event(
        db,
        actor=admin_actor(admin),
        action="patient.created",
        entity_type="patient",
        entity_id=patient.id,
        summary=f"Added patient {patient_name(patient)}",
        details={"has_email": email is not None, "has_phone": bool(payload.phone)},
    )

    db.commit()
    db.refresh(patient)

    logger.info("Admin %s created walk-in patient %s", admin.id, patient.id)

    return _summary(patient)

"""Schemas for patients and bookings the front desk creates."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from optometry.patients.phone import normalize_phone


class WalkInPatientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)

    # required: a phone booking without a number cannot be followed up
    phone: str = Field(min_length=1, max_length=30)

    # optional; with it the patient can later claim the record through
    # "Forgot password"
    email: EmailStr | None = None

    @field_validator("phone")
    @classmethod
    def phone_must_be_ten_digits(cls, value: str) -> str:
        # raises ValueError, which pydantic turns into a 422
        return normalize_phone(value)


class PatientSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    phone: str | None
    email: str | None

    # true once the patient has set a password and can sign in
    has_account: bool


class StaffAppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: int = Field(gt=0)
    clinic_id: int = Field(gt=0)
    optometrist_id: int = Field(gt=0)
    service_id: int = Field(gt=0)
    start_at: datetime

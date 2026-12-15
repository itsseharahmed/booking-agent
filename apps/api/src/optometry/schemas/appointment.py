from datetime import datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_serializer


# handles the AppointmentCreate workflow.
class AppointmentCreate(BaseModel):
    clinic_id: int = Field(gt=0)
    optometrist_id: int = Field(gt=0)
    service_id: int = Field(gt=0)
    start_at: datetime


# a patient booking from the booking page. The price is the one the
# patient was shown; the booking is refused if it has changed since.
# Optional, so existing callers keep working.
class PatientAppointmentCreate(AppointmentCreate):
    expected_price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=2,
    )


# handles the AppointmentRead workflow.
class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("start_at", "end_at")
    # handles the serialize toronto time workflow.
    def serialize_toronto_time(self, value: datetime) -> str:
        return value.astimezone(ZoneInfo("America/Toronto")).isoformat()

    id: int
    clinic_id: int
    optometrist_id: int
    service_id: int
    start_at: datetime
    end_at: datetime
    status: Literal["booked", "cancelled"]
    appointment_price: Decimal
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


# an appointment as the patient sees it: with the names of the clinic,
# optometrist and service, so the page never has to show an id. A name
# is None only if the record has gone, which a soft delete prevents.
class PatientAppointmentRead(AppointmentRead):
    clinic_name: str | None = None
    optometrist_name: str | None = None
    service_name: str | None = None


# what happened to the patient's email after a booking or cancellation
EmailStatus = Literal["sent", "failed", "no_email"]


# a front desk booking or cancellation, plus whether the patient was told
class StaffAppointmentResult(AppointmentRead):
    email_status: EmailStatus

    @classmethod
    def build(cls, appointment: object, email_status: str) -> "StaffAppointmentResult":
        base = AppointmentRead.model_validate(appointment).model_dump()

        return cls.model_validate({**base, "email_status": email_status})

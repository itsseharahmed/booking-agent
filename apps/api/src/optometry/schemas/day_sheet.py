"""The list of a clinic's appointments for one day."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class DaySheetPatient(BaseModel):
    id: int
    first_name: str
    last_name: str
    phone: str | None
    email: str | None


class DaySheetEntry(BaseModel):
    id: int
    start_at: datetime
    end_at: datetime
    status: str
    cancelled_at: datetime | None
    appointment_price: Decimal

    # null only for old rows created before bookings were tied to patients
    patient: DaySheetPatient | None

    optometrist_id: int
    optometrist_name: str
    service_name: str

    # true when the front desk booked it rather than the patient online
    booked_by_staff: bool


class DaySheet(BaseModel):
    clinic_id: int
    clinic_name: str
    date: date
    timezone: str
    appointments: list[DaySheetEntry]

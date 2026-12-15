"""Schemas for appointment availability responses."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


# handles the AvailabilitySlotRead workflow.
class AvailabilitySlotRead(BaseModel):
    start: datetime
    end: datetime


# handles the AvailabilityRead workflow.
class AvailabilityRead(BaseModel):
    clinic_id: int
    optometrist_id: int
    service_id: int
    appointment_date: date
    timezone: str
    duration_minutes: int
    appointment_price: Decimal
    slots: list[AvailabilitySlotRead]


# one clinic, optometrist and date with openings, from the all-clinic search
class AvailabilityOptionRead(BaseModel):
    clinic_id: int
    clinic_name: str
    optometrist_id: int
    optometrist_name: str
    appointment_date: date
    weekday: str
    appointment_price: Decimal
    openings: int
    # clinic-local, such as "9:00 AM"
    first_time: str
    last_time: str


# openings for one service at every clinic over a range of dates
class AvailabilitySearchRead(BaseModel):
    service_id: int
    service_name: str
    from_date: date
    to_date: date
    # every clinic searched, including those with no openings
    clinics_searched: list[str]
    options: list[AvailabilityOptionRead]

    
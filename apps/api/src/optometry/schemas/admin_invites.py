"""Schemas for administrator invitations and the admin's own account."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PositiveInt


class AdminInviteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    # a staff admin with no clinics could do nothing, so at least one
    clinic_ids: list[PositiveInt] = Field(min_length=1, max_length=50)


class AdminInviteRead(BaseModel):
    id: int
    email: str
    clinic_ids: list[int]
    expires_at: datetime
    created_at: datetime


class AdminInviteCreated(AdminInviteRead):
    # false when the email provider refused: the owner should resend
    email_sent: bool


class AdminInviteAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=256)
    password: str = Field(min_length=12, max_length=128)


class AdminMeRead(BaseModel):
    id: int
    email: str
    role: Literal["owner", "staff"]

    # empty for the owner, who manages every clinic
    clinic_ids: list[int]

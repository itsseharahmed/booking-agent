"""Schemas for reading the audit log."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_type: str
    actor_id: int | None
    actor_label: str
    action: str
    entity_type: str
    entity_id: int | None
    clinic_id: int | None
    summary: str
    details: dict[str, Any]


class AuditEventPage(BaseModel):
    events: list[AuditEventRead]
    # pass as before_id to get the next, older page; None at the end
    next_before_id: int | None

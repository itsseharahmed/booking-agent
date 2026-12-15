"""LangChain tool for confirmed appointment cancellation."""

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from langchain_core.tools import BaseTool, StructuredTool
from redis import Redis
from sqlalchemy.orm import Session

from optometry.agent.tools.confirmation import CancellationDetails, consume_confirmation
from optometry.agent.tools.naming import booking_names, local_time
from optometry.audit.service import CHANNEL_ASSISTANT
from optometry.booking.service import cancel_appointment
from optometry.cache.availability_cache import invalidate_availability
from optometry.cache.redis_client import create_redis_client
from optometry.db.session import SessionLocal
from optometry.notifications.appointments import send_cancellation_notice
from optometry.notifications.email import EmailSender, get_email_sender

TORONTO = ZoneInfo("America/Toronto")


def fetch_cancel_appointment(
    *,
    db: Session,
    patient_id: int,
    appointment_id: int,
    now: datetime,
    redis_client: Redis | None = None,
    # the API passes its own; the chat tool, outside a request, uses the
    # configured one
    email_sender: EmailSender | None = None,
) -> dict[str, Any]:
    try:
        appointment = cancel_appointment(
            db,
            appointment_id,
            patient_id=patient_id,
            now=now,
            channel=CHANNEL_ASSISTANT,
        )
    except HTTPException as exc:
        return {"error": str(exc.detail), "status_code": exc.status_code}

    if redis_client is not None:
        invalidate_availability(
            client=redis_client,
            optometrist_id=appointment.optometrist_id,
            appointment_date=appointment.start_at.astimezone(TORONTO).date(),
        )

    # after the commit; a failed email is logged and never undoes it
    email_status = send_cancellation_notice(
        db,
        appointment,
        sender=email_sender if email_sender is not None else get_email_sender(),
    )

    return {
        "appointment_id": appointment.id,
        # names so the model has something to say other than an id
        **booking_names(
            db,
            clinic_id=appointment.clinic_id,
            optometrist_id=appointment.optometrist_id,
            service_id=appointment.service_id,
        ),
        "appointment_date": appointment.start_at.astimezone(TORONTO).date().isoformat(),
        "weekday": appointment.start_at.astimezone(TORONTO).strftime("%A"),
        "start_time": local_time(appointment.start_at),
        "status": appointment.status,
        "cancelled_at": (
            appointment.cancelled_at.isoformat()
            if appointment.cancelled_at is not None
            else None
        ),
        # lets the assistant say whether the patient was emailed
        "email_status": email_status,
    }


def create_cancellation_tool(*, patient_id: int, confirmation_token: str) -> BaseTool:
    if patient_id <= 0:
        raise ValueError("A valid authenticated patient is required")

    if not confirmation_token:
        raise ValueError("A confirmation token is required")

    def cancel_patient_appointment() -> dict[str, Any]:
        """Cancel the exact appointment approved by the patient."""
        with create_redis_client() as redis_client:
            approved = consume_confirmation(
                client=redis_client,
                patient_id=patient_id,
                token=confirmation_token,
                action="cancel",
            )

            if not isinstance(approved, CancellationDetails):
                raise PermissionError("Wrong confirmation action")

            with SessionLocal() as db:
                return fetch_cancel_appointment(
                    db=db,
                    patient_id=patient_id,
                    appointment_id=approved.appointment_id,
                    now=datetime.now(UTC),
                    redis_client=redis_client,
                )

    return StructuredTool.from_function(
        func=cancel_patient_appointment,
        name="cancel_appointment",
        description="Execute a one-time, server-approved cancellation.",
    )

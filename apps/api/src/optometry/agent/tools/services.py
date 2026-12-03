"""List active appointment services with a one-line summary each.

Use this to answer what services are offered. For a fuller
description of one service, use search_clinic_knowledge.
"""

from typing import Annotated, Any

from langchain_core.tools import tool
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from optometry.api.services import list_services as fetch_services
from optometry.db.models.appointment_service import AppointmentService
from optometry.db.session import SessionLocal


# retrieves active appointment services
def fetch_active_services(db: Session) -> list[dict[str, Any]]:
    services = fetch_services(db=db, active_only=True)

    return [
        {
            "id": service.id,
            "name": service.name,
            # one line only; the full description comes from
            # search_clinic_knowledge when the patient asks for detail
            "summary": service.summary,
        }
        for service in services
    ]


# renders the list a patient should see, so formatting does not depend on
# the model following instructions about tables and identifiers
def format_service_list(services: list[dict[str, Any]]) -> str:
    if not services:
        return "No services are listed at the moment."

    lines = []

    for service in services:
        summary = service.get("summary")

        if summary:
            lines.append(f"- {service['name']} — {summary}")
        else:
            lines.append(f"- {service['name']}")

    return "\n".join(lines)


# exposes active services to the booking agent
@tool
def list_active_services() -> list[dict[str, Any]]:
    """List active appointment services offered by the clinics."""
    with SessionLocal() as db:
        return fetch_active_services(db)


# finds one active service by the name a patient used
def find_active_service(
    db: Session,
    name: str,
) -> AppointmentService | None:
    cleaned = " ".join(name.split()).lower()

    if not cleaned:
        return None

    statement = select(AppointmentService).where(
        AppointmentService.is_active.is_(True),
        func.lower(AppointmentService.name) == cleaned,
    )

    service = db.execute(statement).scalar_one_or_none()

    if service is not None:
        return service

    # patients rarely use the catalogue wording exactly
    candidates = list(
        db.execute(
            select(AppointmentService)
            .where(AppointmentService.is_active.is_(True))
            .order_by(AppointmentService.name)
        ).scalars()
    )

    matches = [
        candidate
        for candidate in candidates
        if cleaned in candidate.name.lower() or candidate.name.lower() in cleaned
    ]

    if len(matches) == 1:
        return matches[0]

    return None


@tool
def describe_service(
    name: Annotated[
        str,
        Field(
            min_length=2,
            max_length=150,
            description="The service name as the patient referred to it",
        ),
    ],
) -> dict[str, Any]:
    """Give the full stored description of one appointment service.

    Returns patient_message, already written for the patient. Everything
    stored about the service is in that message; there is no further
    detail to give if they ask again.
    """
    with SessionLocal() as db:
        service = find_active_service(db, name)

        if service is None:
            services = fetch_active_services(db)

            return {
                "found": False,
                "patient_message": format_service_list(services),
                "instruction": (
                    "That service was not recognised. Say so briefly, "
                    "reply with patient_message exactly as written, and "
                    "ask which one they meant."
                ),
            }

        detail = service.description or service.summary

        return {
            "found": True,
            "service_name": service.name,
            "patient_message": detail or f"{service.name} is offered.",
            "complete": True,
            "instruction": (
                "Reply with patient_message exactly as written, without "
                "quotation marks and without repeating the service name "
                "if the message already begins with it. This is the "
                "complete stored description. If the patient asks for "
                "more detail, tell them that is everything on file and "
                "offer to pass the question to the clinic; do not repeat "
                "the same text under a new heading."
            ),
        }

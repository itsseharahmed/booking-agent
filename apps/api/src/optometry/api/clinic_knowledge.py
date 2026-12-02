"""Public read-only clinic information."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from optometry.agent.clinic_knowledge import fetch_clinic_knowledge
from optometry.db.session import get_db

router = APIRouter(prefix="/clinics", tags=["Clinic Knowledge"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("/{clinic_id}/knowledge")
def get_public_clinic_knowledge(
    clinic_id: int,
    db: DbSession,
) -> dict[str, Any]:
    # only expose public knowledge for active clinics
    result = fetch_clinic_knowledge(db, clinic_id=clinic_id)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found",
        )

    return result

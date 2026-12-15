"""Authenticated clinic knowledge management."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import require_clinic_access
from optometry.catalog.deletion import get_live
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.session import get_db
from optometry.knowledge.embeddings import Embedder, get_embedder
from optometry.knowledge.indexing import reindex_clinic_knowledge
from optometry.schemas.clinic_knowledge import (
    ClinicKnowledgeRead,
    ClinicKnowledgeUpdate,
)

router = APIRouter(
    prefix="/admin/clinics",
    tags=["Admin Clinic Knowledge"],
    # every route here carries clinic_id in its path
    dependencies=[Depends(require_clinic_access)],
)

logger = logging.getLogger(__name__)

DbSession = Annotated[Session, Depends(get_db)]


# provides the embedder used to refresh the search index
def get_knowledge_embedder() -> Embedder:
    return get_embedder()


KnowledgeEmbedder = Annotated[Embedder, Depends(get_knowledge_embedder)]


@router.get(
    "/{clinic_id}/knowledge",
    response_model=ClinicKnowledgeRead,
)
def get_admin_clinic_knowledge(
    clinic_id: int,
    db: DbSession,
) -> ClinicKnowledge:
    # reject clinics that do not exist or were deleted
    if get_live(db, Clinic, clinic_id) is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found",
        )

    knowledge = db.get(ClinicKnowledge, clinic_id)

    if knowledge is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic knowledge not found",
        )

    return knowledge


@router.put(
    "/{clinic_id}/knowledge",
    response_model=ClinicKnowledgeRead,
)
def update_admin_clinic_knowledge(
    clinic_id: int,
    payload: ClinicKnowledgeUpdate,
    db: DbSession,
    embedder: KnowledgeEmbedder,
) -> ClinicKnowledge:
    # check the parent clinic before updating; a deleted one has nothing
    # for the assistant to answer from
    if get_live(db, Clinic, clinic_id) is None:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found",
        )

    knowledge = db.get(ClinicKnowledge, clinic_id)

    if knowledge is None:
        knowledge = ClinicKnowledge(clinic_id=clinic_id)
        db.add(knowledge)

    # replace stored information with the validated payload
    for field, value in payload.model_dump().items():
        setattr(knowledge, field, value)

    db.commit()
    db.refresh(knowledge)

    # the saved text is authoritative, so indexing must not fail the write
    try:
        reindex_clinic_knowledge(db, embedder=embedder, clinic_id=clinic_id)
        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Failed to reindex clinic knowledge for clinic %s", clinic_id)

    return knowledge

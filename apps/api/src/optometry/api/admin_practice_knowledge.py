"""Authenticated practice-wide knowledge management."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.auth.admin_dependencies import get_current_admin, require_owner
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.db.session import get_db
from optometry.knowledge.embeddings import Embedder, get_embedder
from optometry.knowledge.refresh import refresh_practice_index
from optometry.schemas.practice_knowledge import (
    TOPIC_PATTERN,
    PracticeKnowledgeRead,
    PracticeKnowledgeUpdate,
)

router = APIRouter(
    prefix="/admin/practice-knowledge",
    tags=["Admin Practice Knowledge"],
    # any admin may read, since staff answer patients' questions too;
    # changes affect every clinic, so they are owner-only below
    dependencies=[Depends(get_current_admin)],
)

DbSession = Annotated[Session, Depends(get_db)]

# the topic appears in the path, so it is validated there too
TopicPath = Annotated[str, Path(pattern=TOPIC_PATTERN, max_length=64)]


# provides the embedder used to refresh the search index
def get_practice_embedder() -> Embedder:
    return get_embedder()


PracticeEmbedder = Annotated[Embedder, Depends(get_practice_embedder)]


@router.get("", response_model=list[PracticeKnowledgeRead])
def list_practice_knowledge(db: DbSession) -> list[PracticeKnowledge]:
    """Return every practice-wide topic, ordered by topic."""
    statement = select(PracticeKnowledge).order_by(PracticeKnowledge.topic)

    return list(db.scalars(statement).all())


@router.get("/{topic}", response_model=PracticeKnowledgeRead)
def get_practice_knowledge(topic: TopicPath, db: DbSession) -> PracticeKnowledge:
    record = db.get(PracticeKnowledge, topic)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Practice knowledge topic not found",
        )

    return record


@router.put(
    "/{topic}",
    response_model=PracticeKnowledgeRead,
    dependencies=[Depends(require_owner)],
)
def upsert_practice_knowledge(
    topic: TopicPath,
    payload: PracticeKnowledgeUpdate,
    db: DbSession,
    embedder: PracticeEmbedder,
) -> PracticeKnowledge:
    """Create or replace one topic, then refresh the search index."""
    record = db.get(PracticeKnowledge, topic)

    if record is None:
        record = PracticeKnowledge(topic=topic)
        db.add(record)

    record.title = payload.title
    record.content = payload.content

    db.commit()
    db.refresh(record)

    # the saved text is authoritative, so indexing must not fail the write
    refresh_practice_index(db, embedder)

    return record


@router.delete(
    "/{topic}",
    status_code=204,
    dependencies=[Depends(require_owner)],
)
def delete_practice_knowledge(
    topic: TopicPath,
    db: DbSession,
    embedder: PracticeEmbedder,
) -> Response:
    """Remove one topic so the assistant stops retrieving it."""
    record = db.get(PracticeKnowledge, topic)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Practice knowledge topic not found",
        )

    db.delete(record)
    db.commit()

    refresh_practice_index(db, embedder)

    return Response(status_code=204)

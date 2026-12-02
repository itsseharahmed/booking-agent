"""Semantic search over clinic and practice knowledge."""

from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.knowledge.embeddings import Embedder

# three fragments, not one: measured retrieval puts the right answer in
# the top three even when it is not first, and the model can choose
MAX_RESULTS = 3

# a coarse filter for plainly unrelated questions. Measured on real
# content, an out-of-scope question lands near 0.55 while the furthest
# correct answer sits near 0.41. This cannot separate a relevant question
# from an irrelevant one that happens to share vocabulary, so it is not a
# safety mechanism; grounding the answer in what is returned is.
MAX_DISTANCE = 0.50


@dataclass(frozen=True)
class KnowledgeMatch:
    """One retrieved fragment and how close it was to the question."""

    source: str
    clinic_id: int | None
    content: str
    distance: float


def search_knowledge(
    db: Session,
    *,
    embedder: Embedder,
    question: str,
    clinic_id: int | None = None,
    limit: int = MAX_RESULTS,
    max_distance: float = MAX_DISTANCE,
) -> list[KnowledgeMatch]:
    """Find the fragments most likely to answer a patient's question.

    With a clinic_id, searches that clinic's fragments plus the
    practice-wide ones. Without it, searches every active clinic and the
    practice. Fragments belonging to an inactive clinic are never
    returned.
    """
    if not question.strip():
        return []

    if limit <= 0:
        raise ValueError("limit must be positive")

    query = embedder.embed_query(question)
    distance = ClinicKnowledgeChunk.embedding.cosine_distance(query)

    # practice-wide fragments have no clinic, so the join must be outer
    statement = (
        select(
            ClinicKnowledgeChunk.source_field,
            ClinicKnowledgeChunk.clinic_id,
            ClinicKnowledgeChunk.content,
            distance.label("distance"),
        )
        .outerjoin(Clinic, Clinic.id == ClinicKnowledgeChunk.clinic_id)
        .where(
            or_(
                ClinicKnowledgeChunk.clinic_id.is_(None),
                Clinic.is_active.is_(True),
            )
        )
        .order_by(distance)
        .limit(limit)
    )

    if clinic_id is not None:
        statement = statement.where(
            or_(
                ClinicKnowledgeChunk.clinic_id == clinic_id,
                ClinicKnowledgeChunk.clinic_id.is_(None),
            )
        )

    rows = db.execute(statement).all()

    return [
        KnowledgeMatch(
            source=source,
            clinic_id=row_clinic_id,
            content=content,
            distance=float(value),
        )
        for source, row_clinic_id, content, value in rows
        if float(value) <= max_distance
    ]

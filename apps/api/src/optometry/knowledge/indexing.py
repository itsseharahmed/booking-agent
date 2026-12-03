"""Builds and refreshes the clinic knowledge vector index."""

import logging

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.knowledge.embeddings import Embedder

logger = logging.getLogger(__name__)

# the knowledge columns worth retrieving, in a stable order
# the knowledge columns worth retrieving, in a stable order, each with
# the label that names the question it answers. Embedding the label with
# the text measurably improves retrieval on short patient questions.
FIELD_LABELS = (
    ("hours_info", "Opening hours"),
    ("insurance_info", "Insurance information"),
    ("parking_info", "Parking"),
    ("accessibility_info", "Accessibility"),
    ("appointment_policy", "Appointment policy"),
    ("additional_info", "Additional information"),
)

INDEXED_FIELDS = tuple(field for field, _ in FIELD_LABELS)

# fragments are stored with their label, so a retrieved fragment is
# self-describing to the model that reads it
LOCATION_FIELD = "location"


# derived service fragments use a colon, which the admin topic slug
# pattern forbids, so they can never collide with a practice topic
SERVICE_FIELD_PREFIX = "service:"

# fragments shorter than this carry no retrievable meaning
MINIMUM_CHUNK_LENGTH = 3


def chunk_clinic_knowledge(
    knowledge: ClinicKnowledge,
) -> list[tuple[str, str]]:
    """Split one knowledge record into labelled fragments.

    Each indexed column becomes one fragment. The columns are short and
    semantically distinct, so splitting them further would only detach
    text from the field name that gives it meaning.
    """
    chunks: list[tuple[str, str]] = []

    for field, label in FIELD_LABELS:
        value = getattr(knowledge, field, None)

        if value is None:
            continue

        content = " ".join(str(value).split())

        if len(content) < MINIMUM_CHUNK_LENGTH:
            continue

        chunks.append((field, f"{label}: {content}"))

    return chunks


def build_location_chunk(clinic: Clinic) -> tuple[str, str]:
    """Describe where a clinic is, from the clinic record itself.

    Derived rather than stored, so the indexed answer to "where are you?"
    can never drift from the address the booking system uses.
    """
    parts = [
        clinic.address_line1,
        clinic.address_line2,
        clinic.city,
        clinic.province,
        clinic.postal_code,
    ]

    address = ", ".join(part for part in parts if part)

    return (
        LOCATION_FIELD,
        f"Clinic location and address: {clinic.name} is at {address}.",
    )


def reindex_clinic_knowledge(
    db: Session,
    *,
    embedder: Embedder,
    clinic_id: int,
) -> int:
    """Rebuild the fragments for one clinic and return how many were stored.

    The caller controls the transaction. Existing fragments are removed
    first, so a field cleared by an admin stops being retrievable.
    """
    db.execute(
        delete(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id == clinic_id)
    )

    clinic = db.get(Clinic, clinic_id)

    if clinic is None:
        return 0

    chunks = [build_location_chunk(clinic)]

    knowledge = db.get(ClinicKnowledge, clinic_id)

    if knowledge is not None:
        chunks.extend(chunk_clinic_knowledge(knowledge))

    if not chunks:
        return 0

    vectors = embedder.embed_documents([content for _, content in chunks])

    if len(vectors) != len(chunks):
        raise ValueError(
            "Embedder returned a different number of vectors than fragments"
        )

    for (field, content), vector in zip(chunks, vectors, strict=True):
        db.add(
            ClinicKnowledgeChunk(
                clinic_id=clinic_id,
                source_field=field,
                content=content,
                embedding=vector,
            )
        )

    db.flush()

    return len(chunks)


def build_service_chunks(
    services: list[AppointmentService],
) -> list[tuple[str, str]]:
    """Describe each bookable service, from the service catalogue.

    Derived rather than stored, so the assistant can never describe a
    service that is not in the catalogue, or miss one that is.
    """
    chunks: list[tuple[str, str]] = []

    for service in services:
        detail = service.description or service.summary or ""
        content = " ".join(f"{service.name}. {detail}".split())

        chunks.append((f"{SERVICE_FIELD_PREFIX}{service.id}", content))

    return chunks


def reindex_practice_knowledge(
    db: Session,
    *,
    embedder: Embedder,
) -> int:
    """Rebuild the practice-wide fragments and return how many were stored.

    These rows carry a NULL clinic_id, so retrieval can match them for a
    patient asking about any location. The caller controls the
    transaction.
    """
    db.execute(
        delete(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
    )

    topics = list(
        db.execute(
            select(PracticeKnowledge).order_by(PracticeKnowledge.topic)
        ).scalars()
    )

    entries: list[tuple[str, str]] = []

    # the bookable catalogue is the only place services are defined
    services = list(
        db.execute(
            select(AppointmentService)
            .where(AppointmentService.is_active.is_(True))
            .order_by(AppointmentService.id)
        ).scalars()
    )

    entries.extend(build_service_chunks(services))

    for record in topics:
        content = " ".join(record.content.split())

        if len(content) < MINIMUM_CHUNK_LENGTH:
            continue

        title = record.title.strip()

        entries.append((record.topic, f"{title}: {content}" if title else content))

    if not entries:
        return 0

    vectors = embedder.embed_documents([content for _, content in entries])

    if len(vectors) != len(entries):
        raise ValueError(
            "Embedder returned a different number of vectors than fragments"
        )

    for (topic, content), vector in zip(entries, vectors, strict=True):
        db.add(
            ClinicKnowledgeChunk(
                clinic_id=None,
                source_field=topic,
                content=content,
                embedding=vector,
            )
        )

    db.flush()

    return len(entries)


def find_stale_clinics(db: Session) -> list[int]:
    """Return clinics whose fragments are older than their knowledge.

    Indexing happens after the knowledge write commits, so a failure
    there leaves the index behind. This makes that detectable instead of
    silent.
    """
    newest_chunk = (
        select(
            ClinicKnowledgeChunk.clinic_id,
            func.max(ClinicKnowledgeChunk.updated_at).label("newest"),
        )
        .group_by(ClinicKnowledgeChunk.clinic_id)
        .subquery()
    )

    rows = db.execute(
        select(ClinicKnowledge.clinic_id)
        .outerjoin(
            newest_chunk,
            newest_chunk.c.clinic_id == ClinicKnowledge.clinic_id,
        )
        .where(
            (newest_chunk.c.newest.is_(None))
            | (newest_chunk.c.newest < ClinicKnowledge.updated_at)
        )
        .order_by(ClinicKnowledge.clinic_id)
    ).scalars()

    return list(rows)

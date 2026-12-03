"""pgvector storage and similarity search for clinic knowledge."""

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.knowledge.embeddings import EMBEDDING_DIMENSIONS
from optometry.knowledge.indexing import (
    find_stale_clinics,
    reindex_clinic_knowledge,
    reindex_practice_knowledge,
)
from tests.support import DeterministicEmbedder

KNOWLEDGE = {
    "insurance_info": "We accept most major vision insurance plans.",
    "parking_info": "Free parking is available behind the building.",
    "accessibility_info": "Step-free entrance with an elevator to the second floor.",
    "appointment_policy": "Please cancel at least 24 hours before your appointment.",
    "additional_info": "We are closed on statutory holidays.",
}


@pytest.fixture
def clinic(test_session: Session) -> Clinic:
    record = Clinic(
        name="Embedding Test Clinic",
        address_line1="500 Queen Street West",
        city="Toronto",
        province="ON",
        postal_code="M5V 2B3",
        country="CA",
    )
    test_session.add(record)
    test_session.flush()
    return record


@pytest.fixture
def knowledge(test_session: Session, clinic: Clinic) -> ClinicKnowledge:
    record = ClinicKnowledge(clinic_id=clinic.id, **KNOWLEDGE)
    test_session.add(record)
    test_session.flush()
    return record


@pytest.fixture
def embedder() -> DeterministicEmbedder:
    return DeterministicEmbedder()


# checks the vector extension is installed by the migration
def test_vector_extension_is_available(test_session: Session) -> None:
    from sqlalchemy import text

    installed = test_session.execute(
        text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
    ).scalar_one_or_none()

    assert installed == 1


# checks fragments round trip through the vector column
def test_chunks_round_trip(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    stored = reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    assert stored == 6

    rows = list(
        test_session.execute(
            select(ClinicKnowledgeChunk).where(
                ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id
            )
        ).scalars()
    )

    assert len(rows) == 6
    assert all(len(row.embedding) == EMBEDDING_DIMENSIONS for row in rows)

    # the location fragment is derived from the clinic record
    assert {row.source_field for row in rows} == set(KNOWLEDGE) | {"location"}

    # fragments are stored with the label that names what they answer
    hours = next(row for row in rows if row.source_field == "insurance_info")
    assert hours.content.startswith("Insurance information: ")


# checks cosine distance ranks the relevant fragment first
def test_similarity_search_ranks_relevant_chunk_first(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    query = embedder.embed_query("where can I park for free")

    best = test_session.execute(
        select(ClinicKnowledgeChunk.source_field)
        .where(ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id)
        .order_by(ClinicKnowledgeChunk.embedding.cosine_distance(query))
        .limit(1)
    ).scalar_one()

    assert best == "parking_info"


# checks distances are ordered and bounded as cosine distance should be
def test_similarity_search_returns_ordered_distances(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    query = embedder.embed_query("cancel my appointment")
    distance = ClinicKnowledgeChunk.embedding.cosine_distance(query)

    rows = list(
        test_session.execute(
            select(ClinicKnowledgeChunk.source_field, distance)
            .where(ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id)
            .order_by(distance)
        ).all()
    )

    distances = [float(value) for _, value in rows]

    assert rows[0][0] == "appointment_policy"
    assert distances == sorted(distances)
    assert all(0.0 <= value <= 2.0 for value in distances)


# checks reindexing twice does not duplicate fragments
def test_reindex_is_idempotent(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    first = reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )
    second = reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    count = test_session.execute(
        select(ClinicKnowledgeChunk).where(
            ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id
        )
    ).scalars()

    assert first == second == 6
    assert len(list(count)) == 6


# checks a cleared field stops being retrievable
def test_cleared_field_is_removed_from_the_index(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    knowledge.parking_info = None
    test_session.flush()

    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    fields = set(
        test_session.execute(
            select(ClinicKnowledgeChunk.source_field).where(
                ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id
            )
        ).scalars()
    )

    assert "parking_info" not in fields
    assert len(fields) == 5


# checks deleting a clinic removes its fragments
def test_chunks_cascade_with_the_clinic(
    test_session: Session,
    clinic: Clinic,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=clinic.id,
    )

    clinic_id = clinic.id

    test_session.execute(delete(Clinic).where(Clinic.id == clinic_id))
    test_session.flush()

    remaining = test_session.execute(
        select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id == clinic_id)
    ).scalars()

    assert list(remaining) == []


# checks a never-indexed clinic is reported as stale
def test_unindexed_clinic_is_stale(
    test_session: Session,
    knowledge: ClinicKnowledge,
) -> None:
    assert knowledge.clinic_id in find_stale_clinics(test_session)


# checks an indexed clinic is not reported as stale
def test_indexed_clinic_is_not_stale(
    test_session: Session,
    knowledge: ClinicKnowledge,
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )
    test_session.flush()

    assert knowledge.clinic_id not in find_stale_clinics(test_session)


@pytest.fixture
def practice_knowledge(test_session: Session) -> list[PracticeKnowledge]:
    records = [
        PracticeKnowledge(
            topic="services",
            title="Services offered",
            content=(
                "Dr. Shaikh provides comprehensive eye exams, diabetic eye "
                "exams, and pre-school vision screening for children."
            ),
        ),
        PracticeKnowledge(
            topic="insurance_coverage",
            title="OHIP coverage by age",
            content=(
                "OHIP covers eye exams for patients 19 and under and patients "
                "65 and older. Other insurance is accepted, including Green "
                "Shield."
            ),
        ),
    ]

    test_session.add_all(records)
    test_session.flush()
    return records


# checks practice-wide fragments are stored without a clinic
def test_practice_chunks_have_no_clinic(
    test_session: Session,
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    stored = reindex_practice_knowledge(test_session, embedder=embedder)

    rows = list(
        test_session.execute(
            select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
        ).scalars()
    )

    assert stored == 2
    assert len(rows) == 2
    assert {row.source_field for row in rows} == {
        "services",
        "insurance_coverage",
    }
    assert all(len(row.embedding) == EMBEDDING_DIMENSIONS for row in rows)

    # the title is embedded and stored with the content
    services = next(row for row in rows if row.source_field == "services")
    assert services.content.startswith("Services offered: ")


# checks reindexing the practice twice does not duplicate fragments
def test_practice_reindex_is_idempotent(
    test_session: Session,
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    first = reindex_practice_knowledge(test_session, embedder=embedder)
    second = reindex_practice_knowledge(test_session, embedder=embedder)

    rows = test_session.execute(
        select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
    ).scalars()

    assert first == second == 2
    assert len(list(rows)) == 2


# checks reindexing one clinic leaves practice-wide fragments alone
def test_clinic_reindex_preserves_practice_chunks(
    test_session: Session,
    knowledge: ClinicKnowledge,
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    reindex_practice_knowledge(test_session, embedder=embedder)

    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    practice_rows = test_session.execute(
        select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
    ).scalars()

    assert len(list(practice_rows)) == 2


# checks reindexing the practice leaves clinic fragments alone
def test_practice_reindex_preserves_clinic_chunks(
    test_session: Session,
    knowledge: ClinicKnowledge,
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    reindex_practice_knowledge(test_session, embedder=embedder)

    clinic_rows = test_session.execute(
        select(ClinicKnowledgeChunk).where(
            ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id
        )
    ).scalars()

    assert len(list(clinic_rows)) == 6


# checks one search covers both the clinic and the practice
def test_search_spans_clinic_and_practice(
    test_session: Session,
    knowledge: ClinicKnowledge,
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    reindex_practice_knowledge(test_session, embedder=embedder)
    reindex_clinic_knowledge(
        test_session,
        embedder=embedder,
        clinic_id=knowledge.clinic_id,
    )

    query = embedder.embed_query("comprehensive eye exams for children")
    distance = ClinicKnowledgeChunk.embedding.cosine_distance(query)

    # this is the filter retrieval will use: one clinic plus the practice
    rows = list(
        test_session.execute(
            select(
                ClinicKnowledgeChunk.clinic_id,
                ClinicKnowledgeChunk.source_field,
            )
            .where(
                (ClinicKnowledgeChunk.clinic_id == knowledge.clinic_id)
                | (ClinicKnowledgeChunk.clinic_id.is_(None))
            )
            .order_by(distance)
        ).all()
    )

    assert len(rows) == 8
    assert rows[0] == (None, "services")


# checks a practice topic with no text is not indexed
def test_blank_practice_topic_is_skipped(
    test_session: Session,
    embedder: DeterministicEmbedder,
) -> None:
    test_session.add(
        PracticeKnowledge(topic="blank_topic", title="Blank", content="  ")
    )
    test_session.flush()

    assert reindex_practice_knowledge(test_session, embedder=embedder) == 0


@pytest.fixture
def catalogue(test_session: Session) -> list[AppointmentService]:
    services = [
        AppointmentService(
            name="Diabetic Eye Exam",
            summary="Screening for patients with diabetes.",
            description="A diabetic eye exam looks for retinal changes.",
            is_active=True,
        ),
        AppointmentService(
            name="Retired Test Service",
            summary="Left over from testing.",
            description="Should never be retrievable.",
            is_active=False,
        ),
    ]

    test_session.add_all(services)
    test_session.flush()
    return services


# checks active services are indexed and inactive ones are not
def test_service_fragments_follow_the_catalogue(
    test_session: Session,
    catalogue: list[AppointmentService],
    embedder: DeterministicEmbedder,
) -> None:
    stored = reindex_practice_knowledge(test_session, embedder=embedder)

    sources = set(
        test_session.execute(
            select(ClinicKnowledgeChunk.source_field).where(
                ClinicKnowledgeChunk.clinic_id.is_(None)
            )
        ).scalars()
    )

    assert stored == 1
    assert sources == {f"service:{catalogue[0].id}"}


# checks deactivating a service removes it from the assistant's reach
def test_deactivated_service_is_unindexed(
    test_session: Session,
    catalogue: list[AppointmentService],
    embedder: DeterministicEmbedder,
) -> None:
    reindex_practice_knowledge(test_session, embedder=embedder)

    catalogue[0].is_active = False
    test_session.flush()

    reindex_practice_knowledge(test_session, embedder=embedder)

    remaining = test_session.execute(
        select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
    ).scalars()

    assert list(remaining) == []


# checks services and practice topics are indexed side by side
def test_services_and_topics_are_indexed_together(
    test_session: Session,
    catalogue: list[AppointmentService],
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    stored = reindex_practice_knowledge(test_session, embedder=embedder)

    assert stored == 3


# checks a service question retrieves the service, not the policy text
def test_service_question_retrieves_the_service(
    test_session: Session,
    catalogue: list[AppointmentService],
    practice_knowledge: list[PracticeKnowledge],
    embedder: DeterministicEmbedder,
) -> None:
    reindex_practice_knowledge(test_session, embedder=embedder)

    query = embedder.embed_query("diabetic eye exam retinal changes")

    best = test_session.execute(
        select(ClinicKnowledgeChunk.source_field)
        .where(ClinicKnowledgeChunk.clinic_id.is_(None))
        .order_by(ClinicKnowledgeChunk.embedding.cosine_distance(query))
        .limit(1)
    ).scalar_one()

    assert best == f"service:{catalogue[0].id}"

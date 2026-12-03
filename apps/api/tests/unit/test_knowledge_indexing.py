"""Unit tests for clinic knowledge chunking and index refresh."""

from typing import Any

import pytest

from optometry.db.models.appointment_service import AppointmentService
from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.knowledge.embeddings import (
    EMBEDDING_DIMENSIONS,
    Embedder,
    FastEmbedEmbedder,
)
from optometry.knowledge.indexing import (
    INDEXED_FIELDS,
    build_location_chunk,
    build_service_chunks,
    chunk_clinic_knowledge,
    reindex_clinic_knowledge,
)
from tests.support import DeterministicEmbedder


def build_clinic() -> Clinic:
    return Clinic(
        id=1,
        name="HavenView Optics",
        address_line1="4865 Sheppard Ave E",
        address_line2="Unit 4",
        city="Scarborough",
        province="ON",
        postal_code="M1S 3A6",
        country="CA",
    )


class FakeSession:
    """Records the operations reindexing performs."""

    def __init__(
        self,
        knowledge: ClinicKnowledge | None,
        clinic: Clinic | None = None,
    ) -> None:
        self.knowledge = knowledge
        self.clinic = build_clinic() if clinic is None else clinic
        self.deletes = 0
        self.added: list[Any] = []
        self.flushes = 0

    def execute(self, statement: Any) -> None:
        self.deletes += 1

    def get(self, model: Any, identity: Any) -> Any:
        if model is Clinic:
            return self.clinic

        return self.knowledge

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    def flush(self) -> None:
        self.flushes += 1


def build_knowledge(**values: str | None) -> ClinicKnowledge:
    return ClinicKnowledge(clinic_id=1, **values)


# checks every populated field becomes one labelled fragment
def test_each_field_becomes_one_chunk() -> None:
    knowledge = build_knowledge(
        hours_info="Thursdays 5:30 PM to 8:00 PM and Sundays 11:00 AM to 5:00 PM.",
        insurance_info="We accept most major vision plans.",
        parking_info="Free parking behind the building.",
        accessibility_info="Step-free entrance and an elevator.",
        appointment_policy="Cancel at least 24 hours ahead.",
        additional_info="Closed on statutory holidays.",
    )

    chunks = chunk_clinic_knowledge(knowledge)

    assert [field for field, _ in chunks] == list(INDEXED_FIELDS)
    assert len(chunks) == 6


# checks opening hours are indexed first, being the most asked question
def test_hours_are_indexed() -> None:
    chunks = chunk_clinic_knowledge(
        build_knowledge(hours_info="Sundays 11:00 AM to 5:00 PM.")
    )

    assert chunks == [("hours_info", "Opening hours: Sundays 11:00 AM to 5:00 PM.")]
    assert INDEXED_FIELDS[0] == "hours_info"


# checks empty fields are not indexed
def test_empty_fields_are_skipped() -> None:
    knowledge = build_knowledge(
        insurance_info="We accept most major vision plans.",
        parking_info=None,
        accessibility_info="",
        appointment_policy="   ",
        additional_info=None,
    )

    chunks = chunk_clinic_knowledge(knowledge)

    assert chunks == [
        ("insurance_info", "Insurance information: We accept most major vision plans."),
    ]


# checks stored text is normalised before embedding
def test_whitespace_is_collapsed() -> None:
    knowledge = build_knowledge(
        parking_info="  Free   parking\n\nbehind  the building. \t",
    )

    chunks = chunk_clinic_knowledge(knowledge)

    assert chunks == [("parking_info", "Parking: Free parking behind the building.")]


# checks a record with nothing to index produces no fragments
def test_blank_record_produces_no_chunks() -> None:
    assert chunk_clinic_knowledge(build_knowledge()) == []


# checks reindexing clears old fragments before writing new ones
def test_reindex_replaces_existing_chunks() -> None:
    knowledge = build_knowledge(
        parking_info="Free parking behind the building.",
        insurance_info="We accept most major vision plans.",
    )
    session = FakeSession(knowledge)
    embedder = DeterministicEmbedder()

    stored = reindex_clinic_knowledge(
        session,  # type: ignore[arg-type]
        embedder=embedder,
        clinic_id=1,
    )

    assert stored == 3
    assert session.deletes == 1
    assert len(session.added) == 3
    assert session.flushes == 1

    # one batched embedding call, not one call per fragment
    assert len(embedder.document_calls) == 1


# checks stored vectors match the configured width
def test_stored_vectors_have_the_configured_width() -> None:
    session = FakeSession(
        build_knowledge(parking_info="Free parking behind the building.")
    )

    reindex_clinic_knowledge(
        session,  # type: ignore[arg-type]
        embedder=DeterministicEmbedder(),
        clinic_id=1,
    )

    assert len(session.added[0].embedding) == EMBEDDING_DIMENSIONS


# checks fragments carry the field they came from
def test_chunks_record_their_source_field() -> None:
    session = FakeSession(
        build_knowledge(
            parking_info="Free parking behind the building.",
            insurance_info="We accept most major vision plans.",
        )
    )

    reindex_clinic_knowledge(
        session,  # type: ignore[arg-type]
        embedder=DeterministicEmbedder(),
        clinic_id=1,
    )

    assert {chunk.source_field for chunk in session.added} == {
        "location",
        "parking_info",
        "insurance_info",
    }


# checks a clinic without knowledge still gets its location indexed
def test_reindex_without_knowledge_stores_location() -> None:
    session = FakeSession(None)

    stored = reindex_clinic_knowledge(
        session,  # type: ignore[arg-type]
        embedder=DeterministicEmbedder(),
        clinic_id=1,
    )

    assert stored == 1
    assert session.deletes == 1
    assert [chunk.source_field for chunk in session.added] == ["location"]


# checks a missing clinic only clears its old fragments
def test_reindex_without_clinic_stores_nothing() -> None:
    session = FakeSession(None, clinic=None)
    session.clinic = None

    stored = reindex_clinic_knowledge(
        session,  # type: ignore[arg-type]
        embedder=DeterministicEmbedder(),
        clinic_id=1,
    )

    assert stored == 0
    assert session.deletes == 1
    assert session.added == []


# checks the location fragment is built from the clinic record
def test_location_chunk_describes_the_clinic() -> None:
    field, content = build_location_chunk(build_clinic())

    assert field == "location"
    assert "HavenView Optics" in content
    assert "4865 Sheppard Ave E" in content
    assert "Unit 4" in content
    assert "M1S 3A6" in content


# checks a misbehaving embedder fails loudly rather than storing bad rows
def test_vector_count_mismatch_is_rejected() -> None:
    class ShortEmbedder:
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[0.0] * EMBEDDING_DIMENSIONS]

        def embed_query(self, text: str) -> list[float]:
            return [0.0] * EMBEDDING_DIMENSIONS

    session = FakeSession(
        build_knowledge(
            parking_info="Free parking behind the building.",
            insurance_info="We accept most major vision plans.",
        )
    )

    with pytest.raises(ValueError):
        reindex_clinic_knowledge(
            session,  # type: ignore[arg-type]
            embedder=ShortEmbedder(),
            clinic_id=1,
        )

    assert session.added == []


# checks the test double and the real embedder share one interface
@pytest.mark.parametrize(
    "candidate",
    [DeterministicEmbedder(), FastEmbedEmbedder()],
)
def test_embedders_satisfy_the_protocol(candidate: object) -> None:
    assert isinstance(candidate, Embedder)


# checks similar text embeds closer than unrelated text
def test_deterministic_embedder_orders_by_overlap() -> None:
    embedder = DeterministicEmbedder()

    query = embedder.embed_query("free parking behind the building")
    related = embedder.embed_documents(["parking behind the building is free"])[0]
    unrelated = embedder.embed_documents(["we accept most major vision plans"])[0]

    def dot(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))

    assert dot(query, related) > dot(query, unrelated)


# checks each bookable service becomes one fragment
def test_service_chunks_are_derived_from_the_catalogue() -> None:
    services = [
        AppointmentService(
            id=1,
            name="Diabetic Eye Exam",
            summary="Screening for patients with diabetes.",
            description="A diabetic eye exam looks for retinal changes.",
        ),
        AppointmentService(
            id=2,
            name="Pre-School Vision Screening",
            summary="A vision check for young children.",
            description=None,
        ),
    ]

    chunks = build_service_chunks(services)

    assert chunks == [
        (
            "service:1",
            "Diabetic Eye Exam. A diabetic eye exam looks for retinal changes.",
        ),
        (
            "service:2",
            "Pre-School Vision Screening. A vision check for young children.",
        ),
    ]


# checks a service with no text still produces a fragment with its name
def test_service_chunk_falls_back_to_the_name() -> None:
    chunks = build_service_chunks(
        [
            AppointmentService(
                id=7,
                name="Contact Lens Fitting",
                summary=None,
                description=None,
            )
        ]
    )

    assert chunks == [("service:7", "Contact Lens Fitting.")]


# checks derived service fragments cannot collide with a practice topic
def test_service_fields_cannot_collide_with_topic_slugs() -> None:
    import re

    from optometry.schemas.practice_knowledge import TOPIC_PATTERN

    field, _ = build_service_chunks(
        [
            AppointmentService(
                id=1,
                name="Comprehensive Eye Exam",
                summary=None,
                description=None,
            )
        ]
    )[0]

    assert re.match(TOPIC_PATTERN, field) is None

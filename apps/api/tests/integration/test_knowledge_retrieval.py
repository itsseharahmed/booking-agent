"""Semantic retrieval scoping, limits and thresholds."""

import pytest
from sqlalchemy.orm import Session

from optometry.db.models.clinic import Clinic
from optometry.db.models.clinic_knowledge import ClinicKnowledge
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.knowledge.indexing import (
    reindex_clinic_knowledge,
    reindex_practice_knowledge,
)
from optometry.knowledge.retrieval import MAX_RESULTS, search_knowledge
from tests.support import DeterministicEmbedder


@pytest.fixture
def embedder() -> DeterministicEmbedder:
    return DeterministicEmbedder()


def make_clinic(db: Session, name: str, *, active: bool = True) -> Clinic:
    clinic = Clinic(
        name=name,
        address_line1="4865 Sheppard Ave E",
        city="Scarborough",
        province="ON",
        postal_code="M1S 3A6",
        country="CA",
        is_active=active,
    )
    db.add(clinic)
    db.flush()
    return clinic


@pytest.fixture
def indexed(
    test_session: Session,
    embedder: DeterministicEmbedder,
) -> tuple[Clinic, Clinic]:
    test_session.add_all(
        [
            PracticeKnowledge(
                topic="private_insurance",
                title="Private and workplace insurance",
                content="Green Shield plans are accepted.",
            ),
            PracticeKnowledge(
                topic="walk_ins",
                title="Booking and walk-ins",
                content="Patients may walk in without an appointment.",
            ),
        ]
    )

    first = make_clinic(test_session, "HavenView Optics")
    second = make_clinic(test_session, "Lawrence Optical")

    test_session.add_all(
        [
            ClinicKnowledge(
                clinic_id=first.id,
                hours_info="Thursdays 5:30 PM to 8:00 PM.",
            ),
            ClinicKnowledge(
                clinic_id=second.id,
                hours_info="Mondays 9:00 AM to 4:00 PM.",
            ),
        ]
    )
    test_session.flush()

    reindex_practice_knowledge(test_session, embedder=embedder)
    reindex_clinic_knowledge(test_session, embedder=embedder, clinic_id=first.id)
    reindex_clinic_knowledge(test_session, embedder=embedder, clinic_id=second.id)

    return first, second


# checks a clinic search returns that clinic and the practice, not others
def test_clinic_scope_excludes_other_clinics(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    first, second = indexed

    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="Green Shield plans are accepted walk in",
        clinic_id=first.id,
        max_distance=1.0,
    )

    clinic_ids = {match.clinic_id for match in matches}

    assert matches
    assert second.id not in clinic_ids
    assert clinic_ids <= {None, first.id}


# checks an unscoped search can reach every active clinic
def test_unscoped_search_reaches_all_clinics(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    _, second = indexed

    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="Mondays 9:00 AM to 4:00 PM",
        max_distance=1.0,
    )

    assert matches[0].clinic_id == second.id
    assert matches[0].source == "hours_info"


# checks an inactive clinic's information is never returned
def test_inactive_clinic_is_excluded(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    _, second = indexed

    second.is_active = False
    test_session.flush()

    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="Mondays 9:00 AM to 4:00 PM",
        max_distance=1.0,
    )

    assert all(match.clinic_id != second.id for match in matches)


# checks practice-wide information survives the active-clinic filter
def test_practice_information_is_always_searchable(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="Green Shield plans are accepted",
        max_distance=1.0,
    )

    assert matches[0].clinic_id is None
    assert matches[0].source == "private_insurance"


# checks the result count is capped
def test_results_are_limited(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="appointment",
        max_distance=1.0,
    )

    assert len(matches) <= MAX_RESULTS


# checks a distant match is dropped rather than returned
def test_distance_threshold_drops_weak_matches(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="completely unrelated subject matter entirely",
        max_distance=0.05,
    )

    assert matches == []


# checks results come back closest first
def test_results_are_ordered_by_distance(
    test_session: Session,
    embedder: DeterministicEmbedder,
    indexed: tuple[Clinic, Clinic],
) -> None:
    matches = search_knowledge(
        test_session,
        embedder=embedder,
        question="Green Shield plans are accepted",
        max_distance=1.0,
    )

    distances = [match.distance for match in matches]

    assert distances == sorted(distances)


# checks a blank question is not sent to the database
def test_blank_question_returns_nothing(
    test_session: Session,
    embedder: DeterministicEmbedder,
) -> None:
    assert search_knowledge(test_session, embedder=embedder, question="   ") == []
    assert embedder.query_calls == []


# checks an invalid limit is rejected
def test_invalid_limit_is_rejected(
    test_session: Session,
    embedder: DeterministicEmbedder,
) -> None:
    with pytest.raises(ValueError):
        search_knowledge(
            test_session,
            embedder=embedder,
            question="when are you open",
            limit=0,
        )

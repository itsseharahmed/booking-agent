"""Integration tests for practice-wide knowledge management."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.admin_practice_knowledge import (
    get_practice_embedder,
    router,
)
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import (
    create_admin_access_token,
    hash_password,
)
from optometry.db.models.admin import ADMIN_ROLE_OWNER, Admin
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
from optometry.db.models.practice_knowledge import PracticeKnowledge
from optometry.db.session import get_db
from tests.support import DeterministicEmbedder


@pytest.fixture
def admin_client(test_session: Session) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db

    # never download the real embedding model inside the test suite
    app.dependency_overrides[get_practice_embedder] = DeterministicEmbedder

    # the router requires an authenticated administrator
    admin = Admin(
        email=f"practice-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=ADMIN_ROLE_OWNER,
        is_active=True,
    )
    test_session.add(admin)
    test_session.flush()

    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=get_jwt_secret_key(),
    )

    with TestClient(app) as client:
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client

    app.dependency_overrides.clear()


def practice_chunks(db: Session) -> list[ClinicKnowledgeChunk]:
    return list(
        db.execute(
            select(ClinicKnowledgeChunk).where(ClinicKnowledgeChunk.clinic_id.is_(None))
        ).scalars()
    )


# checks authentication is required
def test_practice_knowledge_requires_authentication() -> None:
    app = FastAPI()
    app.include_router(router)

    with TestClient(app) as client:
        assert client.get("/admin/practice-knowledge").status_code == 401


# checks an empty store lists nothing
def test_list_is_empty_without_topics(admin_client: TestClient) -> None:
    response = admin_client.get("/admin/practice-knowledge")

    assert response.status_code == 200
    assert response.json() == []


# checks a new topic is created and indexed
def test_topic_is_created_and_indexed(
    admin_client: TestClient,
    test_session: Session,
) -> None:
    response = admin_client.put(
        "/admin/practice-knowledge/ohip_by_age",
        json={
            "title": "OHIP coverage by age",
            "content": "OHIP covers patients 19 and under and 65 and older.",
        },
    )

    assert response.status_code == 200
    assert response.json()["topic"] == "ohip_by_age"
    assert response.json()["title"] == "OHIP coverage by age"

    chunks = practice_chunks(test_session)

    assert len(chunks) == 1
    assert chunks[0].source_field == "ohip_by_age"
    # the title is embedded with the content
    assert chunks[0].content.startswith("OHIP coverage by age: ")


# checks an existing topic is replaced rather than duplicated
def test_topic_is_updated_in_place(
    admin_client: TestClient,
    test_session: Session,
) -> None:
    for content in ("First wording.", "Second wording."):
        admin_client.put(
            "/admin/practice-knowledge/cancellation",
            json={"title": "Cancelling an appointment", "content": content},
        )

    topics = list(test_session.execute(select(PracticeKnowledge)).scalars())

    assert len(topics) == 1
    assert topics[0].content == "Second wording."
    assert len(practice_chunks(test_session)) == 1


# checks a stored topic can be read back
def test_topic_can_be_fetched(admin_client: TestClient) -> None:
    admin_client.put(
        "/admin/practice-knowledge/walk_ins",
        json={"title": "Walk-ins", "content": "Walk-ins are welcome."},
    )

    response = admin_client.get("/admin/practice-knowledge/walk_ins")

    assert response.status_code == 200
    assert response.json()["content"] == "Walk-ins are welcome."


# checks a missing topic reports not found
def test_missing_topic_returns_404(admin_client: TestClient) -> None:
    assert admin_client.get("/admin/practice-knowledge/nothing_here").status_code == 404


# checks deleting a topic removes it from the index too
def test_topic_is_deleted_and_unindexed(
    admin_client: TestClient,
    test_session: Session,
) -> None:
    admin_client.put(
        "/admin/practice-knowledge/services",
        json={"title": "Services", "content": "Comprehensive eye exams."},
    )

    assert len(practice_chunks(test_session)) == 1

    response = admin_client.delete("/admin/practice-knowledge/services")

    assert response.status_code == 204
    assert test_session.get(PracticeKnowledge, "services") is None
    assert practice_chunks(test_session) == []


# checks deleting a missing topic reports not found
def test_deleting_missing_topic_returns_404(admin_client: TestClient) -> None:
    assert (
        admin_client.delete("/admin/practice-knowledge/nothing_here").status_code == 404
    )


# checks topics are listed in a stable order
def test_topics_are_listed_alphabetically(admin_client: TestClient) -> None:
    for topic in ("walk_ins", "credentials", "ohip_by_age"):
        admin_client.put(
            f"/admin/practice-knowledge/{topic}",
            json={"title": topic, "content": f"Content for {topic}."},
        )

    topics = [
        row["topic"] for row in admin_client.get("/admin/practice-knowledge").json()
    ]

    assert topics == ["credentials", "ohip_by_age", "walk_ins"]


# checks a topic slug is validated
@pytest.mark.parametrize(
    "topic",
    ["Has-Caps", "has spaces", "1leading_digit", "x", "has.dots"],
)
def test_invalid_topic_slug_is_rejected(
    admin_client: TestClient,
    topic: str,
) -> None:
    response = admin_client.put(
        f"/admin/practice-knowledge/{topic}",
        json={"title": "Title", "content": "Content."},
    )

    assert response.status_code == 422


# checks empty content is rejected
@pytest.mark.parametrize(
    "payload",
    [
        {"title": "", "content": "Something."},
        {"title": "Title", "content": ""},
        {"title": "Title"},
        {"content": "Something."},
        {"title": "Title", "content": "Something.", "extra": "field"},
    ],
)
def test_invalid_payload_is_rejected(
    admin_client: TestClient,
    payload: dict[str, str],
) -> None:
    response = admin_client.put(
        "/admin/practice-knowledge/some_topic",
        json=payload,
    )

    assert response.status_code == 422

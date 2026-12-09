"""The service catalogue and the knowledge index must not drift apart."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from optometry.api.services import get_service_embedder, router
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import create_admin_access_token, hash_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, Admin
from optometry.db.models.clinic_knowledge_chunk import ClinicKnowledgeChunk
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
    app.dependency_overrides[get_service_embedder] = DeterministicEmbedder

    admin = Admin(
        email=f"service-index-{uuid4().hex}@example.com",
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


def service_fragments(db: Session) -> dict[str, str]:
    """Return the practice-wide service fragments, keyed by source field."""
    rows = db.execute(
        select(ClinicKnowledgeChunk).where(
            ClinicKnowledgeChunk.clinic_id.is_(None),
            ClinicKnowledgeChunk.source_field.startswith("service:"),
        )
    ).scalars()

    return {row.source_field: row.content for row in rows}


# checks a new service is searchable straight away
def test_create_service_indexes_it(
    admin_client: TestClient, test_session: Session
) -> None:
    response = admin_client.post(
        "/services",
        json={
            "name": "Myopia Control Consultation",
            "summary": "Slowing the progression of short-sightedness.",
            "description": "A full myopia control assessment for children.",
        },
    )

    assert response.status_code == 201
    service_id = response.json()["id"]

    fragments = service_fragments(test_session)

    assert f"service:{service_id}" in fragments
    assert "myopia control" in fragments[f"service:{service_id}"].lower()


# checks an edited description replaces the indexed wording
def test_update_service_reindexes_the_new_wording(
    admin_client: TestClient, test_session: Session
) -> None:
    created = admin_client.post(
        "/services",
        json={
            "name": "Dry Eye Assessment",
            "summary": "Original summary.",
            "description": "Original description of the assessment.",
        },
    )
    service_id = created.json()["id"]

    assert (
        "original description"
        in service_fragments(test_session)[f"service:{service_id}"].lower()
    )

    response = admin_client.patch(
        f"/services/{service_id}",
        json={"description": "Tear film analysis and a treatment plan."},
    )

    assert response.status_code == 200

    indexed = service_fragments(test_session)[f"service:{service_id}"].lower()

    # the stale wording is the bug this test exists to catch
    assert "original description" not in indexed
    assert "tear film analysis" in indexed


# checks deactivating a service takes it out of the index
def test_deactivating_a_service_removes_its_fragment(
    admin_client: TestClient, test_session: Session
) -> None:
    created = admin_client.post(
        "/services",
        json={
            "name": "Retired Screening",
            "summary": "No longer offered.",
            "description": "A screening the practice has stopped offering.",
        },
    )
    service_id = created.json()["id"]

    assert f"service:{service_id}" in service_fragments(test_session)

    response = admin_client.patch(
        f"/services/{service_id}",
        json={"is_active": False},
    )

    assert response.status_code == 200
    assert f"service:{service_id}" not in service_fragments(test_session)


# checks a hard delete also clears the index
def test_delete_service_removes_its_fragment(
    admin_client: TestClient, test_session: Session
) -> None:
    created = admin_client.post(
        "/services",
        json={
            "name": "Mistaken Entry",
            "summary": "Added by accident.",
            "description": "A service that should never have been created.",
        },
    )
    service_id = created.json()["id"]

    assert f"service:{service_id}" in service_fragments(test_session)

    response = admin_client.delete(f"/services/{service_id}")

    assert response.status_code == 204
    assert f"service:{service_id}" not in service_fragments(test_session)

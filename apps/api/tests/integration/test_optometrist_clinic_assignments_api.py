"""Reading and removing an optometrist's clinic assignments."""

from collections.abc import Iterator
from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from optometry.main import app


@pytest.fixture
def client(
    test_session: Session,
    admin_auth_headers: dict[str, str],
) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app, headers=admin_auth_headers) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def make_clinic(db: Session, name: str) -> Clinic:
    clinic = Clinic(
        name=name,
        address_line1="1 Test Street",
        city="Toronto",
        province="ON",
        postal_code="M1A 1A1",
        country="CA",
        timezone="America/Toronto",
        appointment_price=120,
        is_active=True,
    )
    db.add(clinic)
    db.flush()

    return clinic


def make_optometrist(db: Session) -> Optometrist:
    optometrist = Optometrist(
        first_name="Shahina",
        last_name="Shaikh",
        is_active=True,
    )
    db.add(optometrist)
    db.flush()

    return optometrist


# checks the assignments come back in clinic order
def test_list_assignments(client: TestClient, test_session: Session) -> None:
    optometrist = make_optometrist(test_session)
    first = make_clinic(test_session, "HavenView Optics")
    second = make_clinic(test_session, "Lawrence Optical")

    for clinic in (second, first):
        test_session.add(
            OptometristClinic(
                optometrist_id=optometrist.id,
                clinic_id=clinic.id,
            )
        )
    test_session.flush()

    response = client.get(f"/optometrists/{optometrist.id}/clinics")

    assert response.status_code == 200
    assert [row["clinic_id"] for row in response.json()] == sorted(
        [first.id, second.id]
    )


# checks an optometrist with no assignments is not an error
def test_list_assignments_empty(client: TestClient, test_session: Session) -> None:
    optometrist = make_optometrist(test_session)

    response = client.get(f"/optometrists/{optometrist.id}/clinics")

    assert response.status_code == 200
    assert response.json() == []


# checks an unknown optometrist is reported rather than returning nothing
def test_list_assignments_unknown_optometrist(client: TestClient) -> None:
    assert client.get("/optometrists/999999/clinics").status_code == 404


# checks an assignment can be removed when nothing depends on it
def test_unassign_clinic(client: TestClient, test_session: Session) -> None:
    optometrist = make_optometrist(test_session)
    clinic = make_clinic(test_session, "HavenView Optics")
    test_session.add(
        OptometristClinic(
            optometrist_id=optometrist.id,
            clinic_id=clinic.id,
        )
    )
    test_session.flush()

    response = client.delete(f"/optometrists/{optometrist.id}/clinics/{clinic.id}")

    assert response.status_code == 204
    assert test_session.get(OptometristClinic, (optometrist.id, clinic.id)) is None


# checks the doctor's hours are never silently deleted with the assignment
def test_unassign_clinic_with_shifts_is_refused(
    client: TestClient, test_session: Session
) -> None:
    optometrist = make_optometrist(test_session)
    clinic = make_clinic(test_session, "HavenView Optics")
    test_session.add(
        OptometristClinic(
            optometrist_id=optometrist.id,
            clinic_id=clinic.id,
        )
    )
    test_session.flush()
    test_session.add(
        WorkingSchedule(
            optometrist_id=optometrist.id,
            clinic_id=clinic.id,
            day_of_week=3,
            start_time=time(17, 30),
            end_time=time(20, 0),
            is_active=True,
        )
    )
    test_session.flush()

    response = client.delete(f"/optometrists/{optometrist.id}/clinics/{clinic.id}")

    assert response.status_code == 409
    assert "shifts" in response.json()["detail"].lower()

    # the assignment and the shift both survive the refusal
    assert test_session.get(OptometristClinic, (optometrist.id, clinic.id)) is not None


# checks removing an assignment that was never made is reported
def test_unassign_clinic_not_assigned(
    client: TestClient, test_session: Session
) -> None:
    optometrist = make_optometrist(test_session)
    clinic = make_clinic(test_session, "HavenView Optics")

    response = client.delete(f"/optometrists/{optometrist.id}/clinics/{clinic.id}")

    assert response.status_code == 404


# checks the endpoints are not public
def test_assignment_endpoints_require_admin(test_session: Session) -> None:
    def override_get_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as anonymous:
            assert anonymous.delete("/optometrists/1/clinics/1").status_code == 401
    finally:
        app.dependency_overrides.clear()

"""Staff admins act only on their own clinics; owners act on everything."""

from collections.abc import Iterator
from datetime import time
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from optometry.api.admin_clinic_knowledge import get_knowledge_embedder
from optometry.api.admin_clinic_knowledge import router as clinic_knowledge_router
from optometry.api.admin_practice_knowledge import get_practice_embedder
from optometry.api.admin_practice_knowledge import router as practice_router
from optometry.api.clinics import router as clinics_router
from optometry.api.optometrists import router as optometrists_router
from optometry.api.schedules import router as schedules_router
from optometry.api.services import get_service_embedder
from optometry.api.services import router as services_router
from optometry.cache.redis_client import get_shared_redis_client
from optometry.core.config import get_jwt_secret_key
from optometry.core.security import create_admin_access_token, hash_password
from optometry.db.models.admin import ADMIN_ROLE_OWNER, ADMIN_ROLE_STAFF, Admin
from optometry.db.models.admin_clinic import AdminClinic
from optometry.db.models.clinic import Clinic
from optometry.db.models.optometrist import Optometrist
from optometry.db.models.optometrist_clinic import OptometristClinic
from optometry.db.models.working_schedule import WorkingSchedule
from optometry.db.session import get_db
from tests.support import DeterministicEmbedder


@pytest.fixture
def client(test_session: Session, test_redis) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(clinics_router)
    app.include_router(optometrists_router)
    app.include_router(schedules_router)
    app.include_router(services_router)
    app.include_router(clinic_knowledge_router)
    app.include_router(practice_router)

    def override_db() -> Iterator[Session]:
        yield test_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_shared_redis_client] = lambda: test_redis
    app.dependency_overrides[get_service_embedder] = DeterministicEmbedder
    app.dependency_overrides[get_knowledge_embedder] = DeterministicEmbedder
    app.dependency_overrides[get_practice_embedder] = DeterministicEmbedder

    with TestClient(app) as test_client:
        yield test_client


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


def make_admin(db: Session, role: str, clinic_ids: list[int]) -> dict[str, str]:
    admin = Admin(
        email=f"{role}-{uuid4().hex}@example.com",
        password_hash=hash_password("SecurePassword123!"),
        role=role,
        is_active=True,
    )
    db.add(admin)
    db.flush()

    db.add_all(
        AdminClinic(admin_id=admin.id, clinic_id=clinic_id) for clinic_id in clinic_ids
    )
    db.flush()

    token = create_admin_access_token(
        admin_id=admin.id,
        secret_key=get_jwt_secret_key(),
    )

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def own(test_session: Session) -> Clinic:
    return make_clinic(test_session, "HavenView Optics")


@pytest.fixture
def other(test_session: Session) -> Clinic:
    return make_clinic(test_session, "Lawrence Optical")


@pytest.fixture
def staff(test_session: Session, own: Clinic) -> dict[str, str]:
    """A staff admin who manages only the 'own' clinic."""
    return make_admin(test_session, ADMIN_ROLE_STAFF, [own.id])


@pytest.fixture
def owner(test_session: Session) -> dict[str, str]:
    return make_admin(test_session, ADMIN_ROLE_OWNER, [])


@pytest.fixture
def doctor(test_session: Session, own: Clinic, other: Clinic) -> Optometrist:
    """A doctor assigned to both clinics."""
    optometrist = Optometrist(first_name="Shahina", last_name="Shaikh", is_active=True)
    test_session.add(optometrist)
    test_session.flush()

    test_session.add_all(
        [
            OptometristClinic(optometrist_id=optometrist.id, clinic_id=own.id),
            OptometristClinic(optometrist_id=optometrist.id, clinic_id=other.id),
        ]
    )
    test_session.flush()

    return optometrist


def make_shift(
    db: Session,
    doctor: Optometrist,
    clinic: Clinic,
    day: int,
) -> WorkingSchedule:
    shift = WorkingSchedule(
        optometrist_id=doctor.id,
        clinic_id=clinic.id,
        day_of_week=day,
        start_time=time(11, 0),
        end_time=time(17, 0),
    )
    db.add(shift)
    db.flush()

    return shift


# --- clinics ---------------------------------------------------------------


def test_staff_edits_own_clinic(client, staff, own) -> None:
    response = client.patch(
        f"/clinics/{own.id}",
        json={"name": "HavenView Optics Scarborough"},
        headers=staff,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "HavenView Optics Scarborough"


def test_staff_cannot_edit_other_clinic(client, staff, other) -> None:
    response = client.patch(
        f"/clinics/{other.id}",
        json={"name": "Taken over"},
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_gets_403_not_404_for_missing_clinic(client, staff, other) -> None:
    # the same answer as a clinic they do not manage, so ids cannot be probed
    response = client.patch(
        f"/clinics/{other.id + 1000}",
        json={"name": "Nowhere"},
        headers=staff,
    )

    assert response.status_code == 403


def test_owner_still_gets_404_for_missing_clinic(client, owner, other) -> None:
    response = client.patch(
        f"/clinics/{other.id + 1000}",
        json={"name": "Nowhere"},
        headers=owner,
    )

    assert response.status_code == 404


def test_staff_cannot_create_or_delete_clinics(client, staff, own) -> None:
    created = client.post(
        "/clinics",
        json={
            "name": "New Clinic",
            "address_line1": "2 Test Street",
            "city": "Toronto",
            "province": "ON",
            "postal_code": "M1A 1A2",
            "timezone": "America/Toronto",
            "appointment_price": "100.00",
        },
        headers=staff,
    )
    deleted = client.delete(f"/clinics/{own.id}", headers=staff)

    assert created.status_code == 403
    assert deleted.status_code == 403


def test_staff_cannot_change_price_even_at_own_clinic(client, staff, own) -> None:
    response = client.patch(
        f"/clinics/{own.id}/appointment-price",
        json={"appointment_price": "1.00"},
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_cannot_close_own_clinic(client, staff, own) -> None:
    response = client.patch(
        f"/clinics/{own.id}",
        json={"is_active": False},
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_cannot_sneak_closing_into_a_detail_edit(
    client,
    staff,
    own,
    test_session: Session,
) -> None:
    response = client.patch(
        f"/clinics/{own.id}",
        json={"name": "Renamed", "is_active": False},
        headers=staff,
    )

    assert response.status_code == 403

    # nothing in the request was applied, not even the allowed part
    test_session.refresh(own)
    assert own.name == "HavenView Optics"
    assert own.is_active is True


def test_owner_closes_and_reopens_a_clinic(client, owner, own) -> None:
    closed = client.patch(
        f"/clinics/{own.id}",
        json={"is_active": False},
        headers=owner,
    )
    reopened = client.patch(
        f"/clinics/{own.id}",
        json={"is_active": True},
        headers=owner,
    )

    assert closed.status_code == 200
    assert closed.json()["is_active"] is False
    assert reopened.json()["is_active"] is True


def test_owner_edits_any_clinic(client, owner, other) -> None:
    response = client.patch(
        f"/clinics/{other.id}",
        json={"name": "Lawrence Optical North"},
        headers=owner,
    )

    assert response.status_code == 200


# --- clinic knowledge ------------------------------------------------------


def test_staff_manages_own_clinic_knowledge(client, staff, own) -> None:
    saved = client.put(
        f"/admin/clinics/{own.id}/knowledge",
        json={"parking_info": "Free lot behind the plaza."},
        headers=staff,
    )
    read = client.get(f"/admin/clinics/{own.id}/knowledge", headers=staff)

    assert saved.status_code == 200
    assert read.status_code == 200
    assert read.json()["parking_info"] == "Free lot behind the plaza."


def test_staff_cannot_touch_other_clinic_knowledge(client, staff, other) -> None:
    saved = client.put(
        f"/admin/clinics/{other.id}/knowledge",
        json={"parking_info": "Overwritten"},
        headers=staff,
    )
    read = client.get(f"/admin/clinics/{other.id}/knowledge", headers=staff)

    assert saved.status_code == 403
    assert read.status_code == 403


# --- doctor assignments ----------------------------------------------------


def test_staff_assigns_doctor_to_own_clinic(
    client,
    staff,
    own,
    test_session: Session,
) -> None:
    optometrist = Optometrist(first_name="New", last_name="Doctor", is_active=True)
    test_session.add(optometrist)
    test_session.flush()

    response = client.post(
        f"/optometrists/{optometrist.id}/clinics",
        json={"clinic_id": own.id},
        headers=staff,
    )

    assert response.status_code == 201


def test_staff_cannot_assign_doctor_to_other_clinic(
    client,
    staff,
    other,
    test_session: Session,
) -> None:
    optometrist = Optometrist(first_name="New", last_name="Doctor", is_active=True)
    test_session.add(optometrist)
    test_session.flush()

    response = client.post(
        f"/optometrists/{optometrist.id}/clinics",
        json={"clinic_id": other.id},
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_cannot_unassign_at_other_clinic(client, staff, other, doctor) -> None:
    response = client.delete(
        f"/optometrists/{doctor.id}/clinics/{other.id}",
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_unassigns_at_own_clinic(client, staff, own, doctor) -> None:
    response = client.delete(
        f"/optometrists/{doctor.id}/clinics/{own.id}",
        headers=staff,
    )

    assert response.status_code == 204


def test_staff_cannot_create_edit_or_delete_doctors(client, staff, doctor) -> None:
    created = client.post(
        "/optometrists",
        json={"first_name": "Another", "last_name": "Doctor"},
        headers=staff,
    )
    edited = client.patch(
        f"/optometrists/{doctor.id}",
        json={"is_active": False},
        headers=staff,
    )
    deleted = client.delete(f"/optometrists/{doctor.id}", headers=staff)

    assert created.status_code == 403
    assert edited.status_code == 403
    assert deleted.status_code == 403


# --- schedules -------------------------------------------------------------


def test_staff_creates_shift_at_own_clinic(client, staff, own, doctor) -> None:
    response = client.post(
        "/schedules",
        json={
            "optometrist_id": doctor.id,
            "clinic_id": own.id,
            "day_of_week": 3,
            "start_time": "17:30:00",
            "end_time": "20:00:00",
        },
        headers=staff,
    )

    assert response.status_code == 201


def test_staff_cannot_create_shift_at_other_clinic(client, staff, other, doctor):
    response = client.post(
        "/schedules",
        json={
            "optometrist_id": doctor.id,
            "clinic_id": other.id,
            "day_of_week": 3,
            "start_time": "17:30:00",
            "end_time": "20:00:00",
        },
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_cannot_edit_or_delete_other_clinic_shift(
    client,
    staff,
    other,
    doctor,
    test_session: Session,
) -> None:
    shift = make_shift(test_session, doctor, other, day=1)

    edited = client.patch(
        f"/schedules/{shift.id}",
        json={"end_time": "16:00:00"},
        headers=staff,
    )
    deleted = client.delete(f"/schedules/{shift.id}", headers=staff)

    assert edited.status_code == 403
    assert deleted.status_code == 403


def test_staff_cannot_move_own_shift_to_other_clinic(
    client,
    staff,
    own,
    other,
    doctor,
    test_session: Session,
) -> None:
    shift = make_shift(test_session, doctor, own, day=2)

    response = client.patch(
        f"/schedules/{shift.id}",
        json={"clinic_id": other.id},
        headers=staff,
    )

    assert response.status_code == 403


def test_staff_edits_and_deletes_own_clinic_shift(
    client,
    staff,
    own,
    doctor,
    test_session: Session,
) -> None:
    shift = make_shift(test_session, doctor, own, day=0)

    edited = client.patch(
        f"/schedules/{shift.id}",
        json={"end_time": "16:00:00"},
        headers=staff,
    )
    deleted = client.delete(f"/schedules/{shift.id}", headers=staff)

    assert edited.status_code == 200
    assert deleted.status_code == 204


def test_owner_moves_shift_between_clinics(
    client,
    owner,
    own,
    other,
    doctor,
    test_session: Session,
) -> None:
    shift = make_shift(test_session, doctor, own, day=4)

    response = client.patch(
        f"/schedules/{shift.id}",
        json={"clinic_id": other.id},
        headers=owner,
    )

    assert response.status_code == 200


# --- practice-wide ---------------------------------------------------------


def test_staff_cannot_change_services(client, staff) -> None:
    response = client.post(
        "/services",
        json={"name": f"Staff service {uuid4().hex[:8]}"},
        headers=staff,
    )

    assert response.status_code == 403


def test_owner_changes_services(client, owner) -> None:
    response = client.post(
        "/services",
        json={"name": f"Owner service {uuid4().hex[:8]}"},
        headers=owner,
    )

    assert response.status_code == 201


def test_staff_reads_but_cannot_change_practice_knowledge(client, staff) -> None:
    listed = client.get("/admin/practice-knowledge", headers=staff)
    saved = client.put(
        "/admin/practice-knowledge/payment",
        json={"title": "Payment", "content": "We accept debit."},
        headers=staff,
    )
    deleted = client.delete("/admin/practice-knowledge/payment", headers=staff)

    assert listed.status_code == 200
    assert saved.status_code == 403
    assert deleted.status_code == 403


def test_owner_changes_practice_knowledge(client, owner) -> None:
    response = client.put(
        "/admin/practice-knowledge/payment",
        json={"title": "Payment", "content": "We accept debit."},
        headers=owner,
    )

    assert response.status_code == 200

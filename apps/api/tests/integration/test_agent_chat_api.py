"""Tests for authenticated persistent agent conversations."""

from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.errors import GraphRecursionError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import Session

from optometry.agent.conversations import LOOP_MESSAGE
from optometry.api.agent_chat import (
    enforce_chat_rate_limit,
    get_agent_graph,
    get_chat_redis,
    router,
)
from optometry.auth.dependencies import get_current_patient
from optometry.db.models.patient import Patient
from optometry.db.session import get_db


class FakeGraph:
    def __init__(self) -> None:
        self.calls: list[list[Any]] = []

    def invoke(
        self,
        state: dict[str, Any],
        config: dict[str, Any],
    ) -> dict[str, Any]:
        messages = state["messages"]
        self.calls.append(messages)

        assert config["recursion_limit"] == 30

        return {
            "messages": [
                *messages,
                AIMessage(content="I can help with your appointment."),
            ]
        }


def create_test_patient(db: Session, email: str) -> Patient:
    patient = Patient(
        first_name="Test",
        last_name="Patient",
        email=email,
        password_hash="unused-test-hash",
        is_active=True,
    )
    db.add(patient)
    db.flush()
    return patient


# checks messages persist across separate HTTP requests
def test_chat_preserves_conversation(
    test_session: Session,
) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-chat-{uuid4()}@example.com",
    )

    graph = FakeGraph()

    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_agent_graph] = lambda: graph
    app.dependency_overrides[enforce_chat_rate_limit] = lambda: None

    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: patient

    with TestClient(app) as client:
        first = client.post(
            "/agent/chat",
            json={"message": "Hello"},
        )

        assert first.status_code == 200
        conversation_id = first.json()["conversation_id"]

        second = client.post(
            "/agent/chat",
            json={
                "message": "Find an appointment",
                "conversation_id": conversation_id,
            },
        )

        assert second.status_code == 200

    assert second.json()["conversation_id"] == conversation_id
    assert first.json()["proposal"] is None
    assert len(graph.calls) == 2
    assert len(graph.calls[0]) == 1
    assert len(graph.calls[1]) == 3


# checks patients have isolated conversation histories
def test_chat_isolates_patients(
    test_session: Session,
) -> None:
    patient_a = create_test_patient(
        test_session,
        f"agent-a-{uuid4()}@example.com",
    )
    patient_b = create_test_patient(
        test_session,
        f"agent-b-{uuid4()}@example.com",
    )

    graph = FakeGraph()

    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_agent_graph] = lambda: graph
    app.dependency_overrides[enforce_chat_rate_limit] = lambda: None

    current_patient = {"value": patient_a}

    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: current_patient["value"]

    shared_id = str(uuid4())

    with TestClient(app) as client:
        first = client.post(
            "/agent/chat",
            json={
                "message": "Patient A private message",
                "conversation_id": shared_id,
            },
        )
        assert first.status_code == 200

        current_patient["value"] = patient_b

        second = client.post(
            "/agent/chat",
            json={
                "message": "Patient B message",
                "conversation_id": shared_id,
            },
        )

        assert second.status_code == 200

    assert len(graph.calls[0]) == 1
    assert len(graph.calls[1]) == 1
    assert "Patient A private message" not in str(graph.calls[1])


# checks authentication is required
def test_agent_chat_requires_authentication() -> None:
    app = FastAPI()
    app.include_router(router)

    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            json={"message": "Hello"},
        )

    assert response.status_code == 401


# checks input validation
def test_agent_chat_rejects_invalid_message() -> None:
    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_current_patient] = lambda: type(
        "PatientStub", (), {"id": 7}
    )()
    app.dependency_overrides[enforce_chat_rate_limit] = lambda: None
    # the real graph needs a Groq key; validation never reaches it
    graph = FakeGraph()
    app.dependency_overrides[get_agent_graph] = lambda: graph

    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            json={
                "message": "",
                "conversation_id": str(UUID(int=1)),
            },
        )

    assert response.status_code == 422
    assert graph.calls == []


# checks chat confirmation never reports an executed booking
def test_chat_cannot_confirm_booking(
    test_session: Session,
) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-confirm-{uuid4()}@example.com",
    )

    class MisleadingGraph:
        def invoke(
            self,
            state: dict[str, Any],
            config: dict[str, Any],
        ) -> dict[str, Any]:
            return {
                "messages": [
                    *state["messages"],
                    AIMessage(content="Your appointment has been confirmed."),
                ]
            }

    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_agent_graph] = MisleadingGraph
    app.dependency_overrides[enforce_chat_rate_limit] = lambda: None

    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: patient

    with TestClient(app) as client:
        response = client.post(
            "/agent/chat",
            json={"message": "confirm"},
        )

    assert response.status_code == 200
    assert "has not been booked" in response.json()["response"]
    assert response.json()["proposal"] is None


# checks the rate limit rejects a patient who exceeds the window allowance
def test_chat_rate_limit_rejects_excess_requests(
    test_session: Session,
    monkeypatch: Any,
) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-rate-{uuid4()}@example.com",
    )

    class CountingRedis:
        def __init__(self) -> None:
            self.count = 0

        def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
            self.count += 1
            return [self.count, 30]

    monkeypatch.setattr("optometry.api.agent_chat.CHAT_RATE_LIMIT", 2)

    # one shared counter: a per-request instance would reset the window
    counter = CountingRedis()
    graph = FakeGraph()

    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: patient
    app.dependency_overrides[get_agent_graph] = lambda: graph
    app.dependency_overrides[get_chat_redis] = lambda: counter

    with TestClient(app) as client:
        first = client.post("/agent/chat", json={"message": "One"})
        second = client.post("/agent/chat", json={"message": "Two"})
        third = client.post("/agent/chat", json={"message": "Three"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.headers["Retry-After"] == "30"
    assert counter.count == 3
    # the rejected request never reached the model
    assert len(graph.calls) == 2


# checks an unreachable limiter rejects the request instead of calling the model
def test_chat_rejects_request_when_limiter_unavailable(
    test_session: Session,
) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-rate-down-{uuid4()}@example.com",
    )

    class BrokenRedis:
        def eval(self, script: str, numkeys: int, *args: Any) -> list[int]:
            raise RedisConnectionError("redis is down")

    graph = FakeGraph()

    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: patient
    app.dependency_overrides[get_agent_graph] = lambda: graph
    app.dependency_overrides[get_chat_redis] = BrokenRedis

    with TestClient(app) as client:
        response = client.post("/agent/chat", json={"message": "Hello"})

    assert response.status_code == 503
    assert graph.calls == []


class LoopingGraph:
    """Loops on the first call, then answers normally."""

    def __init__(self) -> None:
        self.calls: list[list[Any]] = []

    def invoke(
        self,
        state: dict[str, Any],
        config: dict[str, Any],
    ) -> dict[str, Any]:
        messages = state["messages"]
        self.calls.append(messages)

        if len(self.calls) == 1:
            raise GraphRecursionError("Recursion limit of 30 reached")

        return {"messages": [*messages, AIMessage(content="Here you go.")]}


def chat_app(test_session: Session, patient: Patient, graph: Any) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_agent_graph] = lambda: graph
    app.dependency_overrides[enforce_chat_rate_limit] = lambda: None
    app.dependency_overrides[get_db] = lambda: test_session
    app.dependency_overrides[get_current_patient] = lambda: patient

    return app


# checks a looping agent gets an apology the patient can act on, not an error
def test_chat_answers_when_the_agent_loops(test_session: Session) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-loop-{uuid4()}@example.com",
    )

    with TestClient(chat_app(test_session, patient, LoopingGraph())) as client:
        response = client.post("/agent/chat", json={"message": "Book me in"})

    assert response.status_code == 200
    assert response.json()["response"] == LOOP_MESSAGE
    assert response.json()["proposal"] is None


# checks the conversation carries on cleanly after a loop
def test_chat_continues_after_the_agent_loops(test_session: Session) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-loop-next-{uuid4()}@example.com",
    )
    graph = LoopingGraph()

    with TestClient(chat_app(test_session, patient, graph)) as client:
        first = client.post("/agent/chat", json={"message": "Book me in"})
        second = client.post(
            "/agent/chat",
            json={
                "message": "Lawrence, eye exam, Saturday",
                "conversation_id": first.json()["conversation_id"],
            },
        )

    assert second.status_code == 200
    assert second.json()["response"] == "Here you go."

    # the saved history is the patient's message and the apology only
    history = graph.calls[1]
    assert [type(item) for item in history] == [
        HumanMessage,
        AIMessage,
        HumanMessage,
    ]
    assert history[1].content == LOOP_MESSAGE


# checks other agent failures still report the agent as unavailable
def test_chat_reports_other_agent_failures(test_session: Session) -> None:
    patient = create_test_patient(
        test_session,
        f"agent-broken-{uuid4()}@example.com",
    )

    class BrokenGraph:
        def invoke(
            self,
            state: dict[str, Any],
            config: dict[str, Any],
        ) -> dict[str, Any]:
            raise RuntimeError("model unavailable")

    with TestClient(chat_app(test_session, patient, BrokenGraph())) as client:
        response = client.post("/agent/chat", json={"message": "Hello"})

    assert response.status_code == 503
    assert response.json()["detail"] == "Agent temporarily unavailable"
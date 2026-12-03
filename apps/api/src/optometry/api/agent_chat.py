"""Authenticated LangGraph chat API."""

import logging
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from redis import Redis
from sqlalchemy.orm import Session

from optometry.agent.conversations import run_conversation
from optometry.agent.graph import build_read_only_graph
from optometry.agent.model import create_agent_model
from optometry.agent.proposals import ActionProposal
from optometry.auth.dependencies import get_current_patient
from optometry.cache.rate_limit import (
    RateLimitUnavailableError,
    consume_rate_limit,
)
from optometry.cache.redis_client import get_shared_redis_client
from optometry.db.models.patient import Patient
from optometry.db.session import get_db

router = APIRouter(prefix="/agent", tags=["agent"])
logger = logging.getLogger(__name__)

# every chat turn is a paid model call, so the ceiling is per patient
CHAT_RATE_SCOPE = "agent-chat"
CHAT_RATE_LIMIT = 20
CHAT_RATE_WINDOW_SECONDS = 60

DbSession = Annotated[Session, Depends(get_db)]
CurrentPatient = Annotated[Patient, Depends(get_current_patient)]


# provides redis for request rate limiting
def get_chat_redis() -> Redis:
    return get_shared_redis_client()


RedisClient = Annotated[Redis, Depends(get_chat_redis)]


# builds the agent graph once per process
@lru_cache(maxsize=1)
def get_agent_graph() -> Any:
    return build_read_only_graph(create_agent_model())


AgentGraph = Annotated[Any, Depends(get_agent_graph)]


# rejects a patient who exceeds the chat rate limit
def enforce_chat_rate_limit(
    patient: CurrentPatient,
    client: RedisClient,
) -> None:
    try:
        allowed, retry_after = consume_rate_limit(
            client,
            scope=CHAT_RATE_SCOPE,
            identity=str(patient.id),
            limit=CHAT_RATE_LIMIT,
            window_seconds=CHAT_RATE_WINDOW_SECONDS,
        )
    except RateLimitUnavailableError as exc:
        # an uncounted request could be one of unbounded paid model calls
        logger.warning("Chat rate limiter unavailable; rejecting request")
        raise HTTPException(
            status_code=503,
            detail="Agent temporarily unavailable",
        ) from exc

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many messages. Please wait before sending another.",
            headers={"Retry-After": str(retry_after)},
        )


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: UUID | None = None


class AgentChatResponse(BaseModel):
    conversation_id: UUID
    response: str
    proposal: ActionProposal | None = None


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    dependencies=[Depends(enforce_chat_rate_limit)],
)
def chat(
    payload: AgentChatRequest,
    db: DbSession,
    patient: CurrentPatient,
    graph: AgentGraph,
) -> AgentChatResponse:
    conversation_id = payload.conversation_id or uuid4()

    try:
        response, proposal = run_conversation(
            db=db,
            graph=graph,
            patient_id=patient.id,
            conversation_id=conversation_id,
            message=payload.message,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        db.rollback()
        logger.exception("Agent chat request failed")
        raise HTTPException(
            status_code=503,
            detail="Agent temporarily unavailable",
        ) from exc

    return AgentChatResponse(
        conversation_id=conversation_id, response=response, proposal=proposal
    )

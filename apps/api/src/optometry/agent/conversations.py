"""Persistent LangGraph conversation management."""

import logging
import re
from typing import Any
from uuid import UUID

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    messages_from_dict,
    messages_to_dict,
)
from langgraph.errors import GraphRecursionError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from optometry.agent.proposals import ActionProposal, extract_latest_proposal
from optometry.db.models.agent_conversation import AgentConversation

logger = logging.getLogger(__name__)

MAX_HISTORY_MESSAGES = 40

# the agent went round in circles and hit the step limit; nothing was
# booked or cancelled, so the patient can simply try again
LOOP_MESSAGE = (
    "Sorry, I couldn't work that out. Could you try again with the "
    "clinic, the service and the day you'd like? You can also call the "
    "clinic directly."
)

# chat cannot finalize appointment changes
CONFIRMATION_MESSAGE = (
    "Your appointment has not been booked or cancelled. "
    "To complete the action, review the verified details and use "
    "the approval and confirmation buttons in the booking interface."
)

# Only an asserted completion counts. Describing the cancellation policy
# is not a claim that anything was cancelled, so this requires either the
# patient's own appointment as the subject or the assistant as the actor,
# and never fires on a negated statement.
SUCCESS_CLAIM_PATTERN = re.compile(
    r"\b(?:"
    # "your appointment has been booked", "your booking is confirmed"
    r"your\s+(?:appointment|booking|cancellation)\s+"
    r"(?:has|have|is|was|will\s+be)\s+(?!not\b)"
    r"(?:now\s+)?(?:been\s+)?"
    r"(?:confirmed|booked|cancelled|canceled|scheduled|rescheduled)"
    # "I've cancelled your appointment", "I booked the 10:40 slot"
    r"|i\s*(?:'ve|\s+have|\s+had)?\s+"
    r"(?:just\s+|now\s+|successfully\s+)*"
    r"(?:booked|cancelled|canceled|confirmed|scheduled|rescheduled)\s+"
    r"(?:your|the|this|that|it)\b"
    # "successfully booked"
    r"|successfully\s+"
    r"(?:booked|cancelled|canceled|confirmed|scheduled|rescheduled)"
    r")",
    re.IGNORECASE,
)


def enforce_chat_write_boundary(
    *,
    patient_message: str,
    assistant_response: str,
) -> str:
    # chat confirmation does not authorize a database write
    if patient_message.strip().lower() in {
        "confirm",
        "confirmed",
        "yes confirm",
        "confirm booking",
        "confirm cancellation",
    }:
        return CONFIRMATION_MESSAGE

    # reject unsupported claims of completed actions
    if SUCCESS_CLAIM_PATTERN.search(assistant_response):
        return CONFIRMATION_MESSAGE

    return assistant_response


def run_conversation(
    *,
    db: Session,
    graph: Any,
    patient_id: int,
    conversation_id: UUID,
    message: str,
) -> tuple[str, ActionProposal | None]:
    if patient_id <= 0:
        raise ValueError("Authenticated patient required")

    if not message.strip():
        raise ValueError("Message cannot be empty")

    # create the row if this patient does not already own it
    statement = (
        insert(AgentConversation)
        .values(
            patient_id=patient_id,
            id=conversation_id,
            messages=[],
        )
        .on_conflict_do_nothing(
            index_elements=["patient_id", "id"],
        )
    )

    db.execute(statement)

    # serialize concurrent requests to the same conversation
    conversation = db.scalar(
        select(AgentConversation)
        .where(
            AgentConversation.patient_id == patient_id,
            AgentConversation.id == conversation_id,
        )
        .with_for_update()
    )

    if conversation is None:
        raise RuntimeError("Could not load conversation")

    history = messages_from_dict(conversation.messages)

    request = [*history, HumanMessage(content=message)]

    try:
        result = graph.invoke(
            {"messages": request},
            config={"recursion_limit": 30},
        )

    except GraphRecursionError:
        logger.warning("Agent hit the step limit in conversation %s", conversation_id)

        # keep the patient's message and the apology, not the half-finished
        # tool calls, so the next turn starts from a clean history
        messages: list[Any] = [*request, AIMessage(content=LOOP_MESSAGE)]
        proposal: ActionProposal | None = None
        response = LOOP_MESSAGE

    else:
        messages = result["messages"]
        proposal = extract_latest_proposal(messages)

        if not messages or not isinstance(messages[-1], AIMessage):
            raise RuntimeError("Agent did not return a final response")

        content = messages[-1].content

        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Agent returned an empty response")

        response = enforce_chat_write_boundary(
            patient_message=message,
            assistant_response=content,
        )

        # persist the corrected response, not the misleading original
        messages[-1] = AIMessage(content=response)

    # retain complete recent turns without splitting tool-call sequences
    turns: list[list[Any]] = []

    for item in messages:
        if isinstance(item, HumanMessage):
            turns.append([])
        if not turns:
            turns.append([])
        turns[-1].append(item)

    recent: list[Any] = []
    for turn in reversed(turns):
        if recent and len(recent) + len(turn) > MAX_HISTORY_MESSAGES:
            break
        recent = turn + recent

    conversation.messages = messages_to_dict(recent)
    db.commit()

    return response, proposal

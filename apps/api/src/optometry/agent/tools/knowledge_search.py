"""LangChain tool for answering questions from the knowledge base."""

from typing import Annotated, Any

from langchain_core.tools import tool
from pydantic import Field

from optometry.db.session import SessionLocal
from optometry.knowledge.embeddings import get_embedder
from optometry.knowledge.retrieval import search_knowledge


@tool
def search_clinic_knowledge(
    question: Annotated[
        str,
        Field(
            min_length=3,
            max_length=500,
            description="The patient's question, in their own words",
        ),
    ],
    clinic_id: Annotated[
        int | None,
        Field(
            default=None,
            description=(
                "Restrict the search to one clinic. Omit when no clinic "
                "has been chosen yet."
            ),
        ),
    ] = None,
) -> dict[str, Any]:
    """Search practice and clinic information to answer a patient question.

    Covers opening hours, location and address, services offered, OHIP and
    private insurance coverage, cancellation and walk-in policy, contact
    details, and the optometrist's qualifications. Returns the passages
    that best match the question, or an empty list when nothing relevant
    is stored.
    """
    embedder = get_embedder()

    with SessionLocal() as db:
        matches = search_knowledge(
            db,
            embedder=embedder,
            question=question,
            clinic_id=clinic_id,
        )

    if not matches:
        return {
            "question": question,
            "passages": [],
            "note": (
                "No stored information matches this question. Say the "
                "information is not available and offer to pass the "
                "question to the clinic."
            ),
        }

    return {
        "question": question,
        "passages": [
            {
                "source": match.source,
                "clinic_id": match.clinic_id,
                "text": match.content,
                "relevance": round(1.0 - match.distance, 3),
            }
            for match in matches
        ],
    }

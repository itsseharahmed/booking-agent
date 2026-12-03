"""Schemas for admin-managed practice-wide information."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# the topic is the primary key and becomes the fragment's source label,
# so it is restricted to a slug rather than free text
TOPIC_PATTERN = r"^[a-z][a-z0-9_]{1,63}$"


class PracticeKnowledgeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1, max_length=4000)


class PracticeKnowledgeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    topic: str
    title: str
    content: str
    updated_at: datetime

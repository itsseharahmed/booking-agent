"""Practice-wide information that applies to every clinic."""

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


class PracticeKnowledge(Base):
    __tablename__ = "practice_knowledge"

    # the topic doubles as a stable identifier, so seeding is idempotent
    topic: Mapped[str] = mapped_column(String(64), primary_key=True)

    # names the question this topic answers; embedded with the content
    title: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        server_default="",
    )

    content: Mapped[str] = mapped_column(Text, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

"""Embedded fragments of clinic knowledge used for semantic search."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base
from optometry.knowledge.embeddings import EMBEDDING_DIMENSIONS


class ClinicKnowledgeChunk(Base):
    __tablename__ = "clinic_knowledge_chunks"

    __table_args__ = (
        # one row per clinic field keeps reindexing idempotent;
        # NULLS NOT DISTINCT makes that hold for practice-wide rows too
        UniqueConstraint(
            "clinic_id",
            "source_field",
            name="uq_clinic_knowledge_chunks_clinic_field",
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_clinic_knowledge_chunks_clinic_id",
            "clinic_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # NULL means the fragment applies to the whole practice
    clinic_id: Mapped[int | None] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"),
        nullable=True,
    )

    # the clinic_knowledge column or practice_knowledge topic it came from
    source_field: Mapped[str] = mapped_column(String(64), nullable=False)

    content: Mapped[str] = mapped_column(Text, nullable=False)

    embedding: Mapped[list[float]] = mapped_column(
        Vector(EMBEDDING_DIMENSIONS),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

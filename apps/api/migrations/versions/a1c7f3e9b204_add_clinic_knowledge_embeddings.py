"""add clinic knowledge embeddings

Revision ID: a1c7f3e9b204
Revises: c45b0845d85c
Create Date: 2026-12-02 13:40:00.000000

"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1c7f3e9b204"
down_revision: str | Sequence[str] | None = "c45b0845d85c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# BAAI/bge-small-en-v1.5 produces 384-dimension vectors
EMBEDDING_DIMENSIONS = 384


def upgrade() -> None:
    """Upgrade schema."""
    # pgvector supplies the vector column type and distance operators
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "clinic_knowledge_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("source_field", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "embedding",
            pgvector.sqlalchemy.Vector(EMBEDDING_DIMENSIONS),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "clinic_id",
            "source_field",
            name="uq_clinic_knowledge_chunks_clinic_field",
        ),
    )

    op.create_index(
        "ix_clinic_knowledge_chunks_clinic_id",
        "clinic_knowledge_chunks",
        ["clinic_id"],
    )

    # No approximate (HNSW/IVFFlat) index yet. At a handful of fragments
    # per clinic an exact scan is faster and always exact; an approximate
    # index on a tiny table costs recall for nothing. Add one when the
    # table grows past roughly ten thousand rows:
    #
    #   CREATE INDEX ix_clinic_knowledge_chunks_embedding
    #       ON clinic_knowledge_chunks
    #       USING hnsw (embedding vector_cosine_ops);


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_clinic_knowledge_chunks_clinic_id",
        table_name="clinic_knowledge_chunks",
    )

    op.drop_table("clinic_knowledge_chunks")

    # the vector extension is left installed: other objects may rely on it

"""add practice knowledge and clinic hours

Revision ID: b2d4e6f8a013
Revises: a1c7f3e9b204
Create Date: 2026-12-02 14:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2d4e6f8a013"
down_revision: str | Sequence[str] | None = "a1c7f3e9b204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHUNK_UNIQUE = "uq_clinic_knowledge_chunks_clinic_field"


def upgrade() -> None:
    """Upgrade schema."""
    # opening hours are the question a booking assistant is asked most
    op.add_column(
        "clinic_knowledge",
        sa.Column("hours_info", sa.Text(), nullable=True),
    )

    # information that is true at every location lives once, here
    op.create_table(
        "practice_knowledge",
        sa.Column("topic", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("topic"),
    )

    # a NULL clinic_id marks a fragment as practice-wide
    op.alter_column(
        "clinic_knowledge_chunks",
        "clinic_id",
        existing_type=sa.Integer(),
        nullable=True,
    )

    # PostgreSQL treats NULLs as distinct by default, which would let
    # duplicate practice-wide fragments accumulate; NULLS NOT DISTINCT
    # (PostgreSQL 15+) keeps the uniqueness guarantee for them too.
    op.drop_constraint(
        CHUNK_UNIQUE,
        "clinic_knowledge_chunks",
        type_="unique",
    )
    op.execute(
        f"ALTER TABLE clinic_knowledge_chunks "
        f"ADD CONSTRAINT {CHUNK_UNIQUE} "
        f"UNIQUE NULLS NOT DISTINCT (clinic_id, source_field)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(f"ALTER TABLE clinic_knowledge_chunks DROP CONSTRAINT {CHUNK_UNIQUE}")

    # practice-wide fragments cannot exist once clinic_id is required
    op.execute("DELETE FROM clinic_knowledge_chunks WHERE clinic_id IS NULL")

    op.create_unique_constraint(
        CHUNK_UNIQUE,
        "clinic_knowledge_chunks",
        ["clinic_id", "source_field"],
    )

    op.alter_column(
        "clinic_knowledge_chunks",
        "clinic_id",
        existing_type=sa.Integer(),
        nullable=False,
    )

    op.drop_table("practice_knowledge")

    op.drop_column("clinic_knowledge", "hours_info")

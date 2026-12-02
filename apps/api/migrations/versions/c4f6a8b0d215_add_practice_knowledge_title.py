"""add practice knowledge title

Revision ID: c4f6a8b0d215
Revises: b2d4e6f8a013
Create Date: 2026-12-02 14:50:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4f6a8b0d215"
down_revision: str | Sequence[str] | None = "b2d4e6f8a013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # a human title names the question the topic answers, which measurably
    # improves retrieval when it is embedded alongside the content
    op.add_column(
        "practice_knowledge",
        sa.Column(
            "title",
            sa.String(length=120),
            nullable=False,
            server_default="",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("practice_knowledge", "title")

"""add token version

Revision ID: e6b8d0f2a437
Revises: d5a7c9e1f326
Create Date: 2026-12-08 12:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6b8d0f2a437"
down_revision: str | Sequence[str] | None = "d5a7c9e1f326"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # every refresh token carries the version it was minted at. Bumping
    # the row invalidates every outstanding token for that account at
    # once, which is what makes signing out mean something server-side.
    for table in ("patients", "admins"):
        op.add_column(
            table,
            sa.Column(
                "token_version",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("patients", "admins"):
        op.drop_column(table, "token_version")

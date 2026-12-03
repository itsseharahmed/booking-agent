"""add service summary

Revision ID: d5a7c9e1f326
Revises: c4f6a8b0d215
Create Date: 2026-12-03 10:55:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5a7c9e1f326"
down_revision: str | Sequence[str] | None = "c4f6a8b0d215"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # a one-line summary for listing services, alongside the full
    # description shown in the patient portal and on request in chat
    op.add_column(
        "appointment_services",
        sa.Column("summary", sa.String(length=200), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("appointment_services", "summary")

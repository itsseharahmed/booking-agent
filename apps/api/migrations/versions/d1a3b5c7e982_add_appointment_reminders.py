"""add appointment reminders

Revision ID: d1a3b5c7e982
Revises: c0f2a4b6d871
Create Date: 2026-12-15 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1a3b5c7e982"
down_revision: str | Sequence[str] | None = "c0f2a4b6d871"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "appointments",
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
    )

    # only appointments still waiting for a reminder are indexed, so the
    # reminder check stays fast however many past appointments pile up
    op.create_index(
        "ix_appointments_reminder_due",
        "appointments",
        ["start_at"],
        postgresql_where=sa.text("status = 'booked' AND reminder_sent_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_appointments_reminder_due", table_name="appointments")
    op.drop_column("appointments", "reminder_sent_at")

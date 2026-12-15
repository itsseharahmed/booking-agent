"""add soft delete for clinics, optometrists and services

Revision ID: e2b4c6d8f093
Revises: d1a3b5c7e982
Create Date: 2026-12-15 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2b4c6d8f093"
down_revision: str | Sequence[str] | None = "d1a3b5c7e982"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("clinics", "optometrists", "appointment_services")


def upgrade() -> None:
    """Upgrade schema."""
    # set when a record with appointment history is deleted: it disappears
    # everywhere, but past appointments still point at it
    for table in TABLES:
        op.add_column(
            table,
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )

    # a deleted service must not keep its name taken, so uniqueness now
    # applies only among services that still exist
    op.drop_constraint(
        "appointment_services_name_key",
        "appointment_services",
        type_="unique",
    )
    op.drop_index(
        "uq_appointment_services_name_lower",
        table_name="appointment_services",
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_appointment_services_name_lower
        ON appointment_services (lower(name))
        WHERE deleted_at IS NULL
        """
    )


def downgrade() -> None:
    """Downgrade schema.

    Fails if a deleted service shares a name with a live one; rename one
    of them first.
    """
    op.drop_index(
        "uq_appointment_services_name_lower",
        table_name="appointment_services",
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_appointment_services_name_lower
        ON appointment_services (lower(name))
        """
    )
    op.create_unique_constraint(
        "appointment_services_name_key",
        "appointment_services",
        ["name"],
    )

    for table in TABLES:
        op.drop_column(table, "deleted_at")

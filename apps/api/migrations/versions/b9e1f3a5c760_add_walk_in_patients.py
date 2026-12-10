"""add walk-in patients

Revision ID: b9e1f3a5c760
Revises: a8d0e2f4b659
Create Date: 2026-12-10 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b9e1f3a5c760"
down_revision: str | Sequence[str] | None = "a8d0e2f4b659"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "patients",
        sa.Column("phone", sa.String(length=20), nullable=True),
    )

    # walk-in and phone patients have a record but no login
    op.alter_column("patients", "email", existing_type=sa.String(254), nullable=True)
    op.alter_column(
        "patients",
        "password_hash",
        existing_type=sa.String(255),
        nullable=True,
    )

    op.create_check_constraint(
        "ck_patients_contact_required",
        "patients",
        "email IS NOT NULL OR phone IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_patients_login_needs_email",
        "patients",
        "password_hash IS NULL OR email IS NOT NULL",
    )

    # not unique: family members often share one number
    op.create_index("ix_patients_phone", "patients", ["phone"])

    op.add_column(
        "appointments",
        sa.Column("booked_by_admin_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_appointments_booked_by_admin_id",
        "appointments",
        "admins",
        ["booked_by_admin_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema.

    Fails if any patient has no email or no password, which is the safe
    outcome: those records cannot fit the old schema, and deleting them
    would lose appointment history that must be kept.
    """
    op.drop_constraint(
        "fk_appointments_booked_by_admin_id",
        "appointments",
        type_="foreignkey",
    )
    op.drop_column("appointments", "booked_by_admin_id")

    op.drop_index("ix_patients_phone", table_name="patients")
    op.drop_constraint("ck_patients_login_needs_email", "patients", type_="check")
    op.drop_constraint("ck_patients_contact_required", "patients", type_="check")

    op.alter_column(
        "patients",
        "password_hash",
        existing_type=sa.String(255),
        nullable=False,
    )
    op.alter_column("patients", "email", existing_type=sa.String(254), nullable=False)
    op.drop_column("patients", "phone")

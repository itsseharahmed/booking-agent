"""add password reset tokens

Revision ID: f7c9e1a3b548
Revises: e6b8d0f2a437
Create Date: 2026-12-08 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7c9e1a3b548"
down_revision: str | Sequence[str] | None = "e6b8d0f2a437"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        # only the hash is stored: a database leak must not hand over
        # working reset links
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "patient_id",
            sa.Integer(),
            sa.ForeignKey("patients.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "admin_id",
            sa.Integer(),
            sa.ForeignKey("admins.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # exactly one subject, so a token can never reset both or neither
        sa.CheckConstraint(
            "(patient_id IS NOT NULL) <> (admin_id IS NOT NULL)",
            name="ck_password_reset_tokens_one_subject",
        ),
    )

    # the hash is the lookup key, and it must be unique
    op.create_index(
        "ix_password_reset_tokens_token_hash",
        "password_reset_tokens",
        ["token_hash"],
        unique=True,
    )

    # used when superseding an account's outstanding tokens
    op.create_index(
        "ix_password_reset_tokens_patient_id",
        "password_reset_tokens",
        ["patient_id"],
    )
    op.create_index(
        "ix_password_reset_tokens_admin_id",
        "password_reset_tokens",
        ["admin_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_password_reset_tokens_admin_id",
        table_name="password_reset_tokens",
    )
    op.drop_index(
        "ix_password_reset_tokens_patient_id",
        table_name="password_reset_tokens",
    )
    op.drop_index(
        "ix_password_reset_tokens_token_hash",
        table_name="password_reset_tokens",
    )
    op.drop_table("password_reset_tokens")

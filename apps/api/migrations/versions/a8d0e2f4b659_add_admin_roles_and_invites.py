"""add admin roles and invites

Revision ID: a8d0e2f4b659
Revises: f7c9e1a3b548
Create Date: 2026-12-09 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a8d0e2f4b659"
down_revision: str | Sequence[str] | None = "f7c9e1a3b548"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "admins",
        sa.Column(
            "role",
            sa.String(length=20),
            nullable=False,
            server_default="staff",
        ),
    )

    # every admin that exists today was created with the command-line
    # tool, which needs server access: that is already owner-level trust
    op.execute("UPDATE admins SET role = 'owner'")

    op.create_check_constraint(
        "ck_admins_role",
        "admins",
        "role IN ('owner', 'staff')",
    )

    op.create_table(
        "admin_clinics",
        sa.Column(
            "admin_id",
            sa.Integer(),
            sa.ForeignKey("admins.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "clinic_id",
            sa.Integer(),
            sa.ForeignKey("clinics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_admin_clinics_clinic_id",
        "admin_clinics",
        ["clinic_id"],
    )

    op.create_table(
        "admin_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=254), nullable=False),
        # only the hash is stored: a database leak must not hand over
        # working invitation links
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "invited_by_admin_id",
            sa.Integer(),
            sa.ForeignKey("admins.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "accepted_admin_id",
            sa.Integer(),
            sa.ForeignKey("admins.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_admin_invites_token_hash",
        "admin_invites",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_admin_invites_email_lower",
        "admin_invites",
        [sa.text("lower(email)")],
    )

    op.create_table(
        "admin_invite_clinics",
        sa.Column(
            "invite_id",
            sa.Integer(),
            sa.ForeignKey("admin_invites.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "clinic_id",
            sa.Integer(),
            sa.ForeignKey("clinics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("admin_invite_clinics")
    op.drop_index("ix_admin_invites_email_lower", table_name="admin_invites")
    op.drop_index("ix_admin_invites_token_hash", table_name="admin_invites")
    op.drop_table("admin_invites")
    op.drop_index("ix_admin_clinics_clinic_id", table_name="admin_clinics")
    op.drop_table("admin_clinics")
    op.drop_constraint("ck_admins_role", "admins", type_="check")
    op.drop_column("admins", "role")

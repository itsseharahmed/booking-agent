"""Invitations that let a new staff administrator create an account."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


class AdminInvite(Base):
    """A single-use invitation sent by the owner.

    Only the SHA-256 hash of the token is stored, so a leaked database
    yields no working invitation links.
    """

    __tablename__ = "admin_invites"
    __table_args__ = (Index("ix_admin_invites_email_lower", text("lower(email)")),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    email: Mapped[str] = mapped_column(String(254), nullable=False)

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )

    # kept as a record of who granted access; survives the inviter
    # being removed
    invited_by_admin_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("admins.id", ondelete="SET NULL"),
        nullable=True,
    )

    # the account the invitation created, once accepted
    accepted_admin_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("admins.id", ondelete="SET NULL"),
        nullable=True,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AdminInviteClinic(Base):
    """One clinic the invited administrator will be able to manage."""

    __tablename__ = "admin_invite_clinics"

    invite_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("admin_invites.id", ondelete="CASCADE"),
        primary_key=True,
    )

    clinic_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("clinics.id", ondelete="CASCADE"),
        primary_key=True,
    )

"""Password reset token records."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from optometry.db.base import Base


class PasswordResetToken(Base):
    """A single-use token that authorises one password reset.

    Only the SHA-256 hash of the token is stored. The raw token exists
    in the email and nowhere else, so a leaked database yields no
    working reset links.
    """

    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        CheckConstraint(
            "(patient_id IS NOT NULL) <> (admin_id IS NOT NULL)",
            name="ck_password_reset_tokens_one_subject",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )

    patient_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    admin_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("admins.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # set when the token is redeemed, which is what makes it single use
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

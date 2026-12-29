"""add_email_otp_verification

Revision ID: c4a9e2b71f03
Revises: eff80fcc5d72
Create Date: 2026-12-19 15:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4a9e2b71f03"
down_revision: Union[str, Sequence[str], None] = "eff80fcc5d72"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Safely add email verification fields to users and create email_verification_otps table."""
    # Add verification columns with safe defaults so existing rows are preserved
    op.add_column(
        "users",
        sa.Column(
            "is_email_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Preserve existing accounts' ability to log in immediately
    op.execute(
        "UPDATE users SET is_email_verified = TRUE, email_verified_at = COALESCE(created_at, NOW()) "
        "WHERE is_email_verified = FALSE;"
    )

    # Create email_verification_otps table
    op.create_table(
        "email_verification_otps",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False, server_default="registration"),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("otp_salt", sa.String(length=64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_email_verification_otps_user_id",
        "email_verification_otps",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_email_verification_otps_email",
        "email_verification_otps",
        ["email"],
        unique=False,
    )
    op.create_index(
        "ix_email_verification_otps_expires_at",
        "email_verification_otps",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "idx_email_otps_email_purpose_created",
        "email_verification_otps",
        ["email", "purpose", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Safely remove email_verification_otps table and user verification columns."""
    op.drop_index("idx_email_otps_email_purpose_created", table_name="email_verification_otps")
    op.drop_index("ix_email_verification_otps_expires_at", table_name="email_verification_otps")
    op.drop_index("ix_email_verification_otps_email", table_name="email_verification_otps")
    op.drop_index("ix_email_verification_otps_user_id", table_name="email_verification_otps")
    op.drop_table("email_verification_otps")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "is_email_verified")


"""add_user_token_version

Revision ID: d7f3b8a29c14
Revises: c4a9e2b71f03
Create Date: 2026-12-19 15:28:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d7f3b8a29c14"
down_revision: Union[str, Sequence[str], None] = "c4a9e2b71f03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Safely add token_version column to users for session revocation on password reset."""
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    """Remove token_version column from users."""
    op.drop_column("users", "token_version")


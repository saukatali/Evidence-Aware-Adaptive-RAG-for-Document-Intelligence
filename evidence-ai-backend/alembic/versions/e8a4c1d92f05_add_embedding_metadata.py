"""add_embedding_metadata_to_document_chunks

Revision ID: e8a4c1d92f05
Revises: d7f3b8a29c14
Create Date: 2026-12-21 23:28:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e8a4c1d92f05"
down_revision: Union[str, Sequence[str], None] = "d7f3b8a29c14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Safely add embedding provenance columns without modifying or deleting existing rows."""
    op.add_column("document_chunks", sa.Column("embedding_model", sa.String(length=120), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_version", sa.String(length=40), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_dimension", sa.Integer(), nullable=True))
    op.create_index(
        "idx_document_chunks_embedding_meta",
        "document_chunks",
        ["embedding_model", "embedding_version"],
        unique=False,
    )


def downgrade() -> None:
    """Remove embedding metadata columns."""
    op.drop_index("idx_document_chunks_embedding_meta", table_name="document_chunks")
    op.drop_column("document_chunks", "embedding_dimension")
    op.drop_column("document_chunks", "embedding_version")
    op.drop_column("document_chunks", "embedding_model")


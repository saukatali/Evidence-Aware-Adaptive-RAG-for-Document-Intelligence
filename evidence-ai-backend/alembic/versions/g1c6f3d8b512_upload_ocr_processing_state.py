"""upload_ocr_processing_state

Revision ID: g1c6f3d8b512
Revises: f9b5e2c1a408
Create Date: 2026-12-22 11:12:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "g1c6f3d8b512"
down_revision: Union[str, Sequence[str], None] = "f9b5e2c1a408"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable/defaulted processing stage & OCR telemetry columns on documents without touching existing rows."""
    op.add_column("documents", sa.Column("processing_stage", sa.String(length=40), nullable=True))
    op.add_column(
        "documents",
        sa.Column("processing_progress", sa.Integer(), nullable=False, server_default="100"),
    )
    op.add_column(
        "documents",
        sa.Column("ocr_used", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("documents", sa.Column("ocr_engine", sa.String(length=40), nullable=True))
    op.add_column(
        "documents",
        sa.Column("ocr_pages_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("documents", sa.Column("ocr_confidence", sa.Float(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("documents", sa.Column("processing_details_json", sa.JSON(), nullable=True))

    # Stamp existing rows accurately without deleting or modifying content/embeddings
    op.execute(
        "UPDATE documents SET processing_stage = CASE WHEN status = 'failed' THEN 'failed' ELSE 'completed' END "
        "WHERE processing_stage IS NULL"
    )
    op.execute(
        "UPDATE documents SET processing_progress = 0 WHERE status = 'failed'"
    )


def downgrade() -> None:
    op.drop_column("documents", "processing_details_json")
    op.drop_column("documents", "retry_count")
    op.drop_column("documents", "ocr_confidence")
    op.drop_column("documents", "ocr_pages_count")
    op.drop_column("documents", "ocr_engine")
    op.drop_column("documents", "ocr_used")
    op.drop_column("documents", "processing_progress")
    op.drop_column("documents", "processing_stage")


"""phase3_kg_tables_versioning

Revision ID: f9b5e2c1a408
Revises: e8a4c1d92f05
Create Date: 2026-12-21 23:42:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f9b5e2c1a408"
down_revision: Union[str, Sequence[str], None] = "e8a4c1d92f05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add Phase 3 tables (kg_entities, kg_relationships, extracted_tables) and nullable version metadata on documents."""
    # Nullable document version-tracking columns (preserves all existing rows untouched)
    op.add_column("documents", sa.Column("version_group", sa.String(length=128), nullable=True))
    op.add_column("documents", sa.Column("version_number", sa.Integer(), nullable=True))
    op.add_column("documents", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.create_index("ix_documents_version_group", "documents", ["version_group"], unique=False)
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"], unique=False)

    # Document-aware Knowledge Graph entities
    op.create_table(
        "kg_entities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_id", sa.String(length=36), nullable=True),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("normalized_label", sa.String(length=255), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("evidence_snippet", sa.Text(), nullable=True),
        sa.Column("frequency", sa.Integer(), nullable=False),
        sa.Column("source_mentions_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_kg_entities_user_id", "kg_entities", ["user_id"], unique=False)
    op.create_index("ix_kg_entities_document_id", "kg_entities", ["document_id"], unique=False)
    op.create_index("ix_kg_entities_chunk_id", "kg_entities", ["chunk_id"], unique=False)
    op.create_index("idx_kg_entities_user_norm", "kg_entities", ["user_id", "normalized_label"], unique=False)
    op.create_index("idx_kg_entities_doc_norm", "kg_entities", ["document_id", "normalized_label"], unique=False)

    # Evidence-backed Knowledge Graph relationships
    op.create_table(
        "kg_relationships",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("source_entity_id", sa.String(length=36), nullable=False),
        sa.Column("target_entity_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_id", sa.String(length=36), nullable=True),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("evidence_snippet", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("verified_by_evidence", sa.Boolean(), nullable=False),
        sa.Column("is_cross_document", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_entity_id"], ["kg_entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_entity_id"], ["kg_entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_kg_relationships_user_id", "kg_relationships", ["user_id"], unique=False)
    op.create_index("ix_kg_relationships_document_id", "kg_relationships", ["document_id"], unique=False)
    op.create_index("ix_kg_relationships_source_entity_id", "kg_relationships", ["source_entity_id"], unique=False)
    op.create_index("ix_kg_relationships_target_entity_id", "kg_relationships", ["target_entity_id"], unique=False)
    op.create_index("ix_kg_relationships_chunk_id", "kg_relationships", ["chunk_id"], unique=False)
    op.create_index("idx_kg_rels_user_type", "kg_relationships", ["user_id", "relationship_type"], unique=False)
    op.create_index("idx_kg_rels_src_tgt", "kg_relationships", ["source_entity_id", "target_entity_id"], unique=False)

    # Structured tables extracted from PDF, DOCX, PPTX, XLSX, and XLS
    op.create_table(
        "extracted_tables",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_id", sa.String(length=36), nullable=True),
        sa.Column("source_format", sa.String(length=20), nullable=False),
        sa.Column("page_or_slide", sa.Integer(), nullable=False),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("table_title", sa.String(length=255), nullable=True),
        sa.Column("table_index", sa.Integer(), nullable=False),
        sa.Column("headers_json", sa.JSON(), nullable=False),
        sa.Column("rows_json", sa.JSON(), nullable=False),
        sa.Column("stats_json", sa.JSON(), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("col_count", sa.Integer(), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extracted_tables_user_id", "extracted_tables", ["user_id"], unique=False)
    op.create_index("ix_extracted_tables_document_id", "extracted_tables", ["document_id"], unique=False)
    op.create_index("ix_extracted_tables_chunk_id", "extracted_tables", ["chunk_id"], unique=False)
    op.create_index("idx_extracted_tables_doc_page", "extracted_tables", ["document_id", "page_or_slide"], unique=False)


def downgrade() -> None:
    op.drop_index("idx_extracted_tables_doc_page", table_name="extracted_tables")
    op.drop_index("ix_extracted_tables_chunk_id", table_name="extracted_tables")
    op.drop_index("ix_extracted_tables_document_id", table_name="extracted_tables")
    op.drop_index("ix_extracted_tables_user_id", table_name="extracted_tables")
    op.drop_table("extracted_tables")

    op.drop_index("idx_kg_rels_src_tgt", table_name="kg_relationships")
    op.drop_index("idx_kg_rels_user_type", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_chunk_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_target_entity_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_source_entity_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_document_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_user_id", table_name="kg_relationships")
    op.drop_table("kg_relationships")

    op.drop_index("idx_kg_entities_doc_norm", table_name="kg_entities")
    op.drop_index("idx_kg_entities_user_norm", table_name="kg_entities")
    op.drop_index("ix_kg_entities_chunk_id", table_name="kg_entities")
    op.drop_index("ix_kg_entities_document_id", table_name="kg_entities")
    op.drop_index("ix_kg_entities_user_id", table_name="kg_entities")
    op.drop_table("kg_entities")

    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_index("ix_documents_version_group", table_name="documents")
    op.drop_column("documents", "content_hash")
    op.drop_column("documents", "version_number")
    op.drop_column("documents", "version_group")


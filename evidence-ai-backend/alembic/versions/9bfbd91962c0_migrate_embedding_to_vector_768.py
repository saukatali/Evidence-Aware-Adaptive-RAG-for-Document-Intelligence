"""migrate_embedding_to_vector_768

Revision ID: 9bfbd91962c0
Revises: 
Create Date: 2026-11-22 20:25:17.536473

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import pgvector.sqlalchemy.vector

# revision identifiers, used by Alembic.
revision: str = '9bfbd91962c0'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: enable vector extension, alter embedding column to vector(768), add HNSW index."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # Alter column to vector(768) with NULL initialization for existing rows to allow clean re-indexing
    op.execute("ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector(768) USING NULL;")

    # Create HNSW index for high-performance cosine similarity nearest neighbor search
    op.execute("CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP INDEX IF EXISTS idx_document_chunks_embedding_hnsw;")
    op.execute("ALTER TABLE document_chunks ALTER COLUMN embedding TYPE json USING NULL;")


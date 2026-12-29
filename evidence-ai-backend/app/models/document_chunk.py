import json
import uuid
from typing import Optional, List, Any
from sqlalchemy import String, Integer, Text, ForeignKey, JSON, Index
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
from app.database.base import Base, TimestampMixin


class SafeEmbeddingVector(TypeDecorator):
    """Stores 768-d embeddings using pgvector when available, and reads JSON list columns safely."""

    impl = Vector(768)
    cache_ok = True
    comparator_factory = Vector.comparator_factory

    def bind_processor(self, dialect: Any):
        vec_bind = self.impl_instance.bind_processor(dialect)

        def process(value: Optional[List[float]]) -> Any:
            if value is None:
                return None
            floats = [float(x) for x in value]
            if vec_bind is not None:
                return vec_bind(floats)
            return json.dumps(floats)

        return process

    def result_processor(self, dialect: Any, coltype: Any):
        def process(value: Any) -> Optional[List[float]]:
            if value is None:
                return None
            if isinstance(value, (list, tuple)):
                return [float(x) for x in value]
            if isinstance(value, str):
                text_val = value.strip()
                if not text_val:
                    return None
                return [float(x) for x in json.loads(text_val)]
            return [float(x) for x in list(value)]

        return process


class DocumentChunk(Base, TimestampMixin):
    __tablename__ = "document_chunks"
    __table_args__ = (
        Index("idx_document_chunks_embedding_meta", "embedding_model", "embedding_version"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding: Mapped[Optional[List[float]]] = mapped_column(SafeEmbeddingVector(), nullable=True)
    embedding_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    embedding_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    embedding_dimension: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="chunks")
    citations: Mapped[List["Citation"]] = relationship("Citation", back_populates="chunk")

    def __repr__(self) -> str:
        return f"<DocumentChunk id={self.id} doc={self.document_id} idx={self.chunk_index} p={self.page_number}>"

import uuid
from typing import Optional, Any
from sqlalchemy import String, Integer, Float, Boolean, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class KGEntity(Base, TimestampMixin):
    """Document-aware Knowledge Graph entity node strictly scoped to user_id."""

    __tablename__ = "kg_entities"
    __table_args__ = (
        Index("idx_kg_entities_user_norm", "user_id", "normalized_label"),
        Index("idx_kg_entities_doc_norm", "document_id", "normalized_label"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chunk_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("document_chunks.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), default="CONCEPT", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    evidence_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    frequency: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    source_mentions_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)

    document: Mapped["Document"] = relationship("Document", back_populates="kg_entities")


class KGRelationship(Base, TimestampMixin):
    """Evidence-backed directed relationship between KG entities (intra- and cross-document)."""

    __tablename__ = "kg_relationships"
    __table_args__ = (
        Index("idx_kg_rels_user_type", "user_id", "relationship_type"),
        Index("idx_kg_rels_src_tgt", "source_entity_id", "target_entity_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    source_entity_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("kg_entities.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_entity_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("kg_entities.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    chunk_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("document_chunks.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    evidence_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    verified_by_evidence: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_cross_document: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    document: Mapped[Optional["Document"]] = relationship("Document", back_populates="kg_relationships")


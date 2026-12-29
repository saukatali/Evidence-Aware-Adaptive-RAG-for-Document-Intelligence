import uuid
from typing import Optional, List
from sqlalchemy import String, Integer, Float, Boolean, Text, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class Document(Base, TimestampMixin):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)  # pdf, docx, txt
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    total_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    author: Mapped[str] = mapped_column(String(255), default="Uploaded Document", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="uploaded",
        nullable=False
    )  # uploaded, processing, processed, indexed, failed
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version_group: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    version_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    processing_stage: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, default="completed")
    processing_progress: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    ocr_pages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ocr_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_details_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="documents")
    chunks: Mapped[List["DocumentChunk"]] = relationship(
        "DocumentChunk",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.chunk_index"
    )
    citations: Mapped[List["Citation"]] = relationship(
        "Citation",
        back_populates="document",
        cascade="all, delete-orphan"
    )
    conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation",
        back_populates="document"
    )
    slides: Mapped[List["PresentationSlide"]] = relationship(
        "PresentationSlide",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="PresentationSlide.slide_number",
    )
    slide_concepts: Mapped[List["SlideConcept"]] = relationship(
        "SlideConcept",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    slide_concept_edges: Mapped[List["SlideConceptEdge"]] = relationship(
        "SlideConceptEdge",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    kg_entities: Mapped[List["KGEntity"]] = relationship(
        "KGEntity",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    kg_relationships: Mapped[List["KGRelationship"]] = relationship(
        "KGRelationship",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    extracted_tables: Mapped[List["ExtractedTable"]] = relationship(
        "ExtractedTable",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Document id={self.id} title={self.title} status={self.status}>"


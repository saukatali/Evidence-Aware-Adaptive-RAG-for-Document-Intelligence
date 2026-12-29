import uuid
from typing import Optional
from sqlalchemy import String, Integer, Float, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class Citation(Base, TimestampMixin):
    __tablename__ = "citations"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )
    message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    chunk_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("document_chunks.id", ondelete="SET NULL"),
        index=True,
        nullable=True
    )
    citation_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    citation_ref: Mapped[str] = mapped_column(String(10), default="[1]", nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reranking_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(30),
        default="Supported",
        nullable=False
    )  # Supported, Partially Supported, Unsupported, Conflicting
    contradiction_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    message: Mapped["Message"] = relationship("Message", back_populates="citations")
    document: Mapped["Document"] = relationship("Document", back_populates="citations")
    chunk: Mapped[Optional["DocumentChunk"]] = relationship("DocumentChunk", back_populates="citations")

    def __repr__(self) -> str:
        return f"<Citation id={self.id} ref={self.citation_ref} status={self.verification_status}>"


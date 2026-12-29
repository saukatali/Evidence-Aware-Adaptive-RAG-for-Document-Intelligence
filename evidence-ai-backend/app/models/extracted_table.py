import uuid
from typing import Optional, Any
from sqlalchemy import String, Integer, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class ExtractedTable(Base, TimestampMixin):
    """Structured table/chart dataset extracted from PDF, DOCX, PPTX, XLSX, or XLS documents."""

    __tablename__ = "extracted_tables"
    __table_args__ = (
        Index("idx_extracted_tables_doc_page", "document_id", "page_or_slide"),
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
    source_format: Mapped[str] = mapped_column(String(20), nullable=False)
    page_or_slide: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sheet_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    table_title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    table_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    headers_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    rows_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    stats_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    col_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    document: Mapped["Document"] = relationship("Document", back_populates="extracted_tables")


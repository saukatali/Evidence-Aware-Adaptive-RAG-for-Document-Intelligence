import uuid
from typing import Optional, List, Any
from sqlalchemy import String, Integer, Float, Boolean, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class PresentationSlide(Base, TimestampMixin):
    __tablename__ = "presentation_slides"
    __table_args__ = (
        Index("idx_presentation_slides_doc_num", "document_id", "slide_number"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    slide_number: Mapped[int] = mapped_column(Integer, nullable=False)
    slide_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    layout_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    slide_width_pt: Mapped[float] = mapped_column(Float, default=720.0, nullable=False)
    slide_height_pt: Mapped[float] = mapped_column(Float, default=405.0, nullable=False)
    speaker_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rendered_image_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    element_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_images: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_charts: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_tables: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_diagrams: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    multimodal_status: Mapped[str] = mapped_column(
        String(64),
        default="structural_text_only",
        nullable=False,
    )
    visual_caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ocr_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="slides")
    elements: Mapped[List["SlideElement"]] = relationship(
        "SlideElement",
        back_populates="slide",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SlideElement.element_index",
    )


class SlideElement(Base, TimestampMixin):
    __tablename__ = "slide_elements"
    __table_args__ = (
        Index("idx_slide_elements_doc_slide", "document_id", "slide_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    slide_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("presentation_slides.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    element_index: Mapped[int] = mapped_column(Integer, nullable=False)
    element_key: Mapped[str] = mapped_column(String(80), nullable=False)
    element_type: Mapped[str] = mapped_column(String(40), nullable=False)
    shape_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    structured_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    x_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    y_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    w_pct: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    h_pct: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    z_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    asset_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Relationships
    slide: Mapped["PresentationSlide"] = relationship("PresentationSlide", back_populates="elements")


class SlideConcept(Base, TimestampMixin):
    __tablename__ = "slide_concepts"
    __table_args__ = (
        Index("idx_slide_concepts_doc_norm", "document_id", "normalized_label"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    concept_type: Mapped[str] = mapped_column(String(40), nullable=False)
    definition: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    primary_slide_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    slide_numbers_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    source_elements_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    frequency: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    document: Mapped["Document"] = relationship("Document", back_populates="slide_concepts")


class SlideConceptEdge(Base, TimestampMixin):
    __tablename__ = "slide_concept_edges"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    document_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_concept_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("slide_concepts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_concept_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("slide_concepts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_slide_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    evidence_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    document: Mapped["Document"] = relationship("Document", back_populates="slide_concept_edges")


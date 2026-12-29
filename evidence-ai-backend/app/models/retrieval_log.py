import uuid
from typing import Optional
from sqlalchemy import String, Integer, Float, Boolean, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.base import Base, TimestampMixin


class RetrievalLog(Base, TimestampMixin):
    __tablename__ = "retrieval_logs"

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
    message_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="SET NULL"),
        index=True,
        nullable=True
    )
    query: Mapped[str] = mapped_column(Text, nullable=False)
    retrieval_strategy: Mapped[str] = mapped_column(String(50), nullable=False)
    dense_results_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sparse_results_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fused_results_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reranked_results_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evidence_sufficient: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    top_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="retrieval_logs")

    def __repr__(self) -> str:
        return f"<RetrievalLog id={self.id} strat={self.retrieval_strategy} sufficient={self.evidence_sufficient}>"


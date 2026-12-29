from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, ConfigDict


class DocumentChunkOut(BaseModel):
    id: str
    chunk_index: int
    content: str
    page_number: int
    token_count: int
    metadata_json: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentOut(BaseModel):
    id: str
    name: str
    title: str
    type: str
    size: str
    sizeBytes: int
    status: str
    uploadedDate: str
    pages: int
    chunks: int
    evidenceCount: int
    author: str
    summary: Optional[str] = None
    processingStage: Optional[str] = None
    processingProgress: int = 100
    ocrUsed: bool = False
    ocrEngine: Optional[str] = None
    ocrPagesCount: int = 0
    ocrConfidence: Optional[float] = None
    retryCount: int = 0
    errorMessage: Optional[str] = None
    processingDetails: Optional[Any] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_doc(cls, doc):
        # Format human-readable size
        mb = doc.file_size / (1024 * 1024)
        if mb >= 1.0:
            size_str = f"{mb:.1f} MB"
        else:
            kb = doc.file_size / 1024
            size_str = f"{kb:.0f} KB" if kb >= 1.0 else f"{doc.file_size} B"

        date_str = doc.created_at.strftime("%b %d, %Y") if doc.created_at else "Just now"

        # Capitalize status for frontend badge consistency ("Indexed", "Processing", etc.)
        status_display = doc.status.capitalize() if doc.status else "Indexed"

        return cls(
            id=str(doc.id),
            name=doc.title,
            title=doc.title,
            type=doc.file_type.lower(),
            size=size_str,
            sizeBytes=doc.file_size,
            status=status_display,
            uploadedDate=date_str,
            pages=doc.total_pages,
            chunks=doc.total_chunks,
            evidenceCount=doc.evidence_count,
            author=doc.author or "Uploaded Document",
            summary=doc.summary or "Document extracted and indexed for evidence-aware retrieval.",
            processingStage=getattr(doc, "processing_stage", None) or (
                "failed" if (doc.status or "").lower() == "failed" else "completed"
            ),
            processingProgress=int(getattr(doc, "processing_progress", 100) if getattr(doc, "processing_progress", None) is not None else 100),
            ocrUsed=bool(getattr(doc, "ocr_used", False)),
            ocrEngine=getattr(doc, "ocr_engine", None),
            ocrPagesCount=int(getattr(doc, "ocr_pages_count", 0) or 0),
            ocrConfidence=getattr(doc, "ocr_confidence", None),
            retryCount=int(getattr(doc, "retry_count", 0) or 0),
            errorMessage=getattr(doc, "error_message", None),
            processingDetails=getattr(doc, "processing_details_json", None),
            created_at=doc.created_at
        )


class DocumentListResponse(BaseModel):
    data: List[DocumentOut]
    count: int


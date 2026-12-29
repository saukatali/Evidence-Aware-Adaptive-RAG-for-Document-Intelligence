import os
from typing import Optional, List
from fastapi import APIRouter, Depends, UploadFile, File, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import NotFoundException
from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.presentation import PresentationSlide, SlideElement
from app.schemas.document import DocumentOut, DocumentListResponse, DocumentChunkOut
from app.services.document_service import document_service
from app.services.document_intelligence_service import document_intelligence_service
from app.services.ocr_service import ocr_service
from app.services.otp_service import rate_limiter, TooManyRequestsException
from app.services.ppt_service import ppt_service
from app.services.slide_graph_service import slide_graph_service

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get(
    "/upload/config",
    status_code=status.HTTP_200_OK,
    summary="Expose dynamic upload limits, supported formats, and OCR capabilities"
)
def get_upload_config(current_user: User = Depends(get_current_user)):
    caps = ocr_service.get_capabilities()
    return {
        "data": {
            "maxUploadSizeMb": int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 80)),
            "supportedFormats": sorted(document_service.ALLOWED_EXTENSIONS),
            "maxPdfPages": int(getattr(settings, "UPLOAD_MAX_PDF_PAGES", 500)),
            "ocr": caps,
        }
    }


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload and index document (PDF with auto-OCR, DOCX, DOC, PPTX, PPT, XLSX, XLS, TXT up to 80 MB)"
)
def upload_document(
    response: Response,
    file: UploadFile = File(...),
    async_mode: bool = Query(False, description="Process large/OCR document in background and poll /status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed, retry_after = rate_limiter.check(
        f"doc:upload:{current_user.id}",
        limit=int(getattr(settings, "UPLOAD_RATE_LIMIT_PER_MIN", 30)),
        window_seconds=60,
    )
    if not allowed:
        raise TooManyRequestsException(
            f"Too many upload requests. Please wait {retry_after} seconds and try again.",
            retry_after=retry_after,
        )
    doc = document_service.upload_and_process_document(db, current_user, file, async_mode=async_mode)
    if async_mode:
        response.status_code = status.HTTP_202_ACCEPTED
    return {"data": DocumentOut.from_orm_doc(doc)}


@router.get(
    "/{document_id}/status",
    status_code=status.HTTP_200_OK,
    summary="Get live upload/OCR/indexing processing stage and progress for a document"
)
def get_document_status(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"data": document_service.get_processing_status(db, current_user.id, document_id)}


@router.post(
    "/{document_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry failed extraction/OCR/indexing safely without duplicating chunks"
)
def retry_document(
    document_id: str,
    async_mode: bool = Query(True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = document_service.retry_document_processing(db, current_user.id, document_id, async_mode=async_mode)
    return {"data": DocumentOut.from_orm_doc(doc)}


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List documents for current user with filtering"
)
def get_documents(
    search: Optional[str] = Query(None, description="Search by name or summary"),
    type: Optional[str] = Query(None, description="Filter by file type (pdf, docx, txt)"),
    status: Optional[str] = Query(None, description="Filter by status (indexed, processing, etc.)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    docs, count = document_service.get_documents(
        db=db,
        user_id=current_user.id,
        search=search,
        file_type=type,
        status=status
    )
    return DocumentListResponse(
        data=[DocumentOut.from_orm_doc(d) for d in docs],
        count=count
    )


@router.get(
    "/ppt/capabilities",
    status_code=status.HTTP_200_OK,
    summary="Report runtime PPTX, LibreOffice rendering, OCR, and multimodal vision capabilities"
)
def get_ppt_capabilities(current_user: User = Depends(get_current_user)):
    return {"data": ppt_service.get_multimodal_capabilities()}


@router.get(
    "/insights/corpus",
    status_code=status.HTTP_200_OK,
    summary="Get corpus-wide document classification, duplicate detection, and similarity relationships"
)
def get_corpus_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    data = document_intelligence_service.get_corpus_intelligence(db, current_user.id)
    return {"data": data}


@router.get(
    "/{document_id}/slides",
    status_code=status.HTTP_200_OK,
    summary="Get extracted slides, positioned elements, speaker notes, and multimodal metadata for a presentation"
)
def get_presentation_slides(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    doc = document_service.get_document_by_id(db, current_user.id, document_id)
    slides = list(
        db.scalars(
            select(PresentationSlide)
            .where(PresentationSlide.document_id == doc.id, PresentationSlide.user_id == current_user.id)
            .order_by(PresentationSlide.slide_number)
        ).all()
    )
    serialized = []
    for s in slides:
        elements_out = []
        for el in sorted(s.elements or [], key=lambda e: e.element_index):
            elements_out.append({
                "id": str(el.id),
                "elementIndex": el.element_index,
                "elementKey": el.element_key,
                "elementType": el.element_type,
                "shapeName": el.shape_name,
                "textContent": el.text_content,
                "structuredJson": el.structured_json,
                "coordinates": {
                    "x_pct": el.x_pct,
                    "y_pct": el.y_pct,
                    "w_pct": el.w_pct,
                    "h_pct": el.h_pct,
                },
                "zOrder": el.z_order,
                "hasAsset": bool(el.asset_path and os.path.exists(el.asset_path)),
                "assetEndpoint": (
                    f"/api/documents/{doc.id}/slides/elements/{el.id}/asset"
                    if (el.asset_path and os.path.exists(el.asset_path))
                    else None
                ),
            })
        serialized.append({
            "id": str(s.id),
            "slideNumber": s.slide_number,
            "slideKey": s.slide_key,
            "title": s.title,
            "layoutName": s.layout_name,
            "slideWidthPt": s.slide_width_pt,
            "slideHeightPt": s.slide_height_pt,
            "speakerNotes": s.speaker_notes,
            "summary": s.summary,
            "elementCount": s.element_count,
            "hasImages": s.has_images,
            "hasCharts": s.has_charts,
            "hasTables": s.has_tables,
            "hasDiagrams": s.has_diagrams,
            "multimodalStatus": s.multimodal_status,
            "visualCaption": s.visual_caption,
            "ocrText": s.ocr_text,
            "renderedImageAvailable": bool(s.rendered_image_path and os.path.exists(s.rendered_image_path)),
            "renderedImageEndpoint": (
                f"/api/documents/{doc.id}/slides/{s.slide_number}/image"
                if (s.rendered_image_path and os.path.exists(s.rendered_image_path))
                else None
            ),
            "elements": elements_out,
        })

    return {
        "data": {
            "documentId": str(doc.id),
            "presentationTitle": doc.title,
            "fileType": doc.file_type,
            "totalSlides": len(serialized) or doc.total_pages,
            "slides": serialized,
            "capabilities": ppt_service.get_multimodal_capabilities(),
        }
    }


@router.get(
    "/{document_id}/slides/{slide_number}/image",
    summary="Serve LibreOffice-rendered PNG image of a presentation slide when available"
)
def get_rendered_slide_image(
    document_id: str,
    slide_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    doc = document_service.get_document_by_id(db, current_user.id, document_id)
    slide = db.scalars(
        select(PresentationSlide).where(
            PresentationSlide.document_id == doc.id,
            PresentationSlide.user_id == current_user.id,
            PresentationSlide.slide_number == slide_number,
        )
    ).first()
    if not slide or not slide.rendered_image_path or not os.path.exists(slide.rendered_image_path):
        raise NotFoundException(f"Rendered slide image not available for slide {slide_number}")
    return FileResponse(path=slide.rendered_image_path, media_type="image/png")


@router.get(
    "/{document_id}/slides/elements/{element_id}/asset",
    summary="Serve embedded slide element image asset"
)
def get_slide_element_asset(
    document_id: str,
    element_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    doc = document_service.get_document_by_id(db, current_user.id, document_id)
    el = db.scalars(
        select(SlideElement).where(
            SlideElement.id == element_id,
            SlideElement.document_id == doc.id,
            SlideElement.user_id == current_user.id,
        )
    ).first()
    if not el or not el.asset_path or not os.path.exists(el.asset_path):
        raise NotFoundException("Slide visual asset not found")
    ext = os.path.splitext(el.asset_path)[1].lower().lstrip(".") or "png"
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    return FileResponse(path=el.asset_path, media_type=mime)


@router.get(
    "/{document_id}/slide-graph",
    status_code=status.HTTP_200_OK,
    summary="Get genuine Slide-Level Knowledge Graph (concepts, definitions, relationships linked to slides)"
)
def get_presentation_slide_graph(
    document_id: str,
    slide_number: Optional[int] = Query(None, ge=1),
    search: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    graph = slide_graph_service.get_presentation_graph(
        db=db,
        user_id=current_user.id,
        document_id=document_id,
        slide_number=slide_number,
        search=search,
    )
    return {"data": graph}


@router.get(
    "/{document_id}/insights",
    status_code=status.HTTP_200_OK,
    summary="Get automated AI intelligence insights for a document"
)
def get_document_insights(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    data = document_intelligence_service.get_document_insights(db, current_user.id, document_id)
    return {"data": data}


@router.get(
    "/{document_id}",
    status_code=status.HTTP_200_OK,
    summary="Get document details by ID"
)
def get_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    doc = document_service.get_document_by_id(db, current_user.id, document_id)
    return {"data": DocumentOut.from_orm_doc(doc)}


@router.get(
    "/{document_id}/chunks",
    status_code=status.HTTP_200_OK,
    summary="Get all chunks of a document"
)
def get_document_chunks(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    chunks = document_service.get_document_chunks(db, current_user.id, document_id)
    return {
        "data": [
            DocumentChunkOut(
                id=c.id,
                chunk_index=c.chunk_index,
                content=c.content,
                page_number=c.page_number,
                token_count=c.token_count,
                metadata_json=c.metadata_json
            ) for c in chunks
        ],
        "count": len(chunks)
    }


@router.get(
    "/{document_id}/file",
    summary="Download or stream original document file"
)
def get_document_file(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    doc = document_service.get_document_by_id(db, current_user.id, document_id)
    if not os.path.exists(doc.file_path):
        raise NotFoundException("Original file not found on disk")

    media_type = "application/octet-stream"
    if doc.file_type == "pdf":
        media_type = "application/pdf"
    elif doc.file_type == "docx":
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif doc.file_type == "doc":
        media_type = "application/msword"
    elif doc.file_type == "txt":
        media_type = "text/plain"
    elif doc.file_type == "xlsx":
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif doc.file_type == "xls":
        media_type = "application/vnd.ms-excel"
    elif doc.file_type == "pptx":
        media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif doc.file_type == "ppt":
        media_type = "application/vnd.ms-powerpoint"

    return FileResponse(
        path=doc.file_path,
        media_type=media_type,
        filename=doc.original_filename
    )


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a document and all related chunks and citations"
)
def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    document_service.delete_document(db, current_user.id, document_id)
    return {"success": True, "message": "Document deleted successfully"}


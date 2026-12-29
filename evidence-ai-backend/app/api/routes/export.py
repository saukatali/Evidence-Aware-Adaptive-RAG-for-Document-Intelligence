from typing import Optional, List
from pydantic import BaseModel
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.export_service import export_service

router = APIRouter(prefix="/export", tags=["Output & Export Center"])


class ExportReportRequest(BaseModel):
    report_type: str = "evidence_audit"  # chat_session | evidence_audit | corpus_inventory | research_compare
    format: str = "pdf"  # pdf | docx | csv
    chat_id: Optional[str] = None
    document_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    status_filter: Optional[str] = None
    topic: Optional[str] = None


@router.post(
    "/report",
    status_code=status.HTTP_200_OK,
    summary="Generate and download verified research reports in PDF, DOCX, or CSV"
)
def export_report(
    req: ExportReportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    raw_bytes, media_type, filename = export_service.build_report(
        db=db,
        user=current_user,
        report_type=req.report_type,
        file_format=req.format,
        chat_id=req.chat_id,
        document_id=req.document_id,
        document_ids=req.document_ids,
        status_filter=req.status_filter,
        topic=req.topic,
    )
    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


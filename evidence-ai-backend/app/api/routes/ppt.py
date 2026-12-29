from typing import List, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.ppt_study_service import ppt_study_service

router = APIRouter(prefix="/ppt", tags=["SAGE-RAG PPT Study & Research"])


class PPTStudyRequest(BaseModel):
    document_id: str = Field(..., min_length=1)
    task: str = Field(
        default="research_summary",
        description="cross_slide_compare | concept_explain | quiz | exam_prep | mind_map | rehearsal | research_summary",
    )
    topic: Optional[str] = None
    slide_numbers: Optional[List[int]] = None
    num_questions: int = Field(default=5, ge=1, le=10)


@router.post(
    "/study",
    status_code=status.HTTP_200_OK,
    summary="Run slide-grounded PPT research or education task preserving slide citations"
)
def run_ppt_study(
    req: PPTStudyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = ppt_study_service.run_study_task(
        db=db,
        user=current_user,
        document_id=req.document_id,
        task=req.task,
        topic=req.topic,
        slide_numbers=req.slide_numbers,
        num_questions=req.num_questions,
    )
    return {"data": result}


from typing import List, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.research_service import research_service

router = APIRouter(prefix="/research", tags=["Research Intelligence"])


class CompareDocumentsRequest(BaseModel):
    document_ids: List[str] = Field(..., min_length=2)
    topic: Optional[str] = None
    mode: str = "compare"


@router.post(
    "/compare",
    status_code=status.HTTP_200_OK,
    summary="Cross-document comparison, contradiction analysis, and coverage scoring"
)
def compare_documents(
    req: CompareDocumentsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = research_service.compare_documents(
        db=db,
        user=current_user,
        document_ids=req.document_ids,
        topic=req.topic,
        mode=req.mode,
    )
    return {"data": result}


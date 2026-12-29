from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.search_service import search_service

router = APIRouter(prefix="/search", tags=["Global Intelligent Search"])


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="Search across user documents, semantic passages, and verified evidence"
)
def global_search(
    q: str = Query(..., min_length=1, description="Search query string"),
    mode: str = Query("hybrid", description="Search strategy: hybrid, semantic, keyword"),
    type: Optional[str] = Query(None, description="Optional file extension filter"),
    document_id: Optional[str] = Query(None, description="Optional single document filter"),
    scope: str = Query("all", description="Scope: all, documents, passages, evidence"),
    limit: int = Query(15, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = search_service.global_search(
        db=db,
        user_id=current_user.id,
        query=q,
        mode=mode,
        file_type=type,
        document_id=document_id,
        scope=scope,
        limit=limit,
    )
    return {"data": result}


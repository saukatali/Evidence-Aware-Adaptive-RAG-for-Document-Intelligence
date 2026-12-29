from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.services.citation_service import citation_service

router = APIRouter(tags=["Evidence & Citations"])


@router.get(
    "/evidence",
    status_code=status.HTTP_200_OK,
    summary="Get verified evidence registry with filtering"
)
def get_evidence(
    status: Optional[str] = Query(
        None,
        description="Filter by verification status (Supported, Partially Supported, Unsupported, Conflicting, or snake_case aliases)"
    ),
    documentId: Optional[str] = Query(None, description="Filter by document ID"),
    search: Optional[str] = Query(None, description="Search claim, passage, or document name"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    data, count = citation_service.get_evidence_registry(
        db=db,
        user_id=current_user.id,
        status=status,
        document_id=documentId,
        search=search
    )
    return {"data": data, "count": count}


@router.get(
    "/citations/{citation_id}",
    status_code=status.HTTP_200_OK,
    summary="Get citation details by ID"
)
def get_citation(
    citation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    citation = citation_service.get_citation_by_id(db, current_user.id, citation_id)
    return {"data": citation}


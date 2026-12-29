from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import ForbiddenException, NotFoundException
from app.database.connection import get_db
from app.models.document import Document
from app.models.user import User
from app.services.cross_doc_service import cross_doc_service
from app.services.knowledge_graph_service import knowledge_graph_service
from app.services.table_intelligence_service import table_intelligence_service

router = APIRouter(tags=["Phase 3 Intelligence"])


class GraphRebuildRequest(BaseModel):
    document_id: Optional[str] = None


class TableQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=400)


class DocumentVersionRequest(BaseModel):
    version_group: Optional[str] = Field(None, max_length=128)
    version_number: Optional[int] = Field(None, ge=1)


class VersionDiffRequest(BaseModel):
    old_document_id: str
    new_document_id: str


@router.get("/graph", status_code=status.HTTP_200_OK, summary="Explore workspace Knowledge Graph across documents")
def get_workspace_graph(
    document_ids: Optional[str] = Query(None, description="Comma-separated document IDs"),
    entity_type: Optional[str] = Query(None, description="SYSTEM, CONCEPT, ORG, METRIC, PERSON"),
    search: Optional[str] = Query(None),
    limit_nodes: int = Query(100, ge=10, le=250),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc_id_list: Optional[List[str]] = (
        [d.strip() for d in document_ids.split(",") if d.strip()] if document_ids else None
    )
    data = knowledge_graph_service.get_graph(
        db=db,
        user_id=current_user.id,
        document_ids=doc_id_list,
        entity_type=entity_type,
        search=search,
        limit_nodes=limit_nodes,
    )
    return {"data": data}


@router.get(
    "/documents/{document_id}/graph",
    status_code=status.HTTP_200_OK,
    summary="Get Knowledge Graph for a single authorized document",
)
def get_document_graph(
    document_id: str,
    entity_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = knowledge_graph_service.get_graph(
        db=db,
        user_id=current_user.id,
        document_ids=[document_id],
        entity_type=entity_type,
        search=search,
    )
    return {"data": data}


@router.post(
    "/graph/rebuild",
    status_code=status.HTTP_200_OK,
    summary="Rebuild Knowledge Graph for one document or all indexed documents",
)
def rebuild_knowledge_graph(
    req: GraphRebuildRequest = GraphRebuildRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = knowledge_graph_service.rebuild_for_user(
        db=db,
        user_id=current_user.id,
        document_id=req.document_id,
    )
    return {"data": data}


@router.get(
    "/documents/{document_id}/tables",
    status_code=status.HTTP_200_OK,
    summary="List structured tables and charts extracted from PDF, DOCX, PPTX, XLSX, or XLS",
)
def get_document_tables(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise NotFoundException(f"Document '{document_id}' not found")
    if doc.user_id != current_user.id:
        raise ForbiddenException("Access denied to this document")
    tables = table_intelligence_service.get_document_tables(db, current_user.id, document_id)
    return {"data": tables, "count": len(tables)}


@router.post(
    "/documents/{document_id}/tables/query",
    status_code=status.HTTP_200_OK,
    summary="Query extracted tables with deterministic cell-level validation",
)
def query_document_tables(
    document_id: str,
    req: TableQueryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise NotFoundException(f"Document '{document_id}' not found")
    if doc.user_id != current_user.id:
        raise ForbiddenException("Access denied to this document")
    results = table_intelligence_service.retrieve_table_evidence(
        db=db,
        user_id=current_user.id,
        query=req.query,
        document_ids=[document_id],
        doc_title_map={str(doc.id): doc.title},
    )
    return {"data": results, "count": len(results)}


@router.patch(
    "/documents/{document_id}/version",
    status_code=status.HTTP_200_OK,
    summary="Assign version group and version number metadata to a document",
)
def update_document_version(
    document_id: str,
    req: DocumentVersionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise NotFoundException(f"Document '{document_id}' not found")
    if doc.user_id != current_user.id:
        raise ForbiddenException("Access denied to this document")
    doc.version_group = req.version_group.strip() if req.version_group else None
    doc.version_number = req.version_number
    db.commit()
    db.refresh(doc)
    return {
        "data": {
            "id": str(doc.id),
            "title": doc.title,
            "versionGroup": doc.version_group,
            "versionNumber": doc.version_number,
        }
    }


@router.post(
    "/research/version-diff",
    status_code=status.HTTP_200_OK,
    summary="Compare two versions of a document (added, removed, modified facts, and table changes)",
)
def compare_document_versions(
    req: VersionDiffRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = cross_doc_service.compare_versions(
        db=db,
        user=current_user,
        old_document_id=req.old_document_id,
        new_document_id=req.new_document_id,
    )
    return {"data": data}


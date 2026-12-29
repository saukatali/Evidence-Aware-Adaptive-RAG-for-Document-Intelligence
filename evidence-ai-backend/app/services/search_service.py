from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import select, or_

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.citation import Citation
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.services.citation_service import citation_service


class SearchService:
    """
    Global Intelligent Search spanning document metadata, pgvector semantic passages,
    BM25 keyword hits, and verified citation records strictly isolated per user.
    """

    def global_search(
        self,
        db: Session,
        user_id: str,
        query: str,
        mode: str = "hybrid",
        file_type: Optional[str] = None,
        document_id: Optional[str] = None,
        scope: str = "all",
        limit: int = 15,
    ) -> Dict[str, Any]:
        q_clean = (query or "").strip()
        if not q_clean:
            return {
                "query": "",
                "mode": mode,
                "documents": [],
                "passages": [],
                "evidence": [],
            }

        clean_type = file_type.lower().strip() if file_type and file_type.lower() != "all" else None
        clean_doc_id = document_id if document_id and document_id != "all" else None

        matching_docs: List[Dict[str, Any]] = []
        matching_passages: List[Dict[str, Any]] = []
        matching_evidence: List[Dict[str, Any]] = []

        # 1. Document Metadata & Title Search
        if scope in ("all", "documents"):
            doc_stmt = select(Document).where(Document.user_id == user_id)
            if clean_type:
                doc_stmt = doc_stmt.where(Document.file_type == clean_type)
            if clean_doc_id:
                doc_stmt = doc_stmt.where(Document.id == clean_doc_id)

            pattern = f"%{q_clean}%"
            doc_stmt = doc_stmt.where(
                or_(
                    Document.title.ilike(pattern),
                    Document.summary.ilike(pattern),
                    Document.author.ilike(pattern),
                )
            ).order_by(Document.created_at.desc()).limit(limit)

            for d in db.scalars(doc_stmt).all():
                matching_docs.append({
                    "id": str(d.id),
                    "name": d.title,
                    "type": d.file_type.lower(),
                    "status": d.status.capitalize() if d.status else "Indexed",
                    "pages": d.total_pages,
                    "chunks": d.total_chunks,
                    "summary": d.summary or "",
                    "uploadedDate": d.created_at.strftime("%b %d, %Y") if d.created_at else "Recent",
                })

        # 2. Passage Search (Hybrid / Semantic pgvector / Sparse BM25)
        if scope in ("all", "passages"):
            chunk_stmt = select(DocumentChunk).where(DocumentChunk.user_id == user_id)
            if clean_doc_id:
                chunk_stmt = chunk_stmt.where(DocumentChunk.document_id == clean_doc_id)
            if clean_type:
                chunk_stmt = chunk_stmt.join(Document, DocumentChunk.document_id == Document.id).where(
                    Document.file_type == clean_type
                )
            corpus_chunks = list(db.scalars(chunk_stmt).all())

            if corpus_chunks:
                strategy = mode if mode in ("hybrid", "dense", "sparse") else "hybrid"
                if mode == "semantic":
                    strategy = "dense"
                elif mode == "keyword":
                    strategy = "sparse"

                raw_hits = hybrid_retriever.retrieve(
                    query=q_clean,
                    chunks=corpus_chunks,
                    top_k=limit,
                    strategy=strategy,
                    db=db,
                    user_id=user_id,
                    document_id=clean_doc_id,
                    file_types=[clean_type] if clean_type else None,
                )
                reranked_hits = reranker.rerank(query=q_clean, candidates=raw_hits, top_n=limit)

                doc_lookup = {
                    str(d.id): d
                    for d in db.scalars(select(Document).where(Document.user_id == user_id)).all()
                }
                for hit in reranked_hits:
                    ch = hit["chunk"]
                    doc_obj = doc_lookup.get(str(ch.document_id))
                    meta = ch.metadata_json if isinstance(ch.metadata_json, dict) else {}
                    sheet = meta.get("sheet_name")
                    matching_passages.append({
                        "chunkId": str(ch.id),
                        "chunkIndex": ch.chunk_index,
                        "documentId": str(ch.document_id),
                        "documentName": doc_obj.title if doc_obj else "Indexed Document",
                        "fileType": doc_obj.file_type if doc_obj else "txt",
                        "page": f"Sheet: {sheet}" if sheet else ch.page_number,
                        "pageNumber": ch.page_number,
                        "sheetName": sheet,
                        "snippet": " ".join((ch.content or "").split())[:420],
                        "score": round(float(hit.get("rerank_score", hit.get("score", 0.0))), 3),
                        "strategy": hit.get("strategy", strategy),
                    })

        # 3. Verified Evidence Citation Search
        if scope in ("all", "evidence"):
            ev_items, _ = citation_service.get_evidence_registry(
                db=db,
                user_id=user_id,
                document_id=clean_doc_id,
                search=q_clean,
            )
            matching_evidence = ev_items[:limit]

        return {
            "query": q_clean,
            "mode": mode,
            "documents": matching_docs,
            "passages": matching_passages,
            "evidence": matching_evidence,
        }


search_service = SearchService()


import re
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import select, or_, func

from app.models.citation import Citation
from app.models.document import Document
from app.core.exceptions import NotFoundException
from app.core.logging import logger


class CitationService:
    """
    Manages Citation lifecycle, persistence, verification registry, and deep-linking.
    """

    CANONICAL_STATUS_MAP: Dict[str, str] = {
        "supported": "Supported",
        "partially supported": "Partially Supported",
        "unsupported": "Unsupported",
        "conflicting": "Conflicting",
        "contradicted": "Conflicting",
    }

    @classmethod
    def normalize_verification_status(
        cls,
        raw_status: Optional[str]
    ) -> Tuple[bool, Optional[str]]:
        """
        Normalize a verification status query filter into (should_filter, canonical_status).
        Returns (False, None) for omitted/empty/'all' inputs, (True, canonical) for valid
        statuses, and (True, None) for unrecognized non-empty values.
        """
        if raw_status is None:
            return False, None
        cleaned = re.sub(r"[\s_\-]+", " ", raw_status.strip().lower()).strip()
        if not cleaned or cleaned == "all":
            return False, None
        return True, cls.CANONICAL_STATUS_MAP.get(cleaned)

    def persist_citations(
        self,
        db: Session,
        message_id: str,
        passages: List[Dict[str, Any]],
        claims: List[Dict[str, Any]]
    ) -> List[Citation]:
        persisted = []

        # Preserve every claim associated with each citationRef without overwriting earlier claims
        ref_to_claims: Dict[str, List[Dict[str, str]]] = {}
        for c in claims:
            refs = c.get("citationRefs")
            if refs is None:
                single_ref = c.get("citation_ref")
                refs = [single_ref] if single_ref else []
            # Skip unlinked or Unsupported claims so they never overwrite a grounded citation
            if not refs or c.get("status") == "Unsupported":
                continue
            for ref in refs:
                if ref:
                    ref_to_claims.setdefault(ref, []).append({
                        "text": c.get("text", ""),
                        "status": c.get("status", "Supported")
                    })

        doc_ids = set()
        for idx, p in enumerate(passages, start=1):
            chunk = p.get("chunk")
            doc_id = chunk.document_id if chunk else p.get("document_id")
            if not doc_id:
                continue

            cit_ref = f"[{idx}]"
            linked_claims = ref_to_claims.get(cit_ref, [])
            claim_info = linked_claims[0] if linked_claims else {
                "text": f"Grounded claim derived from passage {cit_ref}",
                "status": "Supported"
            }

            cit = Citation(
                message_id=message_id,
                document_id=doc_id,
                chunk_id=chunk.id if chunk else p.get("chunk_id"),
                citation_index=idx,
                citation_ref=cit_ref,
                claim_text=claim_info["text"],
                source_text=chunk.content if chunk else p.get("passage", ""),
                page_number=chunk.page_number if chunk else p.get("page", 1),
                similarity_score=float(p.get("score", 0.0)),
                reranking_score=float(p.get("rerank_score", p.get("score", 0.0))),
                verification_status=claim_info["status"]
            )
            db.add(cit)
            persisted.append(cit)
            doc_ids.add(doc_id)

        # Update evidence_count on affected documents
        for d_id in doc_ids:
            doc = db.get(Document, d_id)
            if doc:
                doc.evidence_count = (doc.evidence_count or 0) + 1

        db.commit()
        logger.info(f"Persisted {len(persisted)} verified citations for message {message_id}")
        return persisted

    @staticmethod
    def extract_page_provenance(cit: Citation) -> Tuple[Any, int, Optional[str]]:
        """Return display page coordinate, safe integer pageNumber (>=1), and optional sheetName."""
        numeric_page = cit.page_number if isinstance(cit.page_number, int) and cit.page_number >= 1 else 1
        meta = getattr(cit.chunk, "metadata_json", None) if cit.chunk else None
        sheet_name = meta.get("sheet_name") if isinstance(meta, dict) else None
        is_slide = bool(meta.get("is_slide")) if isinstance(meta, dict) else False
        slide_number = meta.get("slide_number") if isinstance(meta, dict) else None
        if sheet_name:
            page_display: Any = f"Sheet: {sheet_name}"
        elif is_slide:
            s_num = slide_number if isinstance(slide_number, int) and slide_number >= 1 else numeric_page
            page_display = f"Slide {s_num}"
            numeric_page = s_num
        else:
            page_display = numeric_page
        return page_display, numeric_page, sheet_name

    def format_evidence_item(
        self,
        cit: Citation,
        doc: Optional[Document] = None,
        include_registry_fields: bool = False
    ) -> Dict[str, Any]:
        """Serialize a persisted Citation into a canonical EvidenceItemDTO dictionary."""
        resolved_doc = doc or getattr(cit, "document", None)
        doc_name = resolved_doc.title if resolved_doc else "Deleted or Unavailable Document"
        page_display, numeric_page, sheet_name = self.extract_page_provenance(cit)
        score = cit.reranking_score if cit.reranking_score is not None else (cit.similarity_score or 0.85)
        meta = getattr(cit.chunk, "metadata_json", None) if cit.chunk else None
        is_slide = bool(isinstance(meta, dict) and meta.get("is_slide"))

        item: Dict[str, Any] = {
            "id": str(cit.id),
            "citationRef": cit.citation_ref,
            "documentId": str(cit.document_id),
            "documentName": doc_name,
            "page": page_display,
            "pageNumber": numeric_page,
            "sheetName": sheet_name,
            "chunkId": str(cit.chunk_id) if cit.chunk_id else None,
            "relevanceScore": round(float(score), 2),
            "status": cit.verification_status,
            "passage": cit.source_text,
            "claimAssociation": cit.claim_text,
        }
        if is_slide and isinstance(meta, dict):
            item["isSlide"] = True
            item["slideNumber"] = meta.get("slide_number") or numeric_page
            item["slideTitle"] = meta.get("slide_title")
            item["slideId"] = meta.get("slide_id") or meta.get("slide_key")
            item["elementId"] = meta.get("element_id")
            item["elementType"] = meta.get("element_type")
            item["visualRegion"] = meta.get("coordinates")
        if include_registry_fields:
            item["claim"] = cit.claim_text
            item["verifiedDate"] = cit.created_at.strftime("%b %d, %Y") if cit.created_at else "Recently"
        return item

    def get_evidence_registry(
        self,
        db: Session,
        user_id: str,
        status: Optional[str] = None,
        document_id: Optional[str] = None,
        search: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], int]:
        # Join Citation with Document to ensure user ownership
        stmt = (
            select(Citation, Document)
            .join(Document, Citation.document_id == Document.id)
            .where(Document.user_id == user_id)
        )

        should_filter, canonical_status = self.normalize_verification_status(status)
        if should_filter:
            if canonical_status is None:
                return [], 0
            stmt = stmt.where(
                func.lower(Citation.verification_status) == canonical_status.lower()
            )

        if document_id and document_id.lower() != "all":
            stmt = stmt.where(Citation.document_id == document_id)

        if search:
            search_pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Citation.claim_text.ilike(search_pattern),
                    Citation.source_text.ilike(search_pattern),
                    Document.title.ilike(search_pattern)
                )
            )

        stmt = stmt.order_by(Citation.created_at.desc())
        results = db.execute(stmt).all()

        formatted = [
            self.format_evidence_item(cit, doc=doc, include_registry_fields=True)
            for cit, doc in results
        ]

        return formatted, len(formatted)

    def get_citation_by_id(self, db: Session, user_id: str, citation_id: str) -> Dict[str, Any]:
        stmt = (
            select(Citation, Document)
            .join(Document, Citation.document_id == Document.id)
            .where(Citation.id == citation_id, Document.user_id == user_id)
        )
        result = db.execute(stmt).first()
        if not result:
            raise NotFoundException(f"Citation with id '{citation_id}' not found")

        cit, doc = result
        return self.format_evidence_item(cit, doc=doc, include_registry_fields=True)


citation_service = CitationService()


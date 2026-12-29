import re
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.rag.answer_generator import answer_generator
from app.rag.claim_verifier import claim_verifier
from app.core.exceptions import ValidationException, ForbiddenException


class ResearchService:
    """
    Executes Multi-Document Cross-Verification, Findings Comparison, Contradiction Detection,
    and Structured Research Synthesis strictly grounded in user-owned PostgreSQL documents.
    """

    def compare_documents(
        self,
        db: Session,
        user: User,
        document_ids: List[str],
        topic: Optional[str] = None,
        mode: str = "compare"
    ) -> Dict[str, Any]:
        clean_ids = [did for did in dict.fromkeys(document_ids or []) if did and did != "all"]
        if len(clean_ids) < 2:
            raise ValidationException("Select at least 2 indexed documents to run cross-document comparison.")

        docs: List[Document] = []
        for did in clean_ids:
            doc = db.get(Document, did)
            if not doc:
                raise ValidationException(f"Document '{did}' not found.")
            if doc.user_id != user.id:
                raise ForbiddenException("Access denied to one or more selected documents.")
            docs.append(doc)

        effective_topic = (topic or "").strip() or "main objectives findings architecture methodology metrics"
        per_doc_evidence: List[Dict[str, Any]] = []
        combined_passages: List[Dict[str, Any]] = []
        doc_title_map = {str(d.id): d.title for d in docs}

        for doc in docs:
            doc_chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user.id)
                    .order_by(DocumentChunk.chunk_index)
                ).all()
            )
            if not doc_chunks:
                per_doc_evidence.append({
                    "documentId": str(doc.id),
                    "documentName": doc.title,
                    "fileType": doc.file_type,
                    "matchedCount": 0,
                    "topSnippet": None,
                    "passages": [],
                    "coverageStatus": "No Indexed Chunks",
                })
                continue

            raw = hybrid_retriever.retrieve(
                query=effective_topic,
                chunks=doc_chunks,
                top_k=4,
                strategy="hybrid",
                db=db,
                user_id=user.id,
                document_id=str(doc.id),
            )
            ranked = reranker.rerank(query=effective_topic, candidates=raw, top_n=2)

            if not ranked and doc_chunks:
                ranked = [{
                    "chunk": doc_chunks[0],
                    "score": 0.4,
                    "rerank_score": 0.4,
                    "final_rank": 1,
                    "strategy": "lead_excerpt",
                }]

            formatted_passages = []
            for p in ranked:
                ch = p["chunk"]
                meta = ch.metadata_json if isinstance(ch.metadata_json, dict) else {}
                sheet = meta.get("sheet_name")
                formatted_passages.append({
                    "chunkId": str(ch.id),
                    "documentId": str(doc.id),
                    "documentName": doc.title,
                    "page": f"Sheet: {sheet}" if sheet else ch.page_number,
                    "pageNumber": ch.page_number,
                    "sheetName": sheet,
                    "score": round(float(p.get("rerank_score", p.get("score", 0.0))), 3),
                    "excerpt": " ".join((ch.content or "").split())[:420],
                })
                combined_passages.append(p)

            per_doc_evidence.append({
                "documentId": str(doc.id),
                "documentName": doc.title,
                "fileType": doc.file_type,
                "matchedCount": len(formatted_passages),
                "topSnippet": formatted_passages[0]["excerpt"] if formatted_passages else None,
                "passages": formatted_passages,
                "coverageStatus": "Covered" if formatted_passages and formatted_passages[0]["score"] >= 0.2 else "Partial Coverage",
            })

        # Pairwise cross-document alignment, neural NLI contradiction detection, themes, and gap analysis
        agreements: List[Dict[str, Any]] = []
        contradictions: List[Dict[str, Any]] = []
        gaps: List[Dict[str, Any]] = []
        doc_chunks_map: Dict[str, List[DocumentChunk]] = {}
        doc_sentence_groups: List[Dict[str, Any]] = []

        from app.services.cross_doc_service import cross_doc_service

        for doc in docs:
            d_chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user.id)
                    .order_by(DocumentChunk.chunk_index)
                ).all()
            )
            doc_chunks_map[str(doc.id)] = d_chunks
            doc_sentence_groups.append({
                "documentId": str(doc.id),
                "title": doc.title,
                "sentences": cross_doc_service._split_factual_sentences(d_chunks, max_sentences=14),
            })

        nli_contradictions, contradiction_method = cross_doc_service.detect_cross_doc_contradictions_nli(
            doc_sentence_groups, max_pairs=18
        )
        contradictions.extend(nli_contradictions)

        for i in range(len(per_doc_evidence)):
            doc_a = per_doc_evidence[i]
            if not doc_a["passages"]:
                gaps.append({
                    "documentId": doc_a["documentId"],
                    "documentName": doc_a["documentName"],
                    "reason": "Document contains no matching passages for this inquiry.",
                })
                continue

            for j in range(i + 1, len(per_doc_evidence)):
                doc_b = per_doc_evidence[j]
                if not doc_b["passages"]:
                    continue

                text_a = doc_a["passages"][0]["excerpt"]
                text_b = doc_b["passages"][0]["excerpt"]
                words_a = set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', text_a.lower()))
                words_b = set(re.findall(r'\b[a-zA-Z0-9]{3,}\b', text_b.lower()))
                union = words_a.union(words_b)
                shared = words_a.intersection(words_b)
                jaccard = len(shared) / len(union) if union else 0.0
                shared_terms = sorted(list(shared))[:6]

                if jaccard >= 0.08 or len(shared_terms) >= 3:
                    agreements.append({
                        "docA": doc_a["documentName"],
                        "docB": doc_b["documentName"],
                        "sharedTerms": shared_terms,
                        "overlapRatio": round(jaccard, 3),
                        "note": "Shared terminology and aligned contextual focus detected.",
                    })

        themes_bundle = cross_doc_service.extract_themes(
            db=db,
            user_id=user.id,
            doc_ids=[str(d.id) for d in docs],
            doc_title_map=doc_title_map,
            doc_chunks_map=doc_chunks_map,
        )

        # Synthesize cross-document answer via AnswerGenerator (reusing strict evidence pipeline)
        gen_result = answer_generator.generate_answer(
            query=f"Compare selected documents regarding: {effective_topic}",
            passages=combined_passages,
            sufficiency={"sufficient": bool(combined_passages), "confidence_score": 0.8 if combined_passages else 0.0},
            is_conversational=False,
            is_summary=True,
            mode=mode or "compare",
            doc_title_map=doc_title_map,
        )

        docs_with_hits = sum(1 for item in per_doc_evidence if item["matchedCount"] > 0)
        coverage_score = round((docs_with_hits / len(docs)) * 100.0, 1)

        return {
            "topic": effective_topic,
            "documentCount": len(docs),
            "coverageScore": coverage_score,
            "synthesis": gen_result["text"],
            "claims": gen_result.get("claims", []),
            "engineInfo": gen_result.get("engine_info", {}),
            "documentFindings": per_doc_evidence,
            "agreements": agreements,
            "contradictions": contradictions,
            "contradictionMethod": contradiction_method,
            "commonThemes": themes_bundle["commonThemes"],
            "uniqueTopics": themes_bundle["uniqueTopics"],
            "gaps": gaps,
        }


research_service = ResearchService()


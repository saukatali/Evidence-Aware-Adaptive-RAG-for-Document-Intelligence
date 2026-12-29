import time
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.retrieval_log import RetrievalLog
from app.rag.adaptive_retriever import adaptive_retriever
from app.core.logging import logger


class RAGOrchestrator:
    """
    Unified coordinator for Adaptive Hybrid Retrieval pipeline:
    Query Analysis & Rewriting -> Multi-Doc/Metadata-Filtered Hybrid Retrieval & Expansion ->
    Deduplication & Reranking -> Sufficiency Evaluation -> Metrics & Diagnostics Logging.
    """

    def retrieve_evidence(
        self,
        db: Session,
        user_id: str,
        query: str,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        file_types: Optional[List[str]] = None,
        force_strategy: Optional[str] = None,
        message_id: Optional[str] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        has_selected_docs: bool = False,
        has_session_doc: bool = False,
        doc_title_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        start_time = time.perf_counter()

        clean_doc_ids = [did for did in (document_ids or []) if did and did != "all"]
        if not clean_doc_ids and document_id and document_id != "all":
            clean_doc_ids = [document_id]

        # 1. Fetch candidate chunks from database strictly scoped to user_id
        chunk_query = select(DocumentChunk).where(DocumentChunk.user_id == user_id)
        if clean_doc_ids:
            chunk_query = chunk_query.where(DocumentChunk.document_id.in_(clean_doc_ids))

        if file_types:
            clean_types = [ft.lower().strip() for ft in file_types if ft and ft.lower() != "all"]
            if clean_types:
                chunk_query = chunk_query.join(Document, DocumentChunk.document_id == Document.id).where(
                    Document.file_type.in_(clean_types)
                )
        else:
            clean_types = []

        candidate_chunks = list(db.scalars(chunk_query).all())
        logger.info(
            f"Retrieved {len(candidate_chunks)} candidate chunks from database for user {user_id} "
            f"(docs: {clean_doc_ids or 'all'})"
        )

        if not candidate_chunks:
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return {
                "query": query,
                "strategy": force_strategy or "hybrid",
                "passages": [],
                "sufficiency": {
                    "sufficient": False,
                    "confidence_score": 0.0,
                    "reason": "No indexed document chunks found for this query."
                },
                "latency_ms": elapsed_ms,
                "adaptive": {
                    "iterations_executed": 0,
                    "expanded": False,
                    "expansion_history": []
                },
                "diagnostics": {
                    "rewritten_query": query,
                    "sub_queries": [],
                    "deduplicated_count": 0,
                    "unique_documents_hit": 0,
                    "multi_query_used": False,
                    "file_types_filter": clean_types
                },
                "multiHopTrace": [],
                "missingEvidenceGaps": [],
                "tableEvidence": [],
                "reasoningDiagnostics": None,
                "graphContext": None,
            }

        # 2. Phase 3 Bounded Multi-Hop, Knowledge Graph, Table & Self-Reflective Evidence Gathering
        from app.rag.query_analyzer import query_analyzer
        from app.rag.multi_hop_retriever import multi_hop_retriever

        q_analysis = query_analyzer.analyze(
            query,
            has_selected_docs=bool(has_selected_docs or clean_doc_ids),
            has_session_doc=bool(has_session_doc or clean_doc_ids),
            conversation_history=conversation_history,
        )
        mh_result = {
            "isMultiHop": False,
            "extraCandidates": [],
            "multiHopTrace": [],
            "missingEvidenceGaps": [],
            "tableEvidence": [],
            "graphContext": None,
            "reasoningDiagnostics": None,
        }
        try:
            mh_result = multi_hop_retriever.execute(
                db=db,
                user_id=user_id,
                query=query,
                corpus_chunks=candidate_chunks,
                analysis=q_analysis,
                document_ids=clean_doc_ids or None,
                file_types=clean_types or None,
                force_strategy=force_strategy,
                doc_title_map=doc_title_map,
            )
        except Exception as mh_err:
            logger.warning(f"Multi-hop/KG/table enrichment skipped cleanly: {mh_err}")

        # 3. Execute Adaptive Retrieval Workflow with native pgvector and BM25 RRF
        adaptive_result = adaptive_retriever.retrieve_adaptive(
            query=query,
            corpus_chunks=candidate_chunks,
            force_strategy=force_strategy,
            db=db,
            user_id=user_id,
            document_id=document_id if len(clean_doc_ids) == 1 else None,
            document_ids=clean_doc_ids or None,
            file_types=clean_types or None,
            conversation_history=conversation_history,
            has_selected_docs=bool(has_selected_docs or clean_doc_ids),
            has_session_doc=bool(has_session_doc or clean_doc_ids),
            extra_candidates=mh_result.get("extraCandidates") or None,
        )

        reranked_passages = adaptive_result["passages"]
        sufficiency = adaptive_result["sufficiency"]
        strategy = adaptive_result["strategy"]

        # Strict document scoping: when specific document(s) are selected, never leak chunks
        # from other documents in the user's knowledge base.
        if clean_doc_ids:
            allowed_doc_set = set(clean_doc_ids)
            reranked_passages = [
                p for p in reranked_passages
                if str(p["chunk"].document_id) in allowed_doc_set
            ]
            if not reranked_passages and sufficiency.get("sufficient", False):
                sufficiency = {
                    **sufficiency,
                    "sufficient": False,
                    "confidence_score": 0.0,
                    "reason": "No matching passages were found in the selected document.",
                }

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        # 3. Record Retrieval Log for Auditing and Analytics
        retrieval_log = RetrievalLog(
            user_id=user_id,
            message_id=message_id,
            query=query,
            retrieval_strategy=strategy,
            dense_results_count=adaptive_result.get("total_unique_chunks_evaluated", len(reranked_passages)),
            sparse_results_count=adaptive_result.get("total_unique_chunks_evaluated", len(reranked_passages)),
            fused_results_count=adaptive_result.get("total_unique_chunks_evaluated", len(reranked_passages)),
            reranked_results_count=len(reranked_passages),
            evidence_sufficient=sufficiency.get("sufficient", False),
            top_score=sufficiency.get("top_score", 0.0),
            latency_ms=elapsed_ms
        )
        db.add(retrieval_log)
        db.commit()

        diagnostics = adaptive_result.get("diagnostics", {})
        diagnostics["file_types_filter"] = clean_types
        rerank_ms = int(diagnostics.get("rerank_latency_ms", 0) or 0)
        diagnostics["retrieval_latency_ms"] = max(0, elapsed_ms - rerank_ms)

        logger.info(
            f"RAG Adaptive Retrieval complete: query='{query[:35]}...' | strategy={strategy} | "
            f"passages={len(reranked_passages)} | iterations={adaptive_result.get('iterations_executed')} | "
            f"expanded={adaptive_result.get('expanded')} | sufficient={sufficiency.get('sufficient')} | "
            f"latency={elapsed_ms}ms"
        )

        return {
            "query": query,
            "strategy": strategy,
            "passages": reranked_passages,
            "sufficiency": sufficiency,
            "retrieval_log_id": retrieval_log.id,
            "latency_ms": elapsed_ms,
            "adaptive": {
                "iterations_executed": adaptive_result.get("iterations_executed", 1),
                "expanded": adaptive_result.get("expanded", False),
                "total_unique_chunks_evaluated": adaptive_result.get("total_unique_chunks_evaluated", len(reranked_passages)),
                "expansion_history": adaptive_result.get("expansion_history", [])
            },
            "diagnostics": diagnostics,
            "multiHopTrace": mh_result.get("multiHopTrace") or [],
            "missingEvidenceGaps": mh_result.get("missingEvidenceGaps") or [],
            "tableEvidence": mh_result.get("tableEvidence") or [],
            "reasoningDiagnostics": mh_result.get("reasoningDiagnostics"),
            "graphContext": mh_result.get("graphContext"),
        }


rag_orchestrator = RAGOrchestrator()

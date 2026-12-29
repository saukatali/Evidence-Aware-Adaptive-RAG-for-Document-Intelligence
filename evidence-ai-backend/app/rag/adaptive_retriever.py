import re
import time
from typing import List, Dict, Any, Optional, Set, Tuple
from app.models.document_chunk import DocumentChunk
from app.rag.query_analyzer import query_analyzer
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.rag.evidence_evaluator import evidence_evaluator
from app.core.config import settings
from app.core.logging import logger


class AdaptiveRetriever:
    """
    Evidence-Aware Adaptive Retrieval Engine supporting:
    - Query rewriting and multi-query expansion
    - Iterative sufficiency-driven depth expansion
    - Multi-document balanced candidate retrieval
    - Near-duplicate passage deduplication
    - Adjacent parent/neighbor chunk enrichment
    """

    DEFAULT_MAX_ITERATIONS = 3
    EXPANSION_STEP = 3

    def __init__(
        self,
        min_top_k: Optional[int] = None,
        max_top_k: Optional[int] = None,
        max_iterations: int = DEFAULT_MAX_ITERATIONS
    ):
        self.min_top_k = min_top_k or settings.RETRIEVAL_MIN_TOP_K
        self.max_top_k = max_top_k or settings.RETRIEVAL_MAX_TOP_K
        self.max_iterations = max_iterations

    @staticmethod
    def _deduplicate_passages(candidates: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
        """Remove exact ID duplicates and near-identical text passages (Jaccard >= 0.85)."""
        unique: List[Dict[str, Any]] = []
        seen_ids: Set[str] = set()
        seen_token_sets: List[Set[str]] = []
        removed = 0

        for cand in candidates:
            chunk = cand["chunk"]
            if chunk.id in seen_ids:
                removed += 1
                continue

            words = set(re.findall(r'\b\w+\b', (chunk.content or "").lower()))
            is_near_dup = False
            if len(words) >= 8:
                for prev_words in seen_token_sets:
                    union_len = len(words.union(prev_words))
                    if union_len > 0 and (len(words.intersection(prev_words)) / union_len) >= 0.85:
                        is_near_dup = True
                        break

            if is_near_dup:
                removed += 1
                continue

            seen_ids.add(chunk.id)
            if words:
                seen_token_sets.append(words)
            unique.append(cand)

        return unique, removed

    @staticmethod
    def _attach_neighbor_context(
        passages: List[Dict[str, Any]],
        corpus_chunks: List[DocumentChunk]
    ) -> None:
        """Attach lightweight parent/neighbor & same-slide sibling context for richer grounding."""
        if not passages or not corpus_chunks:
            return
        by_doc_idx: Dict[Tuple[str, int], DocumentChunk] = {
            (c.document_id, c.chunk_index): c for c in corpus_chunks
        }
        by_doc_slide: Dict[Tuple[str, int], List[DocumentChunk]] = {}
        for c in corpus_chunks:
            meta = getattr(c, "metadata_json", None)
            if isinstance(meta, dict) and meta.get("is_slide"):
                s_num = int(meta.get("slide_number") or c.page_number or 1)
                by_doc_slide.setdefault((c.document_id, s_num), []).append(c)

        for p in passages[:5]:
            chunk = p["chunk"]
            meta = getattr(chunk, "metadata_json", None)
            if isinstance(meta, dict) and meta.get("is_slide"):
                s_num = int(meta.get("slide_number") or chunk.page_number or 1)
                siblings = [
                    sc for sc in by_doc_slide.get((chunk.document_id, s_num), [])
                    if sc.id != chunk.id and sc.content
                ]
                if siblings:
                    p["neighbor_context"] = " | ".join(
                        " ".join(sc.content.split())[:140] for sc in siblings[:2]
                    )
                    continue

            next_chunk = by_doc_idx.get((chunk.document_id, chunk.chunk_index + 1))
            if next_chunk and next_chunk.content:
                p["neighbor_context"] = " ".join(next_chunk.content.split())[:220]

    @staticmethod
    def _aggregate_cross_slide_diversity(
        reranked: List[Dict[str, Any]],
        top_n: int,
    ) -> List[Dict[str, Any]]:
        """Promote cross-slide evidence diversity so multi-slide queries retrieve across slides."""
        if len(reranked) <= 1:
            return reranked[:top_n]
        selected: List[Dict[str, Any]] = []
        deferred: List[Dict[str, Any]] = []
        per_slide_count: Dict[Tuple[str, int], int] = {}

        for item in reranked:
            ch = item["chunk"]
            meta = getattr(ch, "metadata_json", None)
            if isinstance(meta, dict) and meta.get("is_slide"):
                key = (str(ch.document_id), int(meta.get("slide_number") or ch.page_number or 1))
                cnt = per_slide_count.get(key, 0)
                if cnt < 2:
                    selected.append(item)
                    per_slide_count[key] = cnt + 1
                else:
                    deferred.append(item)
            else:
                selected.append(item)

        merged = (selected + deferred)[:top_n]
        for idx, item in enumerate(merged, start=1):
            item["final_rank"] = idx
        return merged

    @staticmethod
    def _ensure_multi_doc_coverage(
        reranked: List[Dict[str, Any]],
        effective_doc_ids: Optional[List[str]],
        top_n: int,
    ) -> List[Dict[str, Any]]:
        """
        Keep pure neural ranking order while guaranteeing representation from each
        explicitly selected document when it has a relevant candidate (prevents English
        chunks from starving Hinglish/multilingual chunks under English MS-MARCO reranking).
        """
        if not effective_doc_ids or len(effective_doc_ids) <= 1 or not reranked:
            return reranked[:top_n]

        top_slice = list(reranked[:top_n])
        present_docs = {str(p["chunk"].document_id) for p in top_slice if p.get("chunk")}
        missing_docs = [str(did) for did in effective_doc_ids if str(did) not in present_docs]
        if not missing_docs:
            return top_slice

        for did in missing_docs:
            best_for_doc = next(
                (
                    item for item in reranked[top_n:]
                    if str(item["chunk"].document_id) == did
                    and (
                        item.get("term_coverage", 0.0) > 0
                        or item.get("dense_score", 0.0) >= 0.45
                        or item.get("neural_logit", -99.0) >= -9.0
                    )
                ),
                None,
            )
            if best_for_doc is None:
                continue
            # Replace the lowest-ranked duplicate-doc entry from the tail of top_slice
            doc_counts: Dict[str, int] = {}
            for item in top_slice:
                k = str(item["chunk"].document_id)
                doc_counts[k] = doc_counts.get(k, 0) + 1
            for replace_idx in range(len(top_slice) - 1, -1, -1):
                rep_doc = str(top_slice[replace_idx]["chunk"].document_id)
                if doc_counts.get(rep_doc, 0) > 1:
                    top_slice[replace_idx] = best_for_doc
                    doc_counts[rep_doc] -= 1
                    break

        for idx, item in enumerate(top_slice, start=1):
            item["final_rank"] = idx
        return top_slice

    def retrieve_adaptive(
        self,
        query: str,
        corpus_chunks: List[DocumentChunk],
        force_strategy: Optional[str] = None,
        db: Optional[Any] = None,
        user_id: Optional[str] = None,
        document_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        file_types: Optional[List[str]] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        has_selected_docs: bool = False,
        has_session_doc: bool = False,
        extra_candidates: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        if not corpus_chunks and not (db and user_id):
            return {
                "passages": [],
                "sufficiency": {
                    "sufficient": False,
                    "confidence_score": 0.0,
                    "reason": "Corpus contains 0 chunks.",
                    "candidate_count": 0
                },
                "strategy": force_strategy or "hybrid",
                "iterations_executed": 0,
                "expanded": False,
                "total_unique_chunks_evaluated": 0,
                "expansion_history": [],
                "diagnostics": {
                    "rewritten_query": query,
                    "sub_queries": [],
                    "deduplicated_count": 0,
                    "unique_documents_hit": 0,
                    "multi_query_used": False
                }
            }

        effective_doc_ids = document_ids or ([document_id] if document_id and document_id != "all" else None)
        analysis = query_analyzer.analyze(
            query,
            has_selected_docs=bool(has_selected_docs or effective_doc_ids),
            has_session_doc=bool(has_session_doc or effective_doc_ids),
            conversation_history=conversation_history,
        )
        strategy = force_strategy or analysis["strategy"]
        complexity = analysis.get("complexity", "simple")
        strategy_reason = analysis.get("reason", "")
        rewritten_query = analysis.get("rewritten_query") or query
        sub_queries = analysis.get("sub_queries") or []
        total_filtered_irrelevant = 0

        base_k = analysis["recommended_top_k"]
        if effective_doc_ids and len(effective_doc_ids) > 1:
            base_k = max(base_k, min(self.max_top_k, len(effective_doc_ids) * 3))
        initial_k = max(self.min_top_k, min(base_k, self.max_top_k))

        current_k = initial_k
        iteration = 0
        expanded = False
        expansion_history = []
        seen_chunk_ids: Set[str] = set()
        total_dedup_removed = 0
        total_rerank_ms = 0
        last_rerank_meta: Dict[str, Any] = {}

        final_passages: List[Dict[str, Any]] = []
        sufficiency_result: Dict[str, Any] = {
            "sufficient": False,
            "confidence_score": 0.0,
            "reason": "Retrieval not initiated"
        }

        queries_to_run = [rewritten_query] + [sq for sq in sub_queries if sq.lower() != rewritten_query.lower()]
        multi_query_used = len(queries_to_run) > 1

        # Consult Slide Knowledge Graph when DB & PPTX chunks exist
        graph_related_slides: List[int] = []
        if db and user_id and any(
            isinstance(getattr(c, "metadata_json", None), dict) and c.metadata_json.get("is_slide")
            for c in corpus_chunks
        ):
            try:
                from app.services.slide_graph_service import slide_graph_service
                graph_related_slides = slide_graph_service.get_query_related_slides(
                    db=db,
                    user_id=user_id,
                    document_ids=effective_doc_ids,
                    query=rewritten_query,
                )
            except Exception as e:
                logger.debug(f"Slide graph lookup skipped cleanly: {e}")

        target_slide_nums = set(analysis.get("target_slide_numbers") or [])
        slide_expansion_used = bool(graph_related_slides or target_slide_nums)

        while iteration < self.max_iterations:
            iteration += 1
            iter_start = time.perf_counter()

            pool_size = max(current_k * 2, 10)
            if corpus_chunks:
                pool_size = min(len(corpus_chunks), pool_size)

            combined_candidates: List[Dict[str, Any]] = []
            for q_variant in queries_to_run:
                batch = hybrid_retriever.retrieve(
                    query=q_variant,
                    chunks=corpus_chunks,
                    top_k=pool_size,
                    strategy=strategy,
                    db=db,
                    user_id=user_id,
                    document_id=document_id,
                    document_ids=effective_doc_ids,
                    file_types=file_types,
                )
                combined_candidates.extend(batch)
            # Append KG/table extra candidates AFTER hybrid search so real dense_score/bm25 metadata win deduplication
            if extra_candidates:
                combined_candidates.extend(extra_candidates)

            if (analysis.get("is_summary") or analysis.get("is_comparison") or analysis.get("is_cross_slide")) and corpus_chunks:
                existing_cids = {c["chunk"].id for c in combined_candidates}
                if effective_doc_ids and len(effective_doc_ids) > 1:
                    # Ensure at least top chunk per selected document is considered
                    per_doc_seen = set()
                    for ec in sorted(corpus_chunks, key=lambda c: getattr(c, "chunk_index", 0)):
                        if ec.document_id not in per_doc_seen and ec.id not in existing_cids:
                            combined_candidates.append({
                                "chunk": ec,
                                "score": 0.78,
                                "rank": 1,
                                "strategy": "multi_doc_intro"
                            })
                            existing_cids.add(ec.id)
                        per_doc_seen.add(ec.document_id)
                else:
                    early_chunks = sorted(corpus_chunks, key=lambda c: getattr(c, "chunk_index", 0))[:4]
                    for ec in early_chunks:
                        if ec.id not in existing_cids:
                            combined_candidates.append({
                                "chunk": ec,
                                "score": 0.80,
                                "rank": 1,
                                "strategy": "structural_intro"
                            })
                            existing_cids.add(ec.id)

            # Inject explicitly targeted slides or Slide Knowledge Graph linked slides
            if (target_slide_nums or graph_related_slides) and corpus_chunks:
                existing_cids = {c["chunk"].id for c in combined_candidates}
                priority_slides = target_slide_nums.union(set(graph_related_slides[:5]))
                for ec in corpus_chunks:
                    meta = getattr(ec, "metadata_json", None)
                    if isinstance(meta, dict) and meta.get("is_slide"):
                        s_num = int(meta.get("slide_number") or ec.page_number or 1)
                        if s_num in priority_slides and ec.id not in existing_cids:
                            combined_candidates.append({
                                "chunk": ec,
                                "score": 0.86 if s_num in target_slide_nums else 0.74,
                                "rank": 1,
                                "strategy": "slide_graph_expansion",
                            })
                            existing_cids.add(ec.id)

            unique_candidates, dedup_removed = self._deduplicate_passages(combined_candidates)
            total_dedup_removed += dedup_removed
            for cand in unique_candidates:
                seen_chunk_ids.add(cand["chunk"].id)

            rerank_pool = current_k + 4 if (analysis.get("is_cross_slide") or analysis.get("is_comparison")) else current_k
            reranked = reranker.rerank(
                query=rewritten_query,
                candidates=unique_candidates,
                top_n=rerank_pool,
                query_analysis=analysis,
                filter_irrelevant=not analysis.get("is_summary", False),
            )
            last_rerank_meta = dict(getattr(reranker, "last_rerank_meta", {}) or {})
            total_rerank_ms += int(last_rerank_meta.get("rerank_latency_ms", 0) or 0)
            total_filtered_irrelevant = max(0, min(len(unique_candidates), rerank_pool) - len(reranked))
            if analysis.get("is_cross_slide") or analysis.get("is_comparison"):
                reranked = self._aggregate_cross_slide_diversity(reranked, top_n=rerank_pool)
            reranked = self._ensure_multi_doc_coverage(reranked, effective_doc_ids, top_n=current_k)

            whole_doc_compare = bool(
                (analysis.get("is_comparison") or analysis.get("is_cross_slide"))
                and len(re.findall(r'\b[a-zA-Z0-9_\-]+\b', rewritten_query.lower())) <= 6
                and bool(re.search(r'\b(documents?|docs?|files?|pdfs?|slides?|both|them|these|those|all)\b', rewritten_query.lower()))
                and not analysis.get("sub_queries")
            )
            is_summary = bool(analysis.get("is_summary", False) or whole_doc_compare)
            sufficiency = evidence_evaluator.evaluate(rewritten_query, reranked, is_summary=is_summary)
            final_passages = reranked
            sufficiency_result = sufficiency

            iter_duration_ms = int((time.perf_counter() - iter_start) * 1000)

            expansion_history.append({
                "iteration": iteration,
                "depth_k": current_k,
                "retrieved_count": len(reranked),
                "confidence_score": sufficiency.get("confidence_score", 0.0),
                "top_score": sufficiency.get("top_score", 0.0),
                "sufficient": sufficiency.get("sufficient", False),
                "duration_ms": iter_duration_ms
            })

            if sufficiency.get("sufficient"):
                break

            # Avoid redundant retrieval iterations when the previous pool already evaluated the entire scoped corpus
            if current_k >= self.max_top_k or current_k >= len(corpus_chunks) or pool_size >= len(corpus_chunks):
                break

            expanded = True
            current_k = min(self.max_top_k, current_k + self.EXPANSION_STEP)

        self._attach_neighbor_context(final_passages, corpus_chunks)
        unique_docs_hit = len({p["chunk"].document_id for p in final_passages if p.get("chunk")})
        top_rerank_score = round(max((p.get("rerank_score", 0.0) for p in final_passages), default=0.0), 4)
        avg_term_coverage = round(
            sum(p.get("term_coverage", 0.0) for p in final_passages) / len(final_passages), 3
        ) if final_passages else 0.0

        logger.info(
            f"Adaptive retrieval concluded: query='{query[:35]}...' | complexity={complexity} | "
            f"iterations={iteration} | expanded={expanded} | final_k={current_k} | "
            f"passages={len(final_passages)} | filtered={total_filtered_irrelevant} | "
            f"sufficient={sufficiency_result.get('sufficient')}"
        )

        return {
            "passages": final_passages,
            "sufficiency": sufficiency_result,
            "strategy": strategy,
            "iterations_executed": iteration,
            "expanded": expanded,
            "total_unique_chunks_evaluated": len(seen_chunk_ids),
            "expansion_history": expansion_history,
            "diagnostics": {
                "complexity": complexity,
                "strategy_reason": strategy_reason,
                "rewritten_query": rewritten_query,
                "sub_queries": sub_queries,
                "deduplicated_count": total_dedup_removed,
                "filtered_irrelevant_count": total_filtered_irrelevant,
                "top_rerank_score": top_rerank_score,
                "avg_term_coverage": avg_term_coverage,
                "unique_documents_hit": unique_docs_hit,
                "multi_query_used": multi_query_used,
                "slide_expansion_used": slide_expansion_used,
                "graph_related_slides": graph_related_slides,
                "target_slide_numbers": sorted(target_slide_nums),
                "reranker_used": last_rerank_meta.get("reranker_used", "heuristic_fallback"),
                "reranker_model": last_rerank_meta.get("model", settings.RERANKER_MODEL),
                "reranker_fallback_used": bool(last_rerank_meta.get("fallback_used", False)),
                "reranker_fallback_reason": last_rerank_meta.get("fallback_reason"),
                "rerank_batch_count": int(last_rerank_meta.get("batch_count", 0) or 0),
                "rerank_latency_ms": total_rerank_ms,
            }
        }


adaptive_retriever = AdaptiveRetriever()

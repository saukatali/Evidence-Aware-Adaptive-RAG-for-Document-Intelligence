import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models.document_chunk import DocumentChunk
from app.rag.adaptive_retriever import adaptive_retriever
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.query_analyzer import query_analyzer
from app.services.knowledge_graph_service import knowledge_graph_service
from app.services.table_intelligence_service import table_intelligence_service


class MultiHopSelfReflectiveRetriever:
    """
    Phase 3 Bounded Multi-Hop & Self-Reflective RAG Controller.

    Guarantees:
    - Hard-capped loop bounds (`MAX_HOPS = 3`, `MAX_REFLECTION_PASSES = 2`) — never loops indefinitely.
    - Decomposes complex/comparative/multi-document/multilingual questions into ordered subqueries.
    - Combines hybrid retrieval (pgvector + BM25 + RRF), Knowledge Graph 1-2 hop expansion
      (strictly scoped to authorized `document_ids`), and structured Table Cell evidence.
    - Evaluates per-hop evidence coverage and flags explicit `missingEvidenceGaps` before generation.
    """

    MAX_HOPS = 3
    MAX_REFLECTION_PASSES = 2

    STOPWORDS: Set[str] = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "been", "have", "has", "had", "not", "but", "what", "which", "when", "where",
        "who", "how", "why", "will", "can", "could", "should", "would", "into", "about",
        "their", "there", "these", "those", "also", "such", "more", "most", "other",
        "some", "than", "then", "them", "they", "its", "over", "under", "between",
        "compare", "contrast", "difference", "differences", "versus", "explain", "tell",
        "give", "show", "find", "list", "both", "all", "document", "documents", "doc",
        "docs", "file", "pdf", "docx", "pptx", "xlsx", "sheet", "page", "slide",
        "aur", "kya", "hai", "hain", "ka", "ki", "ke", "me", "mein", "se", "ko", "batao",
        "karo", "dono", "beech", "antar", "और", "क्या", "है", "हैं", "का", "की", "के",
        "में", "से", "को", "बताओ", "तुलना", "अंतर", "दोनों", "बीच",
    }

    SPLIT_PATTERN = re.compile(
        r"\b(?:and\s+also|as\s+well\s+as|in\s+addition\s+to|versus|vs\.?|compared\s+(?:to|with)|"
        r"then\s+explain|then\s+compare|aur\s+phir|तथा|और)\b|[?;]",
        re.IGNORECASE,
    )

    @classmethod
    def _extract_key_terms(cls, text: str) -> List[str]:
        tokens = re.findall(r"[\w\u0900-\u097F\-]{2,}", (text or "").lower(), flags=re.UNICODE)
        return list(dict.fromkeys(t for t in tokens if t not in cls.STOPWORDS))

    @classmethod
    def decompose_query(
        cls,
        query: str,
        analysis: Dict[str, Any],
        document_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Decompose complex/comparative/multi-hop queries into 1..MAX_HOPS structured hops."""
        rewritten = (analysis.get("rewritten_query") or query or "").strip()
        existing_subs = [s.strip() for s in (analysis.get("sub_queries") or []) if s.strip()]

        raw_parts: List[str] = []
        if existing_subs:
            raw_parts.extend(existing_subs)

        if len(raw_parts) < 2:
            # Handle multi-clause connectors including Hinglish/Hindi
            clean_base = re.sub(
                r"^(?:compare|contrast|explain|summarize|describe)\s+(?:between\s+)?",
                "",
                rewritten,
                flags=re.IGNORECASE,
            ).strip(" ?!.,;")
            parts = [
                p.strip(" ?!.,;")
                for p in cls.SPLIT_PATTERN.split(clean_base)
                if len(p.strip(" ?!.,;")) >= 5
            ]
            if len(parts) >= 2:
                raw_parts = parts
            elif " and " in clean_base.lower() and (
                analysis.get("is_comparison") or len(clean_base.split()) >= 7
            ):
                and_parts = [
                    p.strip(" ?!.,;")
                    for p in re.split(r"\s+and\s+", clean_base, maxsplit=2, flags=re.IGNORECASE)
                    if len(p.strip(" ?!.,;")) >= 4
                ]
                if len(and_parts) >= 2:
                    raw_parts = and_parts

        # Deduplicate while preserving order; fallback to single hop if simple query
        unique_parts: List[str] = []
        seen: Set[str] = set()
        for rp in raw_parts:
            low = rp.lower()
            if low not in seen:
                seen.add(low)
                unique_parts.append(rp)

        if len(unique_parts) < 2:
            # For multi-doc queries without explicit clauses, still record a single unified hop
            return [{
                "hopIndex": 1,
                "subQuery": rewritten or query,
                "reason": (
                    "Cross-document unified inquiry"
                    if (document_ids and len(document_ids) > 1)
                    else "Primary evidence retrieval"
                ),
                "keyTerms": cls._extract_key_terms(rewritten or query)[:8],
            }]

        hops: List[Dict[str, Any]] = []
        for idx, part in enumerate(unique_parts[: cls.MAX_HOPS], start=1):
            hops.append({
                "hopIndex": idx,
                "subQuery": part,
                "reason": (
                    "Comparative / multi-hop subquery"
                    if analysis.get("is_comparison")
                    else "Decomposed evidence hop"
                ),
                "keyTerms": cls._extract_key_terms(part)[:6],
            })
        return hops

    @classmethod
    def _evaluate_hop_coverage(
        cls,
        hop: Dict[str, Any],
        hop_passages: List[Dict[str, Any]],
        doc_title_map: Dict[str, str],
    ) -> Tuple[str, List[str], List[str], float]:
        """Return (status, matched_terms, missing_terms, top_score) for one hop."""
        key_terms = hop.get("keyTerms") or []
        if not hop_passages:
            return "missing", [], key_terms, 0.0

        combined_text = " ".join((p["chunk"].content or "").lower() for p in hop_passages[:4])
        top_score = max(float(p.get("score", 0.0)) for p in hop_passages)

        if not key_terms:
            return "satisfied", [], [], top_score

        matched = [t for t in key_terms if t in combined_text]
        missing = [t for t in key_terms if t not in combined_text]
        cov = len(matched) / len(key_terms)
        if cov >= 0.65 or (cov >= 0.5 and top_score >= 0.02):
            return "satisfied", matched, missing, top_score
        if cov >= 0.25 or top_score >= 0.015:
            return "partial", matched, missing, top_score
        return "missing", matched, missing, top_score

    def execute(
        self,
        db: Session,
        user_id: str,
        query: str,
        corpus_chunks: List[DocumentChunk],
        analysis: Dict[str, Any],
        document_ids: Optional[List[str]] = None,
        file_types: Optional[List[str]] = None,
        force_strategy: Optional[str] = None,
        doc_title_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Run bounded Multi-Hop + Knowledge Graph + Table + Self-Reflective evidence collection.
        Returns extra candidate chunks, multi-hop trace, gap alerts, and table evidence.
        """
        t0 = time.perf_counter()
        doc_title_map = doc_title_map or {}
        clean_doc_ids = [str(d) for d in (document_ids or []) if d and d != "all"]
        chunk_by_id = {str(c.id): c for c in corpus_chunks}

        hops = self.decompose_query(query, analysis, document_ids=clean_doc_ids)
        is_multi_hop = len(hops) > 1 or bool(clean_doc_ids and len(clean_doc_ids) > 1)

        hop_traces: List[Dict[str, Any]] = []
        merged_candidates: Dict[str, Dict[str, Any]] = {}
        missing_gaps: List[Dict[str, Any]] = []
        graph_chunks_added = 0
        reflection_passes = 0

        # 1. Knowledge Graph 1-2 hop relationship lookup (strictly tenant & doc-scoped)
        kg_context = knowledge_graph_service.get_related_context(
            db=db,
            user_id=user_id,
            query=analysis.get("rewritten_query") or query,
            document_ids=clean_doc_ids or None,
            max_hops=2,
            max_chunks=6,
        )
        for cid in kg_context.get("relatedChunkIds") or []:
            ch = chunk_by_id.get(str(cid))
            if ch and str(ch.id) not in merged_candidates:
                merged_candidates[str(ch.id)] = {
                    "chunk": ch,
                    "score": 0.72,
                    "rank": 2,
                    "strategy": "knowledge_graph",
                    "hopIndex": 1,
                    "sourceVia": "knowledge_graph",
                }
                graph_chunks_added += 1

        # 2. Structured Table & Cell Evidence lookup (PDF, DOCX, PPTX, XLSX, XLS)
        table_evidence = table_intelligence_service.retrieve_table_evidence(
            db=db,
            user_id=user_id,
            query=analysis.get("rewritten_query") or query,
            document_ids=clean_doc_ids or None,
            doc_title_map=doc_title_map,
            max_tables=3,
        )
        for te in table_evidence:
            tcid = te.get("chunkId")
            if tcid and tcid in chunk_by_id and tcid not in merged_candidates:
                merged_candidates[tcid] = {
                    "chunk": chunk_by_id[tcid],
                    "score": 0.78,
                    "rank": 1,
                    "strategy": "table_index",
                    "hopIndex": 1,
                    "sourceVia": "table_index",
                }

        # 3. Execute initial hop-by-hop hybrid retrieval
        for hop in hops:
            sub_q = hop["subQuery"]
            hop_idx = hop["hopIndex"]
            per_hop_k = min(len(corpus_chunks), 6 if is_multi_hop else 4) if corpus_chunks else 0
            hop_hits = (
                hybrid_retriever.retrieve(
                    query=sub_q,
                    chunks=corpus_chunks,
                    top_k=max(1, per_hop_k),
                    strategy=force_strategy or analysis.get("strategy") or "hybrid",
                    db=db,
                    user_id=user_id,
                    document_id=clean_doc_ids[0] if len(clean_doc_ids) == 1 else None,
                    document_ids=clean_doc_ids or None,
                    file_types=file_types,
                )
                if per_hop_k > 0
                else []
            )

            for hit in hop_hits:
                ch = hit["chunk"]
                cid = str(ch.id)
                if cid not in merged_candidates or float(hit.get("score", 0.0)) > float(merged_candidates[cid].get("score", 0.0)):
                    merged_candidates[cid] = {
                        **hit,
                        "hopIndex": hop_idx,
                        "subQuery": sub_q,
                        "sourceVia": "hybrid",
                    }

            status, matched, missing, top_score = self._evaluate_hop_coverage(hop, hop_hits, doc_title_map)
            docs_hit = sorted({
                doc_title_map.get(str(h["chunk"].document_id), str(h["chunk"].document_id))
                for h in hop_hits
            })
            trace_entry = {
                "hopIndex": hop_idx,
                "subQuery": sub_q,
                "reason": hop["reason"],
                "status": status,
                "chunksFound": len(hop_hits),
                "docsHit": docs_hit,
                "topScore": round(top_score, 4),
                "matchedTerms": matched[:6],
                "missingTerms": missing[:6],
                "sourceVia": ["hybrid"] + (["knowledge_graph"] if graph_chunks_added > 0 and hop_idx == 1 else []),
                "passagesPreview": [
                    {
                        "chunkId": str(h["chunk"].id),
                        "documentId": str(h["chunk"].document_id),
                        "documentName": doc_title_map.get(str(h["chunk"].document_id), "Document"),
                        "pageNumber": h["chunk"].page_number,
                        "snippet": " ".join((h["chunk"].content or "").split())[:180],
                    }
                    for h in hop_hits[:2]
                ],
            }
            hop_traces.append(trace_entry)

            if status in ("missing", "partial") and missing:
                missing_gaps.append({
                    "hopIndex": hop_idx,
                    "subQuery": sub_q,
                    "missingTerms": missing[:6],
                    "coveredDocs": docs_hit,
                    "gapReason": (
                        "No passages retrieved for this subquery."
                        if status == "missing"
                        else f"Missing supporting terms: {', '.join(missing[:4])}"
                    ),
                })

        # 4. Bounded Self-Reflective Targeted Follow-Up Retrieval ONLY for missing/partial hops
        stop_reason = "all_hops_satisfied" if not missing_gaps else "no_additional_evidence"
        while missing_gaps and reflection_passes < self.MAX_REFLECTION_PASSES and corpus_chunks:
            reflection_passes += 1
            remaining_gaps: List[Dict[str, Any]] = []
            made_progress = False

            for gap in missing_gaps:
                missing_terms = gap.get("missingTerms") or []
                targeted_query = " ".join(missing_terms) or gap["subQuery"]

                # Targeted KG expansion on missing terms
                sub_kg = knowledge_graph_service.get_related_context(
                    db=db,
                    user_id=user_id,
                    query=targeted_query,
                    document_ids=clean_doc_ids or None,
                    max_hops=2,
                    max_chunks=4,
                )
                extra_hits: List[Dict[str, Any]] = []
                for cid in sub_kg.get("relatedChunkIds") or []:
                    ch = chunk_by_id.get(str(cid))
                    if ch:
                        hit = {
                            "chunk": ch,
                            "score": 0.68,
                            "rank": 2,
                            "strategy": "self_reflect_kg",
                            "hopIndex": gap["hopIndex"],
                            "sourceVia": "knowledge_graph",
                        }
                        extra_hits.append(hit)
                        if str(ch.id) not in merged_candidates:
                            merged_candidates[str(ch.id)] = hit
                            graph_chunks_added += 1
                            made_progress = True

                # Broader targeted hybrid search with expanded depth
                broader_k = min(len(corpus_chunks), 8 + reflection_passes * 3)
                sub_hits = hybrid_retriever.retrieve(
                    query=targeted_query,
                    chunks=corpus_chunks,
                    top_k=max(1, broader_k),
                    strategy="hybrid",
                    db=db,
                    user_id=user_id,
                    document_ids=clean_doc_ids or None,
                    file_types=file_types,
                )
                for h in sub_hits:
                    cid = str(h["chunk"].id)
                    extra_hits.append(h)
                    if cid not in merged_candidates:
                        merged_candidates[cid] = {
                            **h,
                            "hopIndex": gap["hopIndex"],
                            "subQuery": targeted_query,
                            "sourceVia": "self_reflect_hybrid",
                        }
                        made_progress = True

                # Re-evaluate coverage for this hop after targeted reflection
                hop_obj = next((hp for hp in hops if hp["hopIndex"] == gap["hopIndex"]), {"keyTerms": missing_terms})
                new_status, new_matched, new_missing, new_top = self._evaluate_hop_coverage(
                    hop_obj, extra_hits, doc_title_map
                )
                # Update trace entry with reflection outcome
                for tr in hop_traces:
                    if tr["hopIndex"] == gap["hopIndex"]:
                        tr["reflected"] = True
                        tr["reflectionQuery"] = targeted_query
                        if new_status == "satisfied" or len(new_missing) < len(gap["missingTerms"]):
                            tr["status"] = new_status
                            tr["matchedTerms"] = new_matched[:6]
                            tr["missingTerms"] = new_missing[:6]
                            tr["topScore"] = round(max(tr["topScore"], new_top), 4)
                        break

                if new_status != "satisfied" and new_missing:
                    remaining_gaps.append({
                        **gap,
                        "missingTerms": new_missing[:6],
                        "gapReason": f"Still missing evidence for: {', '.join(new_missing[:4])} after {reflection_passes} reflection pass(es).",
                    })

            missing_gaps = remaining_gaps
            if not missing_gaps:
                stop_reason = "gaps_resolved_by_reflection"
                break
            if not made_progress:
                stop_reason = "no_new_candidates_found"
                break
        else:
            if missing_gaps and reflection_passes >= self.MAX_REFLECTION_PASSES:
                stop_reason = "max_reflection_passes_reached"

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        logger.debug(
            f"Multi-hop controller finished in {elapsed_ms}ms: hops={len(hops)}, "
            f"reflection={reflection_passes}, kg_added={graph_chunks_added}, "
            f"table_hits={len(table_evidence)}, gaps={len(missing_gaps)}, stop={stop_reason}"
        )

        return {
            "isMultiHop": is_multi_hop,
            "extraCandidates": list(merged_candidates.values()),
            "multiHopTrace": hop_traces,
            "missingEvidenceGaps": missing_gaps,
            "tableEvidence": table_evidence,
            "graphContext": kg_context,
            "reasoningDiagnostics": {
                "isMultiHop": is_multi_hop,
                "totalHops": len(hops),
                "maxHops": self.MAX_HOPS,
                "reflectionPasses": reflection_passes,
                "maxReflectionPasses": self.MAX_REFLECTION_PASSES,
                "graphChunksAdded": graph_chunks_added,
                "tableMatchesCount": len(table_evidence),
                "gapCount": len(missing_gaps),
                "stopReason": stop_reason,
                "controllerLatencyMs": elapsed_ms,
            },
        }


multi_hop_retriever = MultiHopSelfReflectiveRetriever()


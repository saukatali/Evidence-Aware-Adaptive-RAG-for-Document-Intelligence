import math
import re
import time
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.core.logging import logger
from app.rag.neural_models import CachedOnnxCrossEncoder


class LexicalSemanticCoverageReranker:
    """
    Heuristic Composite Evidence Reranker (retained as deterministic fallback
    and lexical-coverage/structural metadata annotator).
    """

    STOPWORDS = {
        "a", "an", "the", "and", "or", "in", "on", "at", "to", "for", "with",
        "is", "are", "was", "were", "be", "been", "by", "of", "it", "its", "that", "this",
        "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
        "during", "about", "into", "from", "between", "among", "through",
        "does", "did", "do", "have", "has", "had", "can", "could", "should", "would",
        "document", "documents", "doc", "file", "pdf", "docx", "mentioned", "stated",
        "explain", "tell", "give", "please", "compare", "contrast", "difference", "differences",
        "simple", "terms", "brief", "briefly", "detail", "detailed", "details", "easy",
        "clearly", "short", "plain", "language", "words", "define", "describe", "help",
        "understand", "mean", "meaning", "list", "show", "provide", "want", "know",
        "slide", "slides", "page", "pages", "sheet", "sheets", "table", "chart",
        "diagram", "notes", "speaker", "shown", "listed", "covered", "discussed",
        "included", "presented",
    }

    MIN_RELEVANCE_CUTOFF = 0.16

    def __init__(self):
        self.last_rerank_meta: Dict[str, Any] = {
            "reranker_used": "heuristic_fallback",
            "model": "lexical_semantic_coverage",
            "fallback_used": True,
            "fallback_reason": "Heuristic reranker invoked directly.",
            "batch_count": 0,
            "pairs_scored": 0,
            "rerank_latency_ms": 0,
        }

    def annotate_candidates(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        query_analysis: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Compute term coverage, structural bonuses, and heuristic baseline score without dropping items."""
        if not candidates:
            return []

        target_slides = set((query_analysis or {}).get("target_slide_numbers") or [])
        req_el_type = (query_analysis or {}).get("requested_element_type")
        target_slide_strs = {str(s) for s in target_slides}
        query_terms = list(dict.fromkeys(
            t for t in re.findall(r'\b[a-zA-Z0-9_\-]+\b', query.lower())
            if t not in self.STOPWORDS and t not in target_slide_strs and len(t) >= 2
        ))

        annotated = []
        for cand in candidates:
            chunk = cand["chunk"]
            content = (chunk.content or "").lower()
            content_tokens = set(re.findall(r'\b[a-zA-Z0-9_\-]+\b', content))

            matched_terms = [
                t for t in query_terms
                if t in content_tokens or (len(t) >= 4 and t in content)
            ]
            missing_terms = [t for t in query_terms if t not in matched_terms]
            coverage_score = (len(matched_terms) / len(query_terms)) if query_terms else 1.0

            clean_query = query.lower().strip()
            phrase_bonus = 0.2 if (len(clean_query) > 10 and clean_query in content) else 0.0

            base_score = max(0.0, float(cand.get("score", 0.0)))
            dense_score = float(
                cand.get("dense_score", base_score if cand.get("strategy") in ("dense", "dense_pgvector") else 0.0)
            )
            if cand.get("strategy") == "hybrid_rrf":
                normalized_base = min(1.0, base_score * 35.0)
            else:
                normalized_base = min(1.0, base_score)

            meta = getattr(chunk, "metadata_json", {}) or {}
            table_bonus = 0.15 if (isinstance(meta, dict) and meta.get("is_table") and matched_terms) else 0.0

            slide_bonus = 0.0
            if isinstance(meta, dict) and meta.get("is_slide"):
                s_num = meta.get("slide_number")
                s_title = (meta.get("slide_title") or "").lower()
                el_type = meta.get("element_type")
                if target_slides and s_num in target_slides:
                    slide_bonus += 0.28
                if s_title and query_terms:
                    title_tokens = set(re.findall(r'\b[a-zA-Z0-9_\-]+\b', s_title))
                    title_hits = sum(1 for t in query_terms if t in title_tokens or (len(t) >= 4 and t in s_title))
                    if title_hits:
                        slide_bonus += min(0.14, 0.07 * title_hits)
                if req_el_type and el_type == req_el_type and (matched_terms or (target_slides and s_num in target_slides)):
                    slide_bonus += 0.12

            if query_terms and coverage_score == 0.0:
                target_tiebreak = 0.06 if (target_slides and isinstance(meta, dict) and meta.get("slide_number") in target_slides) else 0.0
                semantic_credit = (0.36 * dense_score) if dense_score >= 0.72 else (0.08 * normalized_base)
                heuristic_score = semantic_credit + target_tiebreak
            else:
                heuristic_score = (
                    0.50 * coverage_score +
                    0.30 * normalized_base +
                    phrase_bonus +
                    table_bonus +
                    slide_bonus
                )
            heuristic_score = max(0.0, min(1.0, float(heuristic_score)))

            annotated.append({
                **cand,
                "rerank_score": round(heuristic_score, 4),
                "heuristic_score": round(heuristic_score, 4),
                "dense_score": round(dense_score, 4),
                "matched_query_terms": matched_terms,
                "missing_query_terms": missing_terms,
                "term_coverage": round(coverage_score, 3),
                "reranker_used": "heuristic_fallback",
            })

        return annotated

    def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_n: int = 5,
        query_analysis: Optional[Dict[str, Any]] = None,
        filter_irrelevant: bool = True,
    ) -> List[Dict[str, Any]]:
        t0 = time.perf_counter()
        if not candidates:
            return []

        reranked = self.annotate_candidates(query, candidates, query_analysis=query_analysis)
        reranked.sort(key=lambda x: x["rerank_score"], reverse=True)

        if filter_irrelevant and len(reranked) > 1 and reranked[0]["rerank_score"] >= self.MIN_RELEVANCE_CUTOFF:
            kept = [item for item in reranked if item["rerank_score"] >= self.MIN_RELEVANCE_CUTOFF]
            top_reranked = (kept or reranked[:1])[:top_n]
        else:
            top_reranked = reranked[:top_n]

        for idx, item in enumerate(top_reranked, start=1):
            item["final_rank"] = idx

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        self.last_rerank_meta = {
            "reranker_used": "heuristic_fallback",
            "model": "lexical_semantic_coverage",
            "fallback_used": True,
            "fallback_reason": "Heuristic reranker executed.",
            "batch_count": 0,
            "pairs_scored": len(candidates),
            "rerank_latency_ms": elapsed_ms,
        }

        logger.debug(
            f"Heuristic reranked {len(candidates)} candidates down to {len(top_reranked)} "
            f"(top rerank score: {top_reranked[0]['rerank_score'] if top_reranked else 0.0})"
        )
        return top_reranked


class NeuralCrossEncoderReranker:
    """
    Neural Cross-Encoder Reranker backed by ONNX Runtime + HuggingFace `tokenizers`
    (`cross-encoder/ms-marco-MiniLM-L-6-v2` by default).

    - Batches (query, chunk.content) sequence pairs for fast CPU inference.
    - Caches the ONNX session and tokenizer across requests (no repeated init).
    - Preserves all document IDs, page numbers, slide numbers, and chunk metadata.
    - Retains LexicalSemanticCoverageReranker as a resilient fallback when the model
      is disabled, unavailable, out of memory, or fails at runtime.
    """

    # MS-MARCO MiniLM-L-6-v2 logits typically range from ~-11 (irrelevant) to ~+10 (exact match).
    # Linear calibration maps [-10.5, +5.5] -> [0.0, 1.0] for downstream sufficiency scoring.
    LOGIT_FLOOR = -10.5
    LOGIT_SPAN = 16.0
    MIN_NEURAL_LOGIT_CUTOFF = -8.5

    def __init__(
        self,
        cross_encoder: Optional[CachedOnnxCrossEncoder] = None,
        fallback_reranker: Optional[LexicalSemanticCoverageReranker] = None,
    ):
        self.model_name = settings.RERANKER_MODEL
        self.fallback = fallback_reranker or LexicalSemanticCoverageReranker()
        self._cross_encoder = cross_encoder or CachedOnnxCrossEncoder(
            model_name=settings.RERANKER_MODEL,
            model_dir=getattr(settings, "RERANKER_MODEL_DIR", "storage/models/ms-marco-MiniLM-L-6-v2"),
            onnx_filename=getattr(settings, "RERANKER_ONNX_FILE", "model.onnx"),
            max_length=getattr(settings, "RERANKER_MAX_LENGTH", 512),
            batch_size=getattr(settings, "RERANKER_BATCH_SIZE", 16),
            enabled=getattr(settings, "RERANKER_ENABLED", True),
            allow_download=getattr(settings, "RERANKER_ALLOW_DOWNLOAD", False),
            hf_repo_url=f"https://huggingface.co/{settings.RERANKER_MODEL}/resolve/main",
            hf_onnx_subpath=f"onnx/{getattr(settings, 'RERANKER_ONNX_FILE', 'model.onnx')}",
        )
        self.last_rerank_meta: Dict[str, Any] = {
            "reranker_used": "uninitialized",
            "model": self.model_name,
            "fallback_used": False,
            "fallback_reason": None,
            "batch_count": 0,
            "pairs_scored": 0,
            "rerank_latency_ms": 0,
        }

    @classmethod
    def _calibrate_logit(cls, logit: float) -> float:
        return round(max(0.0, min(1.0, (logit - cls.LOGIT_FLOOR) / cls.LOGIT_SPAN)), 4)

    @staticmethod
    def _sigmoid(logit: float) -> float:
        if logit >= 0:
            z = math.exp(-min(logit, 50.0))
            return 1.0 / (1.0 + z)
        z = math.exp(max(logit, -50.0))
        return z / (1.0 + z)

    def get_status(self) -> Dict[str, Any]:
        """Expose runtime availability without triggering unnecessary inference."""
        available = self._cross_encoder.is_available()
        return {
            "enabled": bool(getattr(settings, "RERANKER_ENABLED", True)),
            "available": available,
            "model": self.model_name,
            "backend": "onnxruntime" if available else "heuristic_fallback",
            "batch_size": self._cross_encoder.batch_size,
            "error": None if available else self._cross_encoder.load_error,
        }

    def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_n: int = 5,
        query_analysis: Optional[Dict[str, Any]] = None,
        filter_irrelevant: bool = True,
    ) -> List[Dict[str, Any]]:
        t0 = time.perf_counter()
        if not candidates:
            self.last_rerank_meta = {
                "reranker_used": "none",
                "model": self.model_name,
                "fallback_used": False,
                "fallback_reason": None,
                "batch_count": 0,
                "pairs_scored": 0,
                "rerank_latency_ms": 0,
            }
            return []

        annotated = self.fallback.annotate_candidates(query, candidates, query_analysis=query_analysis)
        pairs = [(query, (item["chunk"].content or "")[:2000]) for item in annotated]

        logits_arr, batch_count, err = self._cross_encoder.predict_batch(pairs)
        if err is not None or logits_arr is None or len(logits_arr) != len(annotated):
            reason = err or "Neural reranker returned mismatched batch length."
            logger.warning(f"Falling back to heuristic reranker: {reason}")
            fb_results = self.fallback.rerank(
                query=query,
                candidates=candidates,
                top_n=top_n,
                query_analysis=query_analysis,
                filter_irrelevant=filter_irrelevant,
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            self.last_rerank_meta = {
                "reranker_used": "heuristic_fallback",
                "model": "lexical_semantic_coverage",
                "fallback_used": True,
                "fallback_reason": reason,
                "batch_count": 0,
                "pairs_scored": len(candidates),
                "rerank_latency_ms": elapsed_ms,
            }
            return fb_results

        for item, row in zip(annotated, logits_arr):
            raw_logit = float(row[0] if hasattr(row, "__len__") else row)
            item["neural_logit"] = round(raw_logit, 4)
            item["neural_score"] = round(self._sigmoid(raw_logit), 4)
            item["rerank_score"] = self._calibrate_logit(raw_logit)
            item["reranker_used"] = "neural_cross_encoder"

        # Sort strictly by neural Cross-Encoder relevance score (logit descending)
        annotated.sort(key=lambda x: x["neural_logit"], reverse=True)

        # Prune clearly irrelevant tail chunks when top candidate is meaningfully relevant
        if filter_irrelevant and len(annotated) > 1 and annotated[0]["neural_logit"] >= self.MIN_NEURAL_LOGIT_CUTOFF:
            kept = [item for item in annotated if item["neural_logit"] >= self.MIN_NEURAL_LOGIT_CUTOFF]
            top_reranked = (kept or annotated[:1])[:top_n]
        else:
            top_reranked = annotated[:top_n]

        for idx, item in enumerate(top_reranked, start=1):
            item["final_rank"] = idx

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        self.last_rerank_meta = {
            "reranker_used": "neural_cross_encoder",
            "model": self.model_name,
            "fallback_used": False,
            "fallback_reason": None,
            "batch_count": batch_count,
            "pairs_scored": len(pairs),
            "rerank_latency_ms": elapsed_ms,
        }

        logger.debug(
            f"Neural Cross-Encoder ({self.model_name}) reranked {len(candidates)} -> {len(top_reranked)} "
            f"in {elapsed_ms}ms ({batch_count} batch(es), top_logit={top_reranked[0]['neural_logit'] if top_reranked else 0.0:+.2f})"
        )
        return top_reranked


# Primary neural reranker instance with heuristic fallback retained
heuristic_reranker = LexicalSemanticCoverageReranker()
reranker = NeuralCrossEncoderReranker(fallback_reranker=heuristic_reranker)
CrossEncoderReranker = NeuralCrossEncoderReranker

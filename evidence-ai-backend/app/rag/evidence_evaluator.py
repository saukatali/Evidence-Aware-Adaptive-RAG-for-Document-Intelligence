from typing import List, Dict, Any
from app.core.config import settings
from app.core.logging import logger


class EvidenceSufficiencyEvaluator:
    """
    Evaluates whether the retrieved passages contain sufficient, relevant evidence
    to formulate a verifiable answer.
    Guarantees evidence-based abstention when confidence is below acceptable thresholds.
    """

    # Minimum rerank confidence required to permit answer generation
    MIN_CONFIDENCE_THRESHOLD = 0.28

    def evaluate(
        self,
        query: str,
        reranked_candidates: List[Dict[str, Any]],
        is_summary: bool = False
    ) -> Dict[str, Any]:
        if not reranked_candidates:
            logger.info(f"Sufficiency check failed: No passages retrieved for query: '{query}'")
            return {
                "sufficient": False,
                "confidence_score": 0.0,
                "top_score": 0.0,
                "reason": "No relevant document passages were retrieved for this query.",
                "candidate_count": 0
            }

        top_cand = reranked_candidates[0]
        top_score = top_cand.get("rerank_score", 0.0)
        coverage = top_cand.get("term_coverage", 0.0)
        dense_score = float(top_cand.get("dense_score", 0.0))
        matched_terms = top_cand.get("matched_query_terms")
        missing_terms = top_cand.get("missing_query_terms") or []
        total_terms = (len(matched_terms) + len(missing_terms)) if matched_terms is not None else 0

        # For true document-level summary / overview inquiries:
        # Passages from the document are inherently sufficient to describe the document.
        if is_summary:
            confidence = max(0.60, top_score)
            logger.debug(f"Document summary query '{query[:35]}...' marked SUFFICIENT with confidence {confidence:.2f}")
            return {
                "sufficient": True,
                "confidence_score": round(confidence, 4),
                "top_score": top_score,
                "reason": "Document summary / overview inquiry: representative passages successfully retrieved.",
                "candidate_count": len(reranked_candidates)
            }

        # Zero or near-zero query term coverage indicates vocabulary detachment
        # (only allow through if dense semantic similarity is genuinely strong, e.g., paraphrase/cross-lingual).
        if coverage < 0.15 and len(query.split()) >= 3 and dense_score < 0.72:
            logger.info(
                f"Sufficiency check rejected due to low term coverage ({coverage:.2f}, dense={dense_score:.2f}, top_score={top_score:.2f}): Query='{query}'"
            )
            return {
                "sufficient": False,
                "confidence_score": round(min(0.15, top_score), 4),
                "top_score": top_score,
                "reason": "Retrieved passages do not contain key entities or terminology referenced in the query.",
                "candidate_count": len(reranked_candidates)
            }

        # Guard against single accidental word overlap (e.g. "velocity" matching "Big Data Velocity"
        # when asking "orbital velocity of Jupiter"). Require broader coverage across multi-term queries
        # unless dense similarity confirms strong semantic alignment.
        if total_terms >= 2 and coverage < 0.45 and dense_score < 0.76:
            union_matched = set()
            for cand in reranked_candidates[:3]:
                union_matched.update(cand.get("matched_query_terms") or [])
            agg_coverage = len(union_matched) / total_terms if total_terms else coverage
            if agg_coverage < 0.55:
                logger.info(
                    f"Sufficiency check rejected: partial accidental overlap only "
                    f"(top_cov={coverage:.2f}, agg_cov={agg_coverage:.2f}, dense={dense_score:.2f}): Query='{query}'"
                )
                return {
                    "sufficient": False,
                    "confidence_score": round(min(0.24, top_score * 0.5), 4),
                    "top_score": top_score,
                    "reason": (
                        f"Only partial keyword overlap ({len(union_matched)}/{total_terms} key terms) "
                        f"was found in the retrieved passages."
                    ),
                    "candidate_count": len(reranked_candidates)
                }

        # Calculate composite evidence sufficiency confidence
        confidence = round(0.7 * top_score + 0.3 * coverage, 4)

        if confidence < self.MIN_CONFIDENCE_THRESHOLD:
            logger.info(f"Sufficiency check rejected (Confidence: {confidence:.3f} < {self.MIN_CONFIDENCE_THRESHOLD}): Query='{query}'")
            return {
                "sufficient": False,
                "confidence_score": confidence,
                "top_score": top_score,
                "reason": (
                    f"Insufficient evidence: Top retrieved passage confidence ({confidence:.2f}) "
                    f"is below the verification threshold ({self.MIN_CONFIDENCE_THRESHOLD})."
                ),
                "candidate_count": len(reranked_candidates)
            }

        logger.debug(f"Evidence evaluated as SUFFICIENT (Confidence: {confidence:.3f}, Top Score: {top_score:.3f})")
        return {
            "sufficient": True,
            "confidence_score": confidence,
            "top_score": top_score,
            "reason": "Retrieved passages contain adequate evidence to support a grounded answer.",
            "candidate_count": len(reranked_candidates)
        }


evidence_evaluator = EvidenceSufficiencyEvaluator()

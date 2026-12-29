import re
import time
from typing import List, Dict, Any, Tuple, Optional

import numpy as np

from app.core.config import settings
from app.core.logging import logger
from app.rag.neural_models import CachedOnnxCrossEncoder


STATUS_TO_CANONICAL_ENUM = {
    "Supported": "SUPPORTED",
    "Partially Supported": "PARTIALLY_SUPPORTED",
    "Unsupported": "UNSUPPORTED",
    "Conflicting": "CONTRADICTED",
}


class ClaimVerifier:
    """
    Claim-level evidence extraction, neural NLI verification, answer correction,
    and citation provenance mapping engine.

    Primary verifier: local cached ONNX NLI Cross-Encoder (`Xenova/nli-deberta-v3-xsmall`)
    running zero-LLM batched inference yielding calibrated [contradiction, entailment, neutral]
    probabilities. Retains deterministic heuristic entailment as an explicit fallback whenever
    the NLI model is unavailable or errors — never silently skipping verification.
    """

    NEGATION_WORDS = {"not", "never", "no", "cannot", "neither", "nor", "fails", "without", "eliminated"}

    CONTENT_STOPWORDS = {
        "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "with",
        "is", "are", "was", "were", "be", "been", "being", "by", "of", "it", "its",
        "that", "this", "these", "those", "as", "from", "into", "about", "through",
        "during", "between", "among", "which", "who", "whom", "whose", "where", "when",
        "why", "how", "can", "could", "will", "would", "should", "may", "might", "also",
        "have", "has", "had", "do", "does", "did", "both", "such", "than", "then", "very",
    }

    SUBJECTIVE_PATTERNS = (
        r'^(?:i\s+think|i\s+believe|i\s+feel|in\s+my\s+opinion|personally|hopefully|probably|arguably)\b',
        r'\b(?:looks\s+great|sounds\s+good|great\s+question|happy\s+to\s+help|feel\s+free\s+to|let\s+me\s+know)\b',
    )

    def __init__(self, nli_encoder: Optional[CachedOnnxCrossEncoder] = None):
        self.model_name = getattr(settings, "CLAIM_VERIFIER_MODEL", "Xenova/nli-deberta-v3-xsmall")
        self._nli_encoder = nli_encoder or CachedOnnxCrossEncoder(
            model_name=self.model_name,
            model_dir=getattr(settings, "CLAIM_VERIFIER_MODEL_DIR", "storage/models/nli-deberta-v3-xsmall"),
            onnx_filename=getattr(settings, "CLAIM_VERIFIER_ONNX_FILE", "model_quantized.onnx"),
            max_length=getattr(settings, "CLAIM_VERIFIER_MAX_LENGTH", 384),
            batch_size=getattr(settings, "CLAIM_VERIFIER_BATCH_SIZE", 12),
            enabled=getattr(settings, "CLAIM_VERIFIER_NEURAL_ENABLED", True),
            allow_download=getattr(settings, "CLAIM_VERIFIER_ALLOW_DOWNLOAD", False),
            hf_repo_url=f"https://huggingface.co/{self.model_name}/resolve/main",
            hf_onnx_subpath=f"onnx/{getattr(settings, 'CLAIM_VERIFIER_ONNX_FILE', 'model_quantized.onnx')}",
        )
        self.last_verification_meta: Dict[str, Any] = {
            "verification_method": "uninitialized",
            "model": self.model_name,
            "fallback_used": False,
            "fallback_reason": None,
            "verification_latency_ms": 0,
            "batch_count": 0,
            "total_claims": 0,
            "supported_count": 0,
            "partially_supported_count": 0,
            "unsupported_count": 0,
            "contradicted_count": 0,
            "corrected": False,
            "removed_claims_count": 0,
        }

    def get_status(self) -> Dict[str, Any]:
        available = self._nli_encoder.is_available()
        return {
            "enabled": bool(getattr(settings, "CLAIM_VERIFIER_NEURAL_ENABLED", True)),
            "available": available,
            "model": self.model_name,
            "backend": "onnxruntime_nli" if available else "heuristic_fallback",
            "batch_size": self._nli_encoder.batch_size,
            "error": None if available else self._nli_encoder.load_error,
        }

    @classmethod
    def _content_tokens(cls, text: str) -> set:
        return {
            tok for tok in re.findall(r'\b[a-zA-Z0-9_\-]+\b', (text or "").lower())
            if tok not in cls.CONTENT_STOPWORDS and len(tok) >= 2
        }

    @staticmethod
    def _softmax(logits: np.ndarray) -> np.ndarray:
        shifted = logits - np.max(logits)
        exps = np.exp(shifted)
        denom = np.sum(exps)
        return exps / denom if denom > 0 else exps

    def _map_nli_probs(self, raw_logits: np.ndarray) -> Dict[str, float]:
        probs = self._softmax(np.asarray(raw_logits, dtype=np.float32))
        id2label = self._nli_encoder.id2label or {0: "contradiction", 1: "entailment", 2: "neutral"}
        out = {"contradiction": 0.0, "entailment": 0.0, "neutral": 0.0}
        for idx, p in enumerate(probs):
            lbl = id2label.get(idx, "")
            if "contra" in lbl:
                out["contradiction"] = float(p)
            elif "entail" in lbl:
                out["entailment"] = float(p)
            elif "neutral" in lbl:
                out["neutral"] = float(p)
        return out

    def _select_candidate_passages(
        self,
        claim_text: str,
        evidence_passages: List[Dict[str, Any]],
        max_candidates: int = 3,
    ) -> List[Dict[str, Any]]:
        """Pre-select the most relevant retrieved passages for a claim to keep NLI batching fast."""
        metas = [self._extract_passage_metadata(p, idx) for idx, p in enumerate(evidence_passages)]
        if len(metas) <= max_candidates:
            return metas

        claim_tokens = self._content_tokens(claim_text)
        scored = []
        for meta in metas:
            p_tokens = self._content_tokens(meta["passage"])
            if claim_tokens and p_tokens:
                overlap = len(claim_tokens.intersection(p_tokens))
                cov = overlap / len(claim_tokens)
                jac = overlap / len(claim_tokens.union(p_tokens))
                score = 0.65 * cov + 0.35 * jac
            else:
                score = 0.0
            scored.append((score, meta))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [m for _, m in scored[:max_candidates]]

    @classmethod
    def _focus_premise_window(cls, passage: str, claim_text: str, max_chars: int = 900) -> str:
        """
        Keep the most relevant sentences from long passages within NLI token budgets
        so facts near the end of a long chunk are never silently truncated out.
        """
        text = (passage or "").strip()
        if len(text) <= max_chars:
            return text
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', text) if s.strip()]
        if len(sentences) <= 1:
            return text[:max_chars]

        c_tokens = cls._content_tokens(claim_text)
        c_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', claim_text.lower()))
        scored = []
        for idx, s in enumerate(sentences):
            s_tokens = cls._content_tokens(s)
            overlap = len(c_tokens.intersection(s_tokens)) if c_tokens else 0
            s_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', s.lower()))
            num_bonus = 3.0 if (c_nums and c_nums.intersection(s_nums)) else 0.0
            scored.append((overlap + num_bonus, idx, s))
        scored.sort(key=lambda x: x[0], reverse=True)

        chosen_indices = set()
        budget = 0
        for _, idx, s in scored:
            for nb in (idx, idx - 1, idx + 1):
                if 0 <= nb < len(sentences) and nb not in chosen_indices:
                    cand_len = len(sentences[nb]) + 1
                    if budget + cand_len <= max_chars:
                        chosen_indices.add(nb)
                        budget += cand_len
            if budget >= max_chars * 0.85:
                break
        if not chosen_indices:
            return text[:max_chars]
        return " ".join(sentences[i] for i in sorted(chosen_indices))

    def verify_claims(
        self,
        answer_text: str,
        evidence_passages: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], float]:
        t0 = time.perf_counter()
        extracted_claims = self._extract_claims_with_refs(answer_text)

        if not evidence_passages:
            verified = [
                {
                    "id": f"claim-{idx+1}",
                    "text": item["text"],
                    "status": "Unsupported",
                    "verificationStatus": "UNSUPPORTED",
                    "evidence_id": None,
                    "chunk_ids": [],
                    "citation_ref": None,
                    "citationRefs": [],
                    "document_id": None,
                    "source_document": "Unknown Document",
                    "page_number": None,
                    "page_or_sheet": "N/A",
                    "original_passage": "",
                    "supportingEvidence": None,
                    "confidence": 0.0,
                    "similarity_score": 0.0,
                    "nliScores": None,
                    "verificationMethod": "no_evidence",
                    "explanation": "No evidence passages available to substantiate this claim.",
                }
                for idx, item in enumerate(extracted_claims)
            ]
            self._record_meta(verified, "no_evidence", False, None, 0, int((time.perf_counter() - t0) * 1000))
            return verified, 0.0

        if not extracted_claims:
            self._record_meta([], "no_factual_claims", False, None, 0, int((time.perf_counter() - t0) * 1000))
            return [], 100.0

        # Prepare candidate passages per claim (supports explicit [n] refs & multi-doc passages)
        claim_candidates: List[Tuple[Dict[str, Any], List[Dict[str, Any]], bool]] = []
        nli_pairs: List[Tuple[str, str]] = []
        pair_slices: List[Tuple[int, int]] = []

        for item in extracted_claims:
            claim_text = item["text"]
            explicit_refs = item["citationRefs"]
            if explicit_refs:
                matched = []
                for ref in explicit_refs:
                    ref_idx = int(ref[1:-1]) - 1
                    if 0 <= ref_idx < len(evidence_passages):
                        matched.append(self._extract_passage_metadata(evidence_passages[ref_idx], ref_idx))
                if not matched:
                    claim_candidates.append((item, [], True))
                    pair_slices.append((len(nli_pairs), len(nli_pairs)))
                    continue
                cands = matched
            else:
                cands = self._select_candidate_passages(claim_text, evidence_passages, max_candidates=3)

            claim_candidates.append((item, cands, False))
            start_i = len(nli_pairs)
            for meta in cands:
                # NLI pair order: (premise, hypothesis) with focused window for long chunks
                focused_premise = self._focus_premise_window(meta["passage"], claim_text, max_chars=900)
                nli_pairs.append((focused_premise, claim_text))
            # For multi-citation claims, also score the combined premise across all cited passages
            if len(cands) > 1 and explicit_refs:
                combined_premise = "\n".join(
                    self._focus_premise_window(m["passage"], claim_text, max_chars=450) for m in cands
                )
                nli_pairs.append((combined_premise, claim_text))
            pair_slices.append((start_i, len(nli_pairs)))

        # Single batched ONNX NLI inference across all claim-evidence pairs
        nli_logits, batch_count, nli_err = (
            self._nli_encoder.predict_batch(nli_pairs) if nli_pairs else (None, 0, None)
        )
        use_neural = bool(nli_err is None and nli_logits is not None and len(nli_logits) == len(nli_pairs))
        fallback_reason = None if use_neural else (nli_err or "Neural NLI returned invalid output size.")
        if not use_neural:
            logger.warning(f"Claim verifier falling back to heuristic entailment: {fallback_reason}")

        method_used = "neural_nli" if use_neural else "heuristic_fallback"
        verified_claims: List[Dict[str, Any]] = []
        supported_weight = 0.0

        for idx, ((item, cands, missing_explicit_ref), (s_i, e_i)) in enumerate(zip(claim_candidates, pair_slices)):
            claim_text = item["text"]
            explicit_refs = item["citationRefs"]

            if missing_explicit_ref or not cands:
                verified_claims.append({
                    "id": f"claim-{idx+1}",
                    "text": claim_text,
                    "status": "Unsupported",
                    "verificationStatus": "UNSUPPORTED",
                    "evidence_id": None,
                    "chunk_ids": [],
                    "citation_ref": None,
                    "citationRefs": [],
                    "document_id": None,
                    "source_document": "Unknown Document",
                    "page_number": None,
                    "page_or_sheet": "N/A",
                    "original_passage": "",
                    "supportingEvidence": None,
                    "confidence": 0.0,
                    "similarity_score": 0.0,
                    "nliScores": None,
                    "verificationMethod": method_used,
                    "explanation": (
                        f"Referenced citation(s) ({', '.join(explicit_refs)}) do not exist in retrieved evidence passages."
                        if missing_explicit_ref
                        else "No matching retrieved evidence passage found for this claim."
                    ),
                })
                continue

            if use_neural:
                best_result = self._evaluate_claim_neural(
                    claim_text=claim_text,
                    candidates=cands,
                    slice_logits=nli_logits[s_i:e_i],
                    explicit_multi_ref=len(cands) > 1 and bool(explicit_refs),
                )
            else:
                best_result = self._evaluate_claim_heuristic(
                    claim_text=claim_text,
                    candidates=cands,
                    is_multi_ref=len(cands) > 1 and bool(explicit_refs),
                )

            status = best_result["status"]
            ver_enum = STATUS_TO_CANONICAL_ENUM.get(status, "UNSUPPORTED")
            if status == "Supported":
                supported_weight += 1.0
            elif status == "Partially Supported":
                supported_weight += 0.5

            primary_meta = best_result["meta"]
            is_unsupported = status == "Unsupported"

            if is_unsupported:
                ev_id = None
                chunk_ids: List[str] = []
                cit_ref = None
                cit_refs: List[str] = []
                supporting_ev = None
            else:
                used_metas = best_result.get("used_metas") or [primary_meta]
                ev_id = primary_meta["chunk_id"]
                chunk_ids = list(dict.fromkeys(m["chunk_id"] for m in used_metas if m.get("chunk_id")))
                cit_refs = list(dict.fromkeys(m["citation_ref"] for m in used_metas if m.get("citation_ref")))
                cit_ref = cit_refs[0] if cit_refs else None
                supporting_ev = {
                    "documentId": primary_meta["document_id"],
                    "documentName": primary_meta["source_doc"],
                    "pageNumber": primary_meta["page_number"],
                    "pageOrSheet": primary_meta["page_or_sheet"],
                    "chunkId": primary_meta["chunk_id"],
                    "snippet": primary_meta["passage"][:320],
                }

            verified_claims.append({
                "id": f"claim-{idx+1}",
                "text": claim_text,
                "status": status,
                "verificationStatus": ver_enum,
                "evidence_id": ev_id,
                "chunk_ids": chunk_ids,
                "citation_ref": cit_ref,
                "citationRefs": cit_refs,
                "document_id": None if is_unsupported else primary_meta["document_id"],
                "source_document": "Unknown Document" if is_unsupported else primary_meta["source_doc"],
                "page_number": None if is_unsupported else primary_meta["page_number"],
                "page_or_sheet": "N/A" if is_unsupported else primary_meta["page_or_sheet"],
                "original_passage": "" if is_unsupported else primary_meta["passage"],
                "supportingEvidence": supporting_ev,
                "confidence": round(best_result["confidence"], 3),
                "similarity_score": round(primary_meta["similarity_score"], 3),
                "nliScores": best_result.get("nli_scores"),
                "verificationMethod": method_used,
                "explanation": best_result["explanation"],
            })

        faithfulness = round((supported_weight / len(extracted_claims)) * 100.0, 1) if extracted_claims else 100.0
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        self._record_meta(
            verified_claims,
            method_used,
            not use_neural,
            fallback_reason,
            batch_count,
            elapsed_ms,
        )
        logger.info(
            f"Verified {len(verified_claims)} claims via {method_used} in {elapsed_ms}ms "
            f"(faithfulness={faithfulness}%)"
        )
        return verified_claims, faithfulness

    def _record_meta(
        self,
        claims: List[Dict[str, Any]],
        method: str,
        fallback_used: bool,
        fallback_reason: Optional[str],
        batch_count: int,
        elapsed_ms: int,
    ) -> None:
        self.last_verification_meta = {
            "verification_method": method,
            "model": self.model_name if method == "neural_nli" else "heuristic_entailment",
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
            "verification_latency_ms": elapsed_ms,
            "batch_count": batch_count,
            "total_claims": len(claims),
            "supported_count": sum(1 for c in claims if c.get("status") == "Supported"),
            "partially_supported_count": sum(1 for c in claims if c.get("status") == "Partially Supported"),
            "unsupported_count": sum(1 for c in claims if c.get("status") == "Unsupported"),
            "contradicted_count": sum(1 for c in claims if c.get("status") == "Conflicting"),
            "corrected": False,
            "removed_claims_count": 0,
        }

    def _evaluate_claim_neural(
        self,
        claim_text: str,
        candidates: List[Dict[str, Any]],
        slice_logits: np.ndarray,
        explicit_multi_ref: bool = False,
    ) -> Dict[str, Any]:
        claim_tokens = self._content_tokens(claim_text)
        claim_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', claim_text.lower()))
        claim_neg = any(w in claim_text.lower().split() for w in self.NEGATION_WORDS)

        eval_pairs = list(zip(candidates, slice_logits[:len(candidates)]))
        if explicit_multi_ref and len(slice_logits) > len(candidates):
            combined_meta = {
                **candidates[0],
                "passage": "\n".join(m["passage"] for m in candidates),
            }
            eval_pairs.append((combined_meta, slice_logits[len(candidates)]))

        scored_entries = []
        for meta, raw_logits in eval_pairs:
            probs = self._map_nli_probs(raw_logits)
            p_ent = probs["entailment"]
            p_con = probs["contradiction"]
            p_neu = probs["neutral"]

            p_tokens = self._content_tokens(meta["passage"])
            shared_tokens = claim_tokens.intersection(p_tokens)
            cov = (len(shared_tokens) / len(claim_tokens)) if claim_tokens else 0.0
            union_len = len(claim_tokens.union(p_tokens))
            jac = (len(shared_tokens) / union_len) if union_len else 0.0
            p_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', meta["passage"].lower()))
            missing_nums = claim_nums - p_nums
            p_neg = any(w in meta["passage"].lower().split() for w in self.NEGATION_WORDS)

            # Determine per-passage NLI verdict with strict anti-keyword-spam and anti-topic-mismatch guards.
            on_topic = len(shared_tokens) >= 2 or cov >= 0.28 or jac >= 0.14
            if on_topic and ((p_con >= 0.62 and p_con > p_ent) or (claim_neg != p_neg and jac > 0.25 and p_con >= 0.30)):
                status = "Conflicting"
                rank_score = 2.0 + p_con
                conf = max(0.62, p_con)
                explanation = (
                    f"Retrieved passage contradicts this claim "
                    f"(contradiction={p_con:.2f}, entailment={p_ent:.2f})."
                )
            elif p_ent >= 0.60 and p_ent > p_con and p_ent > p_neu:
                if missing_nums:
                    status = "Partially Supported"
                    rank_score = 1.5 + p_ent
                    conf = max(0.55, min(0.80, p_ent))
                    explanation = (
                        f"General premise is entailed, but numerical value(s) "
                        f"({', '.join(sorted(missing_nums))}) are not stated in this passage."
                    )
                else:
                    status = "Supported"
                    rank_score = 3.0 + p_ent
                    conf = p_ent
                    explanation = (
                        f"Directly supported by source evidence via neural NLI "
                        f"(entailment={p_ent:.2f}, neutral={p_neu:.2f})."
                    )
            elif (on_topic and (p_ent >= 0.30 or (cov >= 0.45 and p_con < 0.75))) or (
                len(shared_tokens) >= 1 and p_ent >= 0.28 and p_con < 0.25
            ) or (missing_nums and on_topic and cov >= 0.35):
                status = "Partially Supported"
                rank_score = 1.0 + max(p_ent, cov)
                conf = max(0.45, min(0.75, 0.5 * p_ent + 0.5 * cov))
                if missing_nums:
                    explanation = (
                        f"Claim references numerical value(s) ({', '.join(sorted(missing_nums))}) "
                        f"not explicitly corroborated in source passage."
                    )
                else:
                    explanation = (
                        f"Some terms align with the evidence, but part of the claim lacks direct entailment "
                        f"(entailment={p_ent:.2f}, neutral={p_neu:.2f})."
                    )
            else:
                status = "Unsupported"
                rank_score = p_ent * 0.5 + cov * 0.2
                conf = max(0.05, min(0.35, 1.0 - max(p_neu, p_con)))
                explanation = (
                    f"No sufficient supporting evidence found in retrieved passages "
                    f"(entailment={p_ent:.2f}, neutral={p_neu:.2f}, overlap={cov:.2f})."
                )

            scored_entries.append({
                "status": status,
                "rank_score": rank_score,
                "confidence": conf,
                "explanation": explanation,
                "meta": meta,
                "used_metas": [meta],
                "nli_scores": {
                    "entailment": round(p_ent, 3),
                    "neutral": round(p_neu, 3),
                    "contradiction": round(p_con, 3),
                },
            })

        # Prioritize direct support over partial/unsupported; keep genuine contradictions flagged!
        def _pick_key(entry: Dict[str, Any]) -> Tuple[int, float]:
            st = entry["status"]
            if st == "Supported":
                return (4, entry["rank_score"])
            if st == "Conflicting":
                return (3, entry["rank_score"])
            if st == "Partially Supported":
                return (2, entry["rank_score"])
            return (1, entry["rank_score"])

        best = max(scored_entries, key=_pick_key)
        # Preserve all explicitly cited passages in cited order when substantiated
        if explicit_multi_ref and best["status"] in ("Supported", "Partially Supported"):
            best["used_metas"] = list(candidates)
            best["meta"] = candidates[0]
        elif len(candidates) > 1 and best["status"] in ("Supported", "Partially Supported"):
            best["used_metas"] = [
                e["meta"] for e in scored_entries[:len(candidates)] if e["status"] in ("Supported", "Partially Supported")
            ] or [best["meta"]]
        return best

    def _evaluate_claim_heuristic(
        self,
        claim_text: str,
        candidates: List[Dict[str, Any]],
        is_multi_ref: bool = False,
    ) -> Dict[str, Any]:
        claim_words = set(re.findall(r'\b\w+\b', claim_text.lower()))
        best_meta = candidates[0]
        best_jaccard = -1.0
        combined_words = set()

        for meta in candidates:
            p_words = set(re.findall(r'\b\w+\b', meta["passage"].lower()))
            combined_words.update(p_words)
            if claim_words:
                union_len = len(claim_words.union(p_words))
                jac = len(claim_words.intersection(p_words)) / union_len if union_len else 0.0
                if jac > best_jaccard:
                    best_jaccard = jac
                    best_meta = meta

        if is_multi_ref and claim_words:
            covered_ratio = len(claim_words.intersection(combined_words)) / len(claim_words)
            eval_score = max(0.0, best_jaccard, covered_ratio * 0.6)
            eval_text = "\n".join(m["passage"] for m in candidates)
            used_metas = candidates
        else:
            eval_score = max(0.0, best_jaccard)
            eval_text = best_meta["passage"]
            used_metas = [best_meta]

        status, conf, explanation = self._evaluate_entailment(claim_text, eval_text, eval_score)
        return {
            "status": status,
            "confidence": conf,
            "explanation": explanation,
            "meta": best_meta,
            "used_metas": used_metas,
            "nli_scores": None,
        }

    def correct_answer(
        self,
        answer_text: str,
        verified_claims: List[Dict[str, Any]],
        selected_doc_count: int = 0,
    ) -> Dict[str, Any]:
        """
        Remove unsupported claims, preserve supported facts, flag uncertainty transparently,
        and trigger abstention if the entire answer lacks supporting evidence.
        """
        if not verified_claims:
            return {
                "text": answer_text,
                "should_abstain": False,
                "corrected": False,
                "removed_claims_count": 0,
            }

        unsupported = [c for c in verified_claims if c.get("status") == "Unsupported"]
        contradicted = [c for c in verified_claims if c.get("status") == "Conflicting"]
        partial = [c for c in verified_claims if c.get("status") == "Partially Supported"]
        supported = [c for c in verified_claims if c.get("status") == "Supported"]

        # If every factual claim lacks supporting evidence (or is contradicted with 0 support), abstain!
        if not supported and not partial:
            if selected_doc_count == 1:
                abst_text = "I couldn't find sufficient supporting evidence in the selected document."
            elif selected_doc_count > 1:
                abst_text = "I couldn't find sufficient supporting evidence in the selected documents."
            else:
                abst_text = "I couldn't find sufficient supporting evidence in your uploaded documents."
            self.last_verification_meta["corrected"] = True
            self.last_verification_meta["removed_claims_count"] = len(unsupported) + len(contradicted)
            return {
                "text": abst_text,
                "should_abstain": True,
                "corrected": True,
                "removed_claims_count": len(unsupported) + len(contradicted),
            }

        if not unsupported and not contradicted:
            return {
                "text": answer_text,
                "should_abstain": False,
                "corrected": False,
                "removed_claims_count": 0,
            }

        # Remove purely Unsupported claim sentences while preserving readable Markdown structure
        corrected_text = answer_text
        removed_count = 0
        for claim in unsupported:
            target = claim["text"].strip()
            if not target:
                continue
            # Build forgiving regex matching optional inline markdown around the sentence
            pattern_str = r'(?:^|\n)[ \t]*(?:[\-\*•]|\d+\.)?[ \t]*[^\n]*' + re.escape(target[: min(45, len(target))]) + r'[^\n]*(?=\n|$)'
            # Prefer exact sentence removal when line contains multiple sentences
            exact_idx = corrected_text.find(target)
            if exact_idx >= 0:
                corrected_text = (corrected_text[:exact_idx] + corrected_text[exact_idx + len(target):])
                removed_count += 1
            elif len(target) >= 24:
                new_txt, subs = re.subn(pattern_str, "", corrected_text, count=1)
                if subs:
                    corrected_text = new_txt
                    removed_count += 1

        # Clean empty bullet markers and extra blank lines
        cleaned_lines = []
        for line in corrected_text.splitlines():
            s = line.strip()
            if s in ("-", "*", "•", "**", ":") or re.match(r'^[\-\*•]\s*\*\*[^*]+:\*\*\s*$', s):
                continue
            cleaned_lines.append(line.rstrip())
        corrected_text = re.sub(r'\n{3,}', '\n\n', "\n".join(cleaned_lines)).strip()

        notes = []
        if removed_count:
            notes.append(f"{removed_count} unsupported statement{'s were' if removed_count > 1 else ' was'} removed")
        if contradicted:
            notes.append(f"{len(contradicted)} statement{'s conflict' if len(contradicted) > 1 else ' conflicts'} with retrieved evidence")
        if partial:
            notes.append(f"{len(partial)} statement{'s are' if len(partial) > 1 else ' is'} partially supported")

        if notes and corrected_text:
            corrected_text += (
                "\n\n*Verification note: " + "; ".join(notes) +
                ". Open **Evidence Verification** below to inspect claim-level source evidence.*"
            )
        elif not corrected_text:
            return self.correct_answer("", [], selected_doc_count=selected_doc_count)

        self.last_verification_meta["corrected"] = bool(removed_count or contradicted)
        self.last_verification_meta["removed_claims_count"] = removed_count
        return {
            "text": corrected_text,
            "should_abstain": False,
            "corrected": bool(removed_count or contradicted),
            "removed_claims_count": removed_count,
        }

    def _split_complex_sentence(self, s_raw: str) -> List[str]:
        """Split compound factual sentences on semicolons or strong contrastive conjunctions."""
        # Split on semicolons first
        parts = [p.strip() for p in re.split(r'\s*;\s+', s_raw) if p.strip()]
        out: List[str] = []
        for part in parts:
            # Split independent contrastive clauses (e.g. "..., whereas Hadoop uses ...")
            subparts = re.split(r',\s+(?:whereas|while|however)\s+', part, flags=re.IGNORECASE)
            if len(subparts) > 1 and all(len(sp.split()) >= 4 for sp in subparts):
                out.extend(sp.strip(" ,;") for sp in subparts)
            else:
                out.append(part)
        return out

    def _extract_claims_with_refs(self, text: str) -> List[Dict[str, Any]]:
        """Extract atomic factual claims while preserving ordered inline [n] refs and skipping noise."""
        lines = [line.strip() for line in (text or "").split("\n") if line.strip()]
        extracted: List[Dict[str, Any]] = []

        ignore_starts = (
            "here is", "here are", "based on", "hello", "hi", "every statement",
            "synthesized via", "(synthesized", "gemini llm", "note:", "verification reason",
            "verification note:", "fallback notice:", "sources:", "references:",
            "i couldn't find", "i could not find",
        )
        ignore_keywords = [
            "verified and mapped to source citations",
            "grounded fallback engine",
            "gemini llm key not configured",
            "insufficient evidence",
            "abstains from speculation",
            "abstain from guessing",
        ]
        heading_labels = {
            "executive summary", "core thesis", "core thesis/finding", "core thesis/findings",
            "key verified takeaways", "key takeaways", "operational implications",
            "evidence supported", "source verification", "summary", "sources", "references",
            "main points", "key points", "technical summary", "overview",
        }

        for raw_line in lines:
            if re.match(r'^#{1,6}\s+', raw_line):
                continue
            line = re.sub(r'[*_#`]', '', raw_line).strip()
            if not line:
                continue
            if re.match(r'^\(\d+\)\s+', line) and not re.search(r'[.!?]', line):
                continue
            line_no_prefix = re.sub(r'^(?:\d+\.(?!\d)\s*|\-\s*|\*\s*|•\s*)', '', line).strip()
            if line_no_prefix.lower().rstrip(':').strip() in heading_labels:
                continue
            segmented = re.sub(r'([.!?](?:\s*\[\d+\])*)(?!\s*\[\d+\])(?:\s+|$)', r'\1\n', line_no_prefix)
            for s in segmented.split("\n"):
                s_raw = s.strip()
                if not s_raw:
                    continue
                for piece in self._split_complex_sentence(s_raw):
                    raw_refs = re.findall(r'\[\d+\]', piece)
                    citation_refs = list(dict.fromkeys(raw_refs))
                    s_clean = re.sub(r'\s*\[\d+\]', '', piece).strip()
                    s_clean = re.sub(r'\s+([.,;!?])', r'\1', s_clean).strip()
                    s_lower = s_clean.lower()
                    if s_lower.startswith(ignore_starts) or s_lower.rstrip(':').strip() in heading_labels:
                        continue
                    if any(kw in s_lower for kw in ignore_keywords):
                        continue
                    if any(re.search(pat, s_lower) for pat in self.SUBJECTIVE_PATTERNS):
                        continue
                    if s_clean.endswith(":") and not citation_refs:
                        continue
                    if len(s_clean.split()) >= 4 and len(s_clean) > 15:
                        extracted.append({
                            "text": s_clean,
                            "citationRefs": citation_refs,
                        })
                        if len(extracted) >= 12:
                            return extracted

        return extracted

    def _extract_atomic_claims(self, text: str) -> List[str]:
        return [item["text"] for item in self._extract_claims_with_refs(text)]

    @staticmethod
    def _extract_passage_metadata(p: Dict[str, Any], p_idx: int) -> Dict[str, Any]:
        """Extract normalized text and strictly truthful provenance metadata (never fabricates missing fields)."""
        chunk = p.get("chunk")
        content = chunk.content if chunk else p.get("passage", "")
        raw_chunk_id = chunk.id if (chunk and getattr(chunk, "id", None)) else (p.get("chunk_id") or p.get("id"))
        doc_obj = getattr(chunk, "document", None) if chunk else None
        raw_doc_id = (
            str(chunk.document_id) if (chunk and getattr(chunk, "document_id", None))
            else (str(p.get("document_id")) if p.get("document_id") else None)
        )
        meta = getattr(chunk, "metadata_json", None) if chunk else (p.get("metadata_json") or {})
        meta_dict = meta if isinstance(meta, dict) else {}

        doc_title = (
            getattr(doc_obj, "title", None)
            or p.get("documentName")
            or meta_dict.get("source_filename")
            or "Document"
        )
        sheet_name = meta_dict.get("sheet_name")
        is_slide = bool(meta_dict.get("is_slide"))
        raw_page = getattr(chunk, "page_number", None) if chunk else p.get("page")
        numeric_page = raw_page if isinstance(raw_page, int) and raw_page >= 1 else None

        if sheet_name:
            pos = f"Sheet: {sheet_name}"
        elif is_slide:
            s_num = meta_dict.get("slide_number") or numeric_page
            el_type = meta_dict.get("element_type")
            pos = f"Slide {s_num}" + (f" ({el_type})" if el_type else "") if s_num else "Slide (unnumbered)"
            numeric_page = s_num if isinstance(s_num, int) and s_num >= 1 else numeric_page
        elif numeric_page is not None:
            pos = f"Page {numeric_page}"
        else:
            pos = "Page N/A"

        sim = float(p.get("rerank_score") if p.get("rerank_score") is not None else (p.get("score") or 0.0))
        return {
            "passage": content or "",
            "chunk_id": str(raw_chunk_id) if raw_chunk_id else None,
            "citation_ref": f"[{p_idx+1}]",
            "document_id": raw_doc_id,
            "source_doc": doc_title,
            "page_number": numeric_page,
            "page_or_sheet": pos,
            "similarity_score": sim,
        }

    def _evaluate_entailment(
        self,
        claim: str,
        passage: str,
        jaccard_overlap: float
    ) -> Tuple[str, float, str]:
        """Deterministic heuristic entailment fallback (used only when NLI model is unavailable)."""
        claim_lower = claim.lower()
        passage_lower = passage.lower()

        claim_neg = any(w in claim_lower.split() for w in self.NEGATION_WORDS)
        passage_neg = any(w in passage_lower.split() for w in self.NEGATION_WORDS)

        if claim_neg != passage_neg and jaccard_overlap > 0.25:
            return (
                "Conflicting",
                0.85,
                "Claim contradicts the polarity or negation asserted in the source evidence passage."
            )

        claim_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', claim_lower))
        passage_nums = set(re.findall(r'\b\d+(?:\.\d+)?%?(?!\w)', passage_lower))
        if claim_nums and not claim_nums.issubset(passage_nums) and jaccard_overlap > 0.15:
            missing_nums = claim_nums - passage_nums
            return (
                "Partially Supported",
                0.60,
                f"Claim references numerical values ({', '.join(sorted(missing_nums))}) not explicitly corroborated in source passage."
            )

        if jaccard_overlap >= 0.22:
            conf = min(0.95, max(0.78, jaccard_overlap * 2.8))
            return (
                "Supported",
                conf,
                "Substantiated by premise overlap in source evidence (heuristic fallback)."
            )

        if jaccard_overlap >= 0.12:
            return (
                "Partially Supported",
                0.62,
                "Claim aligns in general concept but includes terms or extrapolations not strictly stated in evidence."
            )

        return (
            "Unsupported",
            0.25,
            "Factual premise is not stated in or substantiated by the retrieved evidence."
        )


claim_verifier = ClaimVerifier()

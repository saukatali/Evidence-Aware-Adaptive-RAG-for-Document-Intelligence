import difflib
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenException, ValidationException
from app.core.logging import logger
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_graph import KGEntity
from app.models.user import User
from app.rag.claim_verifier import claim_verifier
from app.services.table_intelligence_service import table_intelligence_service


class CrossDocIntelligenceService:
    """
    Phase 3 Cross-Document Intelligence:
    - Neural NLI contradiction detection across document claims (reusing cached DeBERTa NLI ONNX).
    - Common themes & unique topic extraction across selected documents.
    - Evidence-backed document version diff (added/removed/modified facts + table cell diffs).
    """

    STOPWORDS: Set[str] = {
        "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
        "been", "have", "has", "had", "not", "but", "what", "which", "when", "where",
        "will", "can", "could", "should", "would", "into", "about", "their", "there",
        "these", "those", "also", "such", "more", "most", "other", "some", "than",
        "then", "them", "they", "its", "over", "under", "between", "using", "used",
    }

    @classmethod
    def _split_factual_sentences(cls, chunks: List[DocumentChunk], max_sentences: int = 24) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        for ch in chunks:
            for s in re.split(r"(?<=[.!?])\s+|\n+", ch.content or ""):
                clean = " ".join(s.split()).strip()
                if len(clean) < 22 or len(clean) > 360:
                    continue
                if clean.startswith(("[Workbook:", "Headers:", "Summary Statistics:", "|---")):
                    continue
                norm = clean.lower()
                if norm in seen:
                    continue
                seen.add(norm)
                out.append({
                    "text": clean,
                    "pageNumber": ch.page_number,
                    "chunkId": str(ch.id),
                })
                if len(out) >= max_sentences:
                    return out
        return out

    @classmethod
    def _content_tokens(cls, text: str) -> Set[str]:
        return {
            t for t in re.findall(r"[a-zA-Z0-9_\u0900-\u097F\-]{3,}", (text or "").lower(), flags=re.UNICODE)
            if t not in cls.STOPWORDS
        }

    def detect_cross_doc_contradictions_nli(
        self,
        doc_sentence_groups: List[Dict[str, Any]],
        max_pairs: int = 18,
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Compare topically overlapping factual sentences across documents using the
        cached ONNX NLI Cross-Encoder (with deterministic heuristic fallback).
        """
        candidate_pairs: List[Tuple[Dict[str, Any], Dict[str, Any], str, str, Set[str], float]] = []

        for i in range(len(doc_sentence_groups)):
            ga = doc_sentence_groups[i]
            for j in range(i + 1, len(doc_sentence_groups)):
                gb = doc_sentence_groups[j]
                for sa in ga["sentences"][:10]:
                    tok_a = self._content_tokens(sa["text"])
                    if len(tok_a) < 3:
                        continue
                    for sb in gb["sentences"][:10]:
                        tok_b = self._content_tokens(sb["text"])
                        if len(tok_b) < 3:
                            continue
                        shared = tok_a.intersection(tok_b)
                        union = tok_a.union(tok_b)
                        jac = len(shared) / len(union) if union else 0.0
                        # Only compare sentences discussing the same entity/topic (prevents false contradictions)
                        if len(shared) >= 2 and jac >= 0.16:
                            candidate_pairs.append((sa, sb, ga["title"], gb["title"], shared, jac))

        candidate_pairs.sort(key=lambda x: x[5], reverse=True)
        candidate_pairs = candidate_pairs[:max_pairs]
        if not candidate_pairs:
            return [], "no_overlapping_claims"

        nli_pairs = [(p[0]["text"], p[1]["text"]) for p in candidate_pairs]
        logits, _, err = claim_verifier._nli_encoder.predict_batch(nli_pairs)
        use_neural = bool(err is None and logits is not None and len(logits) == len(nli_pairs))
        method = "neural_nli" if use_neural else "heuristic_fallback"

        contradictions: List[Dict[str, Any]] = []
        seen_sigs: Set[Tuple[str, str]] = set()
        for idx, (sa, sb, title_a, title_b, shared, jac) in enumerate(candidate_pairs):
            sig = (sa["text"][:60], sb["text"][:60])
            if sig in seen_sigs:
                continue

            is_contra = False
            conf = 0.0
            explanation = ""
            if use_neural:
                probs = claim_verifier._map_nli_probs(logits[idx])
                p_con = probs["contradiction"]
                p_ent = probs["entailment"]
                nums_a = set(re.findall(r"\b\d+(?:\.\d+)?%?", sa["text"]))
                nums_b = set(re.findall(r"\b\d+(?:\.\d+)?%?", sb["text"]))
                # Strong neural contradiction OR high topical overlap with conflicting numeric values
                if p_con >= 0.65 and p_con > p_ent:
                    is_contra = True
                    conf = round(p_con, 3)
                    explanation = f"Neural NLI flagged conflicting statements (contradiction={p_con:.2f}, entailment={p_ent:.2f})."
                elif jac >= 0.45 and nums_a and nums_b and nums_a != nums_b and p_con >= 0.35:
                    is_contra = True
                    conf = round(max(0.65, p_con), 3)
                    explanation = f"Conflicting numerical values detected ({', '.join(sorted(nums_a))} vs {', '.join(sorted(nums_b))})."
            else:
                st, c, exp = claim_verifier._evaluate_entailment(sa["text"], sb["text"], jac)
                if st == "Conflicting":
                    is_contra = True
                    conf = round(c, 3)
                    explanation = exp

            if is_contra:
                seen_sigs.add(sig)
                contradictions.append({
                    "docA": title_a,
                    "docB": title_b,
                    "docASnippet": sa["text"][:280],
                    "docBSnippet": sb["text"][:280],
                    "pageA": sa["pageNumber"],
                    "pageB": sb["pageNumber"],
                    "chunkIdA": sa["chunkId"],
                    "chunkIdB": sb["chunkId"],
                    "sharedTerms": sorted(list(shared))[:6],
                    "confidence": conf,
                    "explanation": explanation,
                    "verificationMethod": method,
                })

        contradictions.sort(key=lambda c: c["confidence"], reverse=True)
        return contradictions[:10], method

    def extract_themes(
        self,
        db: Session,
        user_id: str,
        doc_ids: List[str],
        doc_title_map: Dict[str, str],
        doc_chunks_map: Dict[str, List[DocumentChunk]],
    ) -> Dict[str, Any]:
        """Identify common themes shared across 2+ docs and unique focus terms per document."""
        kg_rows = list(
            db.scalars(
                select(KGEntity).where(
                    KGEntity.user_id == user_id,
                    KGEntity.document_id.in_(doc_ids),
                )
            ).all()
        )
        per_doc_terms: Dict[str, Set[str]] = {}
        label_map: Dict[str, str] = {}

        for did in doc_ids:
            terms: Set[str] = set()
            for e in kg_rows:
                if str(e.document_id) == did:
                    terms.add(e.normalized_label)
                    label_map.setdefault(e.normalized_label, e.label)
            if not terms:
                # Fallback to frequent content terms from chunks
                text = " ".join(c.content for c in doc_chunks_map.get(did, [])[:6])
                counts = Counter(self._content_tokens(text))
                for tok, _ in counts.most_common(15):
                    terms.add(tok)
                    label_map.setdefault(tok, tok)
            per_doc_terms[did] = terms

        term_doc_counts: Dict[str, List[str]] = {}
        for did, terms in per_doc_terms.items():
            for t in terms:
                term_doc_counts.setdefault(t, []).append(doc_title_map.get(did, did))

        common_themes = [
            {
                "theme": label_map.get(t, t),
                "normalizedTheme": t,
                "documentCount": len(dnames),
                "documents": dnames,
            }
            for t, dnames in term_doc_counts.items()
            if len(dnames) >= 2
        ]
        common_themes.sort(key=lambda x: (-x["documentCount"], x["theme"].lower()))

        unique_topics = {}
        for did in doc_ids:
            uniq = [
                label_map.get(t, t)
                for t in sorted(per_doc_terms.get(did, set()))
                if len(term_doc_counts.get(t, [])) == 1
            ][:10]
            unique_topics[doc_title_map.get(did, did)] = uniq

        return {
            "commonThemes": common_themes[:15],
            "uniqueTopics": unique_topics,
        }

    def compare_versions(
        self,
        db: Session,
        user: User,
        old_document_id: str,
        new_document_id: str,
    ) -> Dict[str, Any]:
        """Track added, removed, and modified facts plus table cell changes between two document versions."""
        if old_document_id == new_document_id:
            raise ValidationException("Select two different documents to compare versions.")

        old_doc = db.get(Document, old_document_id)
        new_doc = db.get(Document, new_document_id)
        if not old_doc or not new_doc:
            raise ValidationException("One or both requested documents were not found.")
        if old_doc.user_id != user.id or new_doc.user_id != user.id:
            raise ForbiddenException("Access denied to one or both selected documents.")

        old_chunks = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == old_doc.id, DocumentChunk.user_id == user.id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )
        new_chunks = list(
            db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == new_doc.id, DocumentChunk.user_id == user.id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )

        old_sents = self._split_factual_sentences(old_chunks, max_sentences=80)
        new_sents = self._split_factual_sentences(new_chunks, max_sentences=80)

        old_norm_map = {" ".join(s["text"].lower().split()): s for s in old_sents}
        new_norm_map = {" ".join(s["text"].lower().split()): s for s in new_sents}

        unchanged_count = 0
        unmatched_old: List[Dict[str, Any]] = []
        unmatched_new: List[Dict[str, Any]] = []

        for k, s in old_norm_map.items():
            if k in new_norm_map:
                unchanged_count += 1
            else:
                unmatched_old.append(s)

        for k, s in new_norm_map.items():
            if k not in old_norm_map:
                unmatched_new.append(s)

        # Pair closely similar changed sentences (modified facts) using SequenceMatcher
        modified_facts: List[Dict[str, Any]] = []
        paired_new_idxs: Set[int] = set()
        still_removed: List[Dict[str, Any]] = []

        for os_item in unmatched_old:
            best_idx = None
            best_ratio = 0.0
            for n_idx, ns_item in enumerate(unmatched_new):
                if n_idx in paired_new_idxs:
                    continue
                ratio = difflib.SequenceMatcher(None, os_item["text"].lower(), ns_item["text"].lower()).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_idx = n_idx
            if best_idx is not None and best_ratio >= 0.48:
                paired_new_idxs.add(best_idx)
                ns_item = unmatched_new[best_idx]
                modified_facts.append({
                    "oldText": os_item["text"],
                    "newText": ns_item["text"],
                    "oldPage": os_item["pageNumber"],
                    "newPage": ns_item["pageNumber"],
                    "oldChunkId": os_item["chunkId"],
                    "newChunkId": ns_item["chunkId"],
                    "similarity": round(best_ratio, 3),
                })
            else:
                still_removed.append(os_item)

        still_added = [ns for idx, ns in enumerate(unmatched_new) if idx not in paired_new_idxs]

        # Run NLI check on modified pairs to flag contradicting revisions
        if modified_facts:
            pairs = [(m["oldText"], m["newText"]) for m in modified_facts[:20]]
            logits, _, err = claim_verifier._nli_encoder.predict_batch(pairs)
            if err is None and logits is not None and len(logits) == len(pairs):
                for m, raw_l in zip(modified_facts[:20], logits):
                    probs = claim_verifier._map_nli_probs(raw_l)
                    if probs["contradiction"] >= 0.60:
                        m["changeImpact"] = "contradicts_previous"
                    elif probs["entailment"] >= 0.65:
                        m["changeImpact"] = "rephrased_equivalent"
                    else:
                        m["changeImpact"] = "updated_fact"
                    m["nliScores"] = {k: round(v, 3) for k, v in probs.items()}

        old_tables = table_intelligence_service.get_document_tables(db, user.id, str(old_doc.id))
        new_tables = table_intelligence_service.get_document_tables(db, user.id, str(new_doc.id))
        table_changes = table_intelligence_service.diff_document_tables(old_tables, new_tables)

        old_full = " ".join(c.content for c in old_chunks)
        new_full = " ".join(c.content for c in new_chunks)
        overall_similarity = round(
            difflib.SequenceMatcher(None, old_full[:12000].lower(), new_full[:12000].lower()).ratio(),
            3,
        )

        summary_parts = [
            f"Compared '{old_doc.title}' to '{new_doc.title}' (overall text similarity: {round(overall_similarity * 100, 1)}%).",
            f"Detected {len(still_added)} added, {len(still_removed)} removed, and {len(modified_facts)} modified statements",
        ]
        if table_changes:
            summary_parts.append(f"plus {len(table_changes)} changed table(s).")
        else:
            summary_parts.append("with no structured table diffs.")

        logger.info(
            f"Version diff complete: old={old_doc.id} new={new_doc.id} "
            f"added={len(still_added)} removed={len(still_removed)} modified={len(modified_facts)} tables={len(table_changes)}"
        )

        return {
            "oldDocument": {
                "id": str(old_doc.id),
                "title": old_doc.title,
                "versionGroup": old_doc.version_group,
                "versionNumber": old_doc.version_number,
                "pages": old_doc.total_pages,
            },
            "newDocument": {
                "id": str(new_doc.id),
                "title": new_doc.title,
                "versionGroup": new_doc.version_group,
                "versionNumber": new_doc.version_number,
                "pages": new_doc.total_pages,
            },
            "overallSimilarity": overall_similarity,
            "unchangedStatementsCount": unchanged_count,
            "addedSections": still_added[:25],
            "removedSections": still_removed[:25],
            "modifiedFacts": modified_facts[:25],
            "tableChanges": table_changes,
            "changeSummary": " ".join(summary_parts),
        }


cross_doc_service = CrossDocIntelligenceService()


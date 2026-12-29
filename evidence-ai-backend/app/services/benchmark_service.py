import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationException, NotFoundException, ForbiddenException
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.semantic_retriever import semantic_retriever
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.adaptive_retriever import adaptive_retriever
from app.rag.reranker import reranker
from app.rag.answer_generator import answer_generator
from app.rag.claim_verifier import claim_verifier
from app.services.embedding_service import embedding_service


class _EvalChunk:
    """Lightweight chunk adapter compatible with all retrievers, reranker, and ClaimVerifier."""

    def __init__(self, chunk_id: str, doc_id: str, slide_number: int, slide_title: str, content: str, metadata: Dict[str, Any], embedding: List[float], chunk_index: int):
        self.id = chunk_id
        self.document_id = doc_id
        self.page_number = slide_number
        self.content = content
        self.metadata_json = {
            "is_slide": True,
            "slide_number": slide_number,
            "slide_title": slide_title,
            **metadata,
        }
        self.embedding = embedding
        self.chunk_index = chunk_index
        self.document = None


class BenchmarkService:
    """
    Reproducible Labelled RAG Evaluation & Benchmarking Harness.

    Runs LIVE comparisons of:
      1. Basic Dense RAG (768-d dense cosine retrieval only)
      2. Existing Hybrid RAG (Dense + BM25 RRF fusion + standard reranking)
      3. Proposed SAGE-RAG (Query analysis/decomposition + Hybrid RRF + Slide metadata
         reranking + Cross-slide expansion/diversity + Evidence sufficiency / abstention)

    Computes empirical Precision@K, Recall@K, MRR, nDCG@K, Citation Accuracy, Faithfulness,
    Retrieval Latency (ms), and End-to-End Response Time (ms) with ZERO fabricated numbers.
    """

    DEFAULT_SLIDE_CORPUS = [
        {
            "id": "b-s1",
            "slide_number": 1,
            "slide_title": "SAGE-RAG Overview & Core Architecture",
            "element_type": "text_block",
            "element_id": "s1-el1",
            "content": (
                "[Slide 1: SAGE-RAG Overview & Core Architecture]\n"
                "SAGE-RAG introduces slide-aware multimodal indexing combining 768-dimensional pgvector "
                "dense retrieval with BM25 lexical matching and Reciprocal Rank Fusion (RRF k=60)."
            ),
        },
        {
            "id": "b-s2",
            "slide_number": 2,
            "slide_title": "Multimodal Slide & Diagram Extraction Pipeline",
            "element_type": "diagram",
            "element_id": "s2-el2",
            "content": (
                "[Slide 2: Multimodal Slide & Diagram Extraction Pipeline]\n"
                "Diagram Pipeline: PPTX XML Parser -> Bounding Box Coordinate Capture -> "
                "Tesseract OCR Engine -> Gemini Vision Visual Interpreter -> Slide Knowledge Graph."
            ),
        },
        {
            "id": "b-s3",
            "slide_number": 3,
            "slide_title": "Slide Knowledge Graph Schema",
            "element_type": "bullet_list",
            "element_id": "s3-el1",
            "content": (
                "[Slide 3: Slide Knowledge Graph Schema]\n"
                "Concept types include main_topic, subtopic, technical_concept, entity, and definition. "
                "Edges preserve directional semantics (flows_to, defines, contains_subtopic, contrasts_with) "
                "mapped directly back to originating slide numbers."
            ),
        },
        {
            "id": "b-s4",
            "slide_number": 4,
            "slide_title": "Quantitative Latency & Accuracy Table",
            "element_type": "table",
            "element_id": "s4-el1",
            "is_table": True,
            "content": (
                "[Slide 4: Quantitative Latency & Accuracy Table]\n"
                "Headers: Pipeline, Target Metric, Threshold, Provenance Level\n"
                "Records:\n"
                "Row 1: Pipeline: SAGE-RAG | Target Metric: Vector Dimension | Threshold: 768-d | Provenance Level: Slide Element Coordinate\n"
                "Row 2: Pipeline: SAGE-RAG | Target Metric: Abstention Guard | Threshold: Confidence < 0.35 | Provenance Level: Evidence Span Verified"
            ),
        },
        {
            "id": "b-s5",
            "slide_number": 5,
            "slide_title": "Claim Verification & Hallucination Control",
            "element_type": "bullet_list",
            "element_id": "s5-el1",
            "content": (
                "[Slide 5: Claim Verification & Hallucination Control]\n"
                "Every factual claim receives an entailment classification: Supported, Partially Supported, "
                "Unsupported, or Conflicting. Missing citations or negation polarity flips downgrade claims immediately."
            ),
        },
        {
            "id": "b-s6",
            "slide_number": 6,
            "slide_title": "Deployment Governance & Speaker Notes",
            "element_type": "speaker_notes",
            "element_id": "s6-notes",
            "content": (
                "[Slide 6: Deployment Governance & Speaker Notes | Speaker Notes]\n"
                "All PostgreSQL tables enforce strict user_id tenant isolation. When GEMINI_API_KEY is empty, "
                "deterministic slide-grounded synthesis operates offline while exposing unconfigured status honestly."
            ),
        },
    ]

    DEFAULT_BENCHMARK_CASES = [
        {
            "id": "q-exact-k",
            "category": "Exact Parameter Lookup",
            "query": "What vector dimension and RRF k parameter does SAGE-RAG combine?",
            "relevant_chunk_ids": ["b-s1", "b-s4"],
            "relevant_slides": [1, 4],
            "expect_abstention": False,
        },
        {
            "id": "q-diagram-flow",
            "category": "Diagram & Workflow Query",
            "query": "What is the sequence in the diagram pipeline on slide 2?",
            "relevant_chunk_ids": ["b-s2"],
            "relevant_slides": [2],
            "expect_abstention": False,
        },
        {
            "id": "q-table-threshold",
            "category": "Tabular Evidence Lookup",
            "query": "What threshold is listed in the quantitative table for the Abstention Guard?",
            "relevant_chunk_ids": ["b-s4"],
            "relevant_slides": [4],
            "expect_abstention": False,
        },
        {
            "id": "q-cross-slide",
            "category": "Cross-Slide Comparison",
            "query": "Compare slide 3 knowledge graph schema and slide 5 claim verification classes.",
            "relevant_chunk_ids": ["b-s3", "b-s5"],
            "relevant_slides": [3, 5],
            "expect_abstention": False,
        },
        {
            "id": "q-speaker-notes",
            "category": "Speaker Notes Provenance",
            "query": "What do speaker notes state about tenant isolation and GEMINI_API_KEY offline fallback?",
            "relevant_chunk_ids": ["b-s6"],
            "relevant_slides": [6],
            "expect_abstention": False,
        },
        {
            "id": "q-abstention-ood",
            "category": "Out-of-Domain Abstention Check",
            "query": "What is the current stock dividend yield of Acme Robotics in Antarctica for Q9?",
            "relevant_chunk_ids": [],
            "relevant_slides": [],
            "expect_abstention": True,
        },
    ]

    def get_default_dataset_summary(self) -> Dict[str, Any]:
        return {
            "name": "SAGE-RAG Built-In Labelled Slide Evaluation Set",
            "slidesCount": len(self.DEFAULT_SLIDE_CORPUS),
            "casesCount": len(self.DEFAULT_BENCHMARK_CASES),
            "systems": ["Basic Dense RAG", "Existing Hybrid RAG", "Proposed SAGE-RAG"],
            "cases": self.DEFAULT_BENCHMARK_CASES,
        }

    @staticmethod
    def _compute_ir_metrics(
        retrieved_ids: List[str],
        relevant_ids: Set[str],
        k: int,
        expect_abstention: bool,
        abstained: bool,
    ) -> Dict[str, float]:
        top_k_ids = retrieved_ids[:k]
        if expect_abstention:
            # Abstention ground truth: honest abstention gets 1.0, confident hallucinated match gets 0.0
            score = 1.0 if abstained else 0.0
            return {
                "precision_at_k": score,
                "recall_at_k": score,
                "mrr": score,
                "ndcg_at_k": score,
            }

        if not relevant_ids or k <= 0:
            return {"precision_at_k": 0.0, "recall_at_k": 0.0, "mrr": 0.0, "ndcg_at_k": 0.0}

        hits = [1.0 if cid in relevant_ids else 0.0 for cid in top_k_ids]
        precision = sum(hits) / float(k)
        recall = sum(hits) / float(len(relevant_ids))

        mrr = 0.0
        for rank_idx, rel in enumerate(hits, start=1):
            if rel > 0:
                mrr = 1.0 / float(rank_idx)
                break

        dcg = sum(rel / math.log2(idx + 1) for idx, rel in enumerate(hits, start=1))
        ideal_count = min(len(relevant_ids), k)
        idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_count + 1))
        ndcg = (dcg / idcg) if idcg > 0 else 0.0

        return {
            "precision_at_k": round(precision, 4),
            "recall_at_k": round(recall, 4),
            "mrr": round(mrr, 4),
            "ndcg_at_k": round(ndcg, 4),
        }

    @staticmethod
    def _compute_citation_accuracy(
        claims: List[Dict[str, Any]],
        passages: List[Dict[str, Any]],
        relevant_ids: Set[str],
        relevant_slides: Set[int],
        expect_abstention: bool,
        abstained: bool,
    ) -> float:
        if expect_abstention:
            return 100.0 if abstained else 0.0
        if abstained or not claims or not passages:
            return 0.0

        by_chunk_id: Dict[str, Any] = {}
        for idx, p in enumerate(passages, start=1):
            ch = p.get("chunk")
            if ch:
                by_chunk_id[str(ch.id)] = ch

        linked = [c for c in claims if c.get("evidence_id") and c.get("status") in ("Supported", "Partially Supported")]
        if not linked:
            # Check if claims match any ground-truth slide via passage metadata
            return 0.0

        accurate = 0
        for c in linked:
            ev_id = str(c.get("evidence_id"))
            ch = by_chunk_id.get(ev_id)
            if not ch:
                continue
            s_num = int((getattr(ch, "metadata_json", None) or {}).get("slide_number") or getattr(ch, "page_number", 0))
            if ev_id in relevant_ids or s_num in relevant_slides:
                accurate += 1
        return round((accurate / len(linked)) * 100.0, 2)

    def _build_default_eval_chunks(self) -> List[_EvalChunk]:
        texts = [item["content"] for item in self.DEFAULT_SLIDE_CORPUS]
        embeddings = embedding_service.embed_documents(texts)
        eval_chunks = []
        for idx, item in enumerate(self.DEFAULT_SLIDE_CORPUS):
            eval_chunks.append(
                _EvalChunk(
                    chunk_id=item["id"],
                    doc_id="bench-ppt-doc",
                    slide_number=item["slide_number"],
                    slide_title=item["slide_title"],
                    content=item["content"],
                    metadata={
                        "element_type": item["element_type"],
                        "element_id": item["element_id"],
                        "is_table": bool(item.get("is_table", False)),
                    },
                    embedding=embeddings[idx],
                    chunk_index=idx,
                )
            )
        return eval_chunks

    def _evaluate_system_on_query(
        self,
        system_name: str,
        case: Dict[str, Any],
        corpus_chunks: List[Any],
        k: int,
        use_llm: bool = False,
    ) -> Dict[str, Any]:
        query = case["query"]
        relevant_ids = set(str(x) for x in (case.get("relevant_chunk_ids") or []))
        relevant_slides = set(int(x) for x in (case.get("relevant_slides") or []))
        expect_abstention = bool(case.get("expect_abstention", False))

        e2e_start = time.perf_counter()
        ret_start = time.perf_counter()

        abstained = False
        if system_name == "Basic Dense RAG":
            passages = semantic_retriever.retrieve(query=query, chunks=corpus_chunks, top_k=k)
            ret_ms = (time.perf_counter() - ret_start) * 1000.0
            sufficiency = {"sufficient": bool(passages), "confidence_score": passages[0]["score"] if passages else 0.0}
        elif system_name == "Existing Hybrid RAG":
            raw = hybrid_retriever.retrieve(query=query, chunks=corpus_chunks, top_k=max(k * 2, 6), strategy="hybrid")
            passages = reranker.rerank(query=query, candidates=raw, top_n=k)
            ret_ms = (time.perf_counter() - ret_start) * 1000.0
            sufficiency = {"sufficient": bool(passages), "confidence_score": passages[0]["rerank_score"] if passages else 0.0}
        else:
            # Proposed SAGE-RAG (Adaptive Slide-Aware Hybrid + Metadata Rerank + Sufficiency Guard)
            adaptive_res = adaptive_retriever.retrieve_adaptive(
                query=query,
                corpus_chunks=corpus_chunks,
                force_strategy=None,
            )
            passages = adaptive_res["passages"][:k]
            sufficiency = adaptive_res["sufficiency"]
            abstained = not bool(sufficiency.get("sufficient", False))
            ret_ms = (time.perf_counter() - ret_start) * 1000.0

        gen_res = answer_generator.generate_answer(
            query=query,
            passages=passages,
            sufficiency=sufficiency,
            is_conversational=False,
            mode="qa",
            use_llm=use_llm,
        )
        abstained = bool(gen_res.get("is_abstention", False)) or abstained
        e2e_ms = (time.perf_counter() - e2e_start) * 1000.0

        retrieved_ids = [str(p["chunk"].id) for p in passages if p.get("chunk")]
        # Derive effective relevant chunk IDs cleanly if user only provided relevant_slides
        effective_relevant_ids = set(relevant_ids)
        if not effective_relevant_ids and relevant_slides:
            for ch in corpus_chunks:
                s_num = int((getattr(ch, "metadata_json", None) or {}).get("slide_number") or getattr(ch, "page_number", 0))
                if s_num in relevant_slides:
                    effective_relevant_ids.add(str(ch.id))

        ir = self._compute_ir_metrics(retrieved_ids, effective_relevant_ids, k, expect_abstention, abstained)
        claims = gen_res.get("claims", [])
        cit_acc = self._compute_citation_accuracy(
            claims, passages, effective_relevant_ids, relevant_slides, expect_abstention, abstained
        )
        faithfulness = 100.0 if (expect_abstention and abstained) else float(gen_res.get("faithfulness", 0.0))

        return {
            "precisionAtK": ir["precision_at_k"],
            "recallAtK": ir["recall_at_k"],
            "mrr": ir["mrr"],
            "ndcgAtK": ir["ndcg_at_k"],
            "citationAccuracy": round(cit_acc, 2),
            "faithfulness": round(faithfulness, 2),
            "retrievalLatencyMs": round(ret_ms, 2),
            "e2eResponseTimeMs": round(e2e_ms, 2),
            "abstained": abstained,
            "retrievedSlides": [
                int((getattr(p["chunk"], "metadata_json", None) or {}).get("slide_number") or p["chunk"].page_number)
                for p in passages if p.get("chunk")
            ],
        }

    def run_benchmark(
        self,
        db: Session,
        user_id: str,
        k: int = 5,
        document_id: Optional[str] = None,
        custom_cases: Optional[List[Dict[str, Any]]] = None,
        use_llm: bool = False,
    ) -> Dict[str, Any]:
        eval_k = max(1, min(10, int(k or 5)))

        if document_id:
            doc = db.get(Document, document_id)
            if not doc:
                raise NotFoundException(f"Document '{document_id}' not found")
            if doc.user_id != user_id:
                raise ForbiddenException("Access denied to benchmark this document")
            corpus_chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == doc.id, DocumentChunk.user_id == user_id)
                    .order_by(DocumentChunk.chunk_index)
                ).all()
            )
            if not corpus_chunks:
                raise ValidationException("Selected document has 0 indexed chunks.")
            if not custom_cases:
                raise ValidationException(
                    "When benchmarking an uploaded document, provide labelled 'custom_cases' with relevant_slides or relevant_chunk_ids."
                )
            cases = custom_cases
            dataset_label = f"User Document Benchmark: {doc.title}"
        else:
            corpus_chunks = self._build_default_eval_chunks()
            cases = custom_cases or self.DEFAULT_BENCHMARK_CASES
            dataset_label = "SAGE-RAG Built-In Labelled Slide Evaluation Set"

        systems = ["Basic Dense RAG", "Existing Hybrid RAG", "Proposed SAGE-RAG"]
        per_system_rows: Dict[str, List[Dict[str, Any]]] = {s: [] for s in systems}
        case_breakdown: List[Dict[str, Any]] = []

        for case in cases:
            row_entry = {
                "queryId": case.get("id", f"q-{len(case_breakdown) + 1}"),
                "category": case.get("category", "General"),
                "query": case["query"],
                "expectedSlides": case.get("relevant_slides", []),
                "expectAbstention": bool(case.get("expect_abstention", False)),
                "systems": {},
            }
            for sys_name in systems:
                res = self._evaluate_system_on_query(sys_name, case, corpus_chunks, eval_k, use_llm=use_llm)
                per_system_rows[sys_name].append(res)
                row_entry["systems"][sys_name] = res
            case_breakdown.append(row_entry)

        summary_systems: List[Dict[str, Any]] = []
        for sys_name in systems:
            rows = per_system_rows[sys_name]
            n = max(1, len(rows))
            summary_systems.append({
                "system": sys_name,
                "k": eval_k,
                "queriesEvaluated": len(rows),
                "precisionAtK": round(sum(r["precisionAtK"] for r in rows) / n, 4),
                "recallAtK": round(sum(r["recallAtK"] for r in rows) / n, 4),
                "mrr": round(sum(r["mrr"] for r in rows) / n, 4),
                "ndcgAtK": round(sum(r["ndcgAtK"] for r in rows) / n, 4),
                "citationAccuracy": round(sum(r["citationAccuracy"] for r in rows) / n, 2),
                "faithfulness": round(sum(r["faithfulness"] for r in rows) / n, 2),
                "avgRetrievalLatencyMs": round(sum(r["retrievalLatencyMs"] for r in rows) / n, 2),
                "avgE2eResponseTimeMs": round(sum(r["e2eResponseTimeMs"] for r in rows) / n, 2),
            })

        return {
            "datasetName": dataset_label,
            "k": eval_k,
            "casesEvaluated": len(cases),
            "executedAt": datetime.now(timezone.utc).isoformat(),
            "geminiConfigured": answer_generator.is_gemini_configured(),
            "synthesisMode": "gemini_llm" if (use_llm and answer_generator.is_gemini_configured()) else "deterministic_citation_grounded",
            "summary": summary_systems,
            "caseBreakdown": case_breakdown,
        }


benchmark_service = BenchmarkService()


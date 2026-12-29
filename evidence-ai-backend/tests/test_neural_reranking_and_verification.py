from unittest.mock import patch

from app.models.document_chunk import DocumentChunk
from app.rag.adaptive_retriever import AdaptiveRetriever
from app.rag.answer_generator import AnswerGenerator
from app.rag.claim_verifier import ClaimVerifier, claim_verifier
from app.rag.neural_models import CachedOnnxCrossEncoder
from app.rag.query_analyzer import query_analyzer
from app.rag.reranker import NeuralCrossEncoderReranker, reranker


def _chunk(cid, text, doc_id="doc-a", page=1, meta=None, idx=0):
    ch = DocumentChunk(
        id=cid,
        document_id=doc_id,
        chunk_index=idx,
        content=text,
        page_number=page,
        metadata_json=meta,
    )
    return ch


def test_neural_reranker_orders_relevant_above_irrelevant_and_preserves_metadata():
    relevant = _chunk(
        "c-rel",
        "Multi-Version Concurrency Control (MVCC) lets concurrent database readers see a consistent snapshot without blocking writers.",
        doc_id="doc-rdbms",
        page=5,
        meta={"is_slide": True, "slide_number": 5, "source_filename": "rdbms.pptx"},
    )
    irrelevant_1 = _chunk(
        "c-irr1",
        "Cooking pasta requires boiling salted water for eight minutes before draining.",
        doc_id="doc-food",
        page=2,
        meta={"source_filename": "food.pdf"},
    )
    irrelevant_2 = _chunk(
        "c-irr2",
        "The annual office picnic takes place near the city park pavilion on Saturday.",
        doc_id="doc-hr",
        page=9,
        meta={"source_filename": "hr.pdf"},
    )
    candidates = [
        {"chunk": irrelevant_1, "score": 0.70, "strategy": "hybrid_rrf", "dense_score": 0.55},
        {"chunk": irrelevant_2, "score": 0.65, "strategy": "hybrid_rrf", "dense_score": 0.52},
        {"chunk": relevant, "score": 0.50, "strategy": "hybrid_rrf", "dense_score": 0.60},
    ]

    # Force multiple batches (batch_size=2 for 3 candidates)
    orig_bs = reranker._cross_encoder.batch_size
    reranker._cross_encoder.batch_size = 2
    try:
        ranked = reranker.rerank(
            query="What is MVCC and how does it handle concurrent readers?",
            candidates=candidates,
            top_n=3,
            filter_irrelevant=False,
        )
    finally:
        reranker._cross_encoder.batch_size = orig_bs

    assert reranker.last_rerank_meta["reranker_used"] == "neural_cross_encoder"
    assert reranker.last_rerank_meta["fallback_used"] is False
    assert reranker.last_rerank_meta["batch_count"] == 2
    assert ranked[0]["chunk"].id == "c-rel"
    assert ranked[0]["neural_logit"] > ranked[1]["neural_logit"]
    assert ranked[0]["chunk"].document_id == "doc-rdbms"
    assert ranked[0]["chunk"].page_number == 5
    assert ranked[0]["chunk"].metadata_json["slide_number"] == 5


def test_cross_encoder_fallback_when_model_unavailable():
    missing_encoder = CachedOnnxCrossEncoder(
        model_name="fake/unavailable-model",
        model_dir="storage/models/does-not-exist-anywhere",
        onnx_filename="missing.onnx",
        enabled=True,
        allow_download=False,
    )
    fb_reranker = NeuralCrossEncoderReranker(cross_encoder=missing_encoder)
    c_rel = _chunk("c1", "PostgreSQL supports pgvector cosine similarity indexing for RAG.", doc_id="d1", page=1)
    c_irr = _chunk("c2", "Bananas grow on tropical plants in warm humid climates.", doc_id="d1", page=2)

    ranked = fb_reranker.rerank(
        query="PostgreSQL pgvector cosine indexing",
        candidates=[
            {"chunk": c_irr, "score": 0.2, "strategy": "sparse"},
            {"chunk": c_rel, "score": 0.8, "strategy": "sparse"},
        ],
        top_n=2,
    )

    assert fb_reranker.last_rerank_meta["reranker_used"] == "heuristic_fallback"
    assert fb_reranker.last_rerank_meta["fallback_used"] is True
    assert fb_reranker.last_rerank_meta["fallback_reason"]
    assert ranked[0]["chunk"].id == "c1"


def test_claim_verifier_all_four_statuses_neural_nli():
    passages = [
        {
            "chunk": _chunk(
                "c-rdbms-1",
                "RDBMS enforces ACID properties and uses vertical scaling on a single server.",
                doc_id="doc-rdbms",
                page=3,
                meta={"source_filename": "RDBMS_Guide.docx"},
            ),
            "documentName": "RDBMS_Guide.docx",
            "rerank_score": 0.90,
        }
    ]

    # 1. Fully Supported
    sup, faith_sup = claim_verifier.verify_claims(
        "Relational databases enforce strict ACID guarantees for transactions.",
        passages,
    )
    assert claim_verifier.last_verification_meta["verification_method"] == "neural_nli"
    assert sup[0]["status"] == "Supported"
    assert sup[0]["verificationStatus"] == "SUPPORTED"
    assert sup[0]["supportingEvidence"]["documentName"] == "RDBMS_Guide.docx"
    assert sup[0]["supportingEvidence"]["pageNumber"] == 3
    assert sup[0]["supportingEvidence"]["chunkId"] == "c-rdbms-1"
    assert faith_sup == 100.0

    # 2. Partially Supported (extrapolated numerical value)
    part, _ = claim_verifier.verify_claims(
        "RDBMS enforces ACID properties with 99.99% uptime on a single server.",
        passages,
    )
    assert part[0]["status"] == "Partially Supported"
    assert part[0]["verificationStatus"] == "PARTIALLY_SUPPORTED"
    assert "99.99%" in part[0]["explanation"]

    # 3. Unsupported (totally unrelated topic — must NOT be labeled Contradicted)
    unsup, faith_unsup = claim_verifier.verify_claims(
        "The rocket engine burned cryogenic liquid methane to reach Mars orbit.",
        passages,
    )
    assert unsup[0]["status"] == "Unsupported"
    assert unsup[0]["verificationStatus"] == "UNSUPPORTED"
    assert unsup[0]["supportingEvidence"] is None
    assert unsup[0]["evidence_id"] is None
    assert faith_unsup == 0.0

    # 4. Contradicted (semantic contradiction WITHOUT negation words!)
    contra, _ = claim_verifier.verify_claims(
        "RDBMS relies on horizontal scaling across thousands of commodity nodes.",
        passages,
    )
    assert contra[0]["status"] == "Conflicting"
    assert contra[0]["verificationStatus"] == "CONTRADICTED"


def test_multiple_claims_extraction_and_answer_correction():
    passages = [
        {
            "chunk": _chunk(
                "c-1",
                "RDBMS stores structured data in tables with rows and columns and enforces ACID transactions.",
                doc_id="d1",
                page=2,
                meta={"source_filename": "db.pdf"},
            ),
            "documentName": "db.pdf",
            "rerank_score": 0.92,
        }
    ]
    raw_answer = (
        "Here is what I found!\n\n"
        "RDBMS stores structured data in tables with rows and columns; "
        "I think databases are super exciting. "
        "RDBMS enforces ACID transactions. "
        "The CEO of the company earns five million dollars per year in bonuses."
    )

    claims, _ = claim_verifier.verify_claims(raw_answer, passages)
    # Greetings & subjective "I think ..." skipped; compound sentence split
    assert all("hello" not in c["text"].lower() for c in claims)
    assert all("i think" not in c["text"].lower() for c in claims)
    assert any(c["verificationStatus"] == "SUPPORTED" for c in claims)
    assert any(c["verificationStatus"] == "UNSUPPORTED" for c in claims)

    corr = claim_verifier.correct_answer(raw_answer, claims, selected_doc_count=1)
    assert corr["should_abstain"] is False
    assert corr["corrected"] is True
    assert corr["removed_claims_count"] >= 1
    assert "ACID transactions" in corr["text"]
    assert "five million dollars" not in corr["text"]
    assert "Evidence Verification" in corr["text"]


def test_multi_document_evidence_mapping_and_coverage_balance():
    ch_a = _chunk(
        "ca-1",
        "Apache Hadoop uses HDFS distributed storage for batch analytics workloads.",
        doc_id="doc-a",
        page=4,
        meta={"source_filename": "hadoop.pdf"},
    )
    ch_b = _chunk(
        "cb-1",
        "When a customer order is delivered, the billing invoice can be downloaded.",
        doc_id="doc-b",
        page=2,
        meta={"source_filename": "billing.txt"},
    )
    passages = [
        {"chunk": ch_a, "documentName": "hadoop.pdf", "rerank_score": 0.85},
        {"chunk": ch_b, "documentName": "billing.txt", "rerank_score": 0.80},
    ]

    ans = (
        "Apache Hadoop uses HDFS distributed storage for batch analytics. "
        "When a customer order is delivered, the billing invoice can be downloaded."
    )
    claims, faith = claim_verifier.verify_claims(ans, passages)
    assert len(claims) == 2
    assert faith == 100.0
    doc_names = {c["supportingEvidence"]["documentName"] for c in claims}
    assert doc_names == {"hadoop.pdf", "billing.txt"}

    # Ensure multi-doc diversity helper prevents doc-a from starving doc-b
    balanced = AdaptiveRetriever._ensure_multi_doc_coverage(
        [
            {"chunk": ch_a, "neural_logit": 5.0, "dense_score": 0.8, "term_coverage": 0.8},
            {"chunk": _chunk("ca-2", "Hadoop MapReduce", doc_id="doc-a", page=5), "neural_logit": 4.0, "dense_score": 0.7, "term_coverage": 0.6},
            {"chunk": ch_b, "neural_logit": -5.0, "dense_score": 0.55, "term_coverage": 0.4},
        ],
        effective_doc_ids=["doc-a", "doc-b"],
        top_n=2,
    )
    assert {p["chunk"].document_id for p in balanced} == {"doc-a", "doc-b"}


def test_document_isolation_and_followup_pronoun_resolution():
    hist = [{"role": "user", "content": "Explain PostgreSQL indexing"}]
    qa = query_analyzer.analyze("What are its main advantages?", has_selected_docs=True, has_session_doc=True, conversation_history=hist)
    assert "postgresql" in qa["rewritten_query"].lower()
    assert qa["strategy"] == "hybrid"

    # Strict doc filter in AdaptiveRetriever keeps only scoped chunks
    doc_a = _chunk("a1", "MVCC ensures snapshot isolation in PostgreSQL.", doc_id="doc-a", page=1)
    doc_b = _chunk("b1", "Cooking pasta uses boiling salted water.", doc_id="doc-b", page=1)
    res = AdaptiveRetriever().retrieve_adaptive(
        query="What is MVCC?",
        corpus_chunks=[doc_a],
        document_id="doc-a",
        document_ids=["doc-a"],
        has_selected_docs=True,
        has_session_doc=True,
    )
    assert all(p["chunk"].document_id == "doc-a" for p in res["passages"])
    assert doc_b.id not in {p["chunk"].id for p in res["passages"]}


def test_missing_page_numbers_and_metadata_never_fabricated():
    # Plain dict passage with no page number, no chunk_id, no document_id
    passages = [
        {
            "passage": "PostgreSQL implements Write-Ahead Logging for crash recovery.",
            "documentName": "notes.txt",
        }
    ]
    claims, _ = claim_verifier.verify_claims(
        "PostgreSQL implements Write-Ahead Logging for crash recovery.",
        passages,
    )
    assert claims[0]["status"] == "Supported"
    supp = claims[0]["supportingEvidence"]
    assert supp["documentName"] == "notes.txt"
    assert supp["pageNumber"] is None
    assert supp["pageOrSheet"] == "Page N/A"
    assert supp["chunkId"] is None
    assert supp["documentId"] is None


def test_gemini_failure_falls_back_gracefully_with_verification():
    gen = AnswerGenerator()
    passages = [
        {
            "chunk": _chunk(
                "c-gem-1",
                "RDBMS provides strict ACID properties and schema-on-write structured tables.",
                doc_id="doc-rdbms",
                page=2,
                meta={"source_filename": "RDBMS.docx"},
            ),
            "rerank_score": 0.90,
            "score": 0.90,
        }
    ]
    with patch.object(
        gen,
        "generate_with_retry",
        return_value={"ok": False, "text": "", "model_used": "gemini-3.5-flash", "error": "429 quota exceeded"},
    ), patch.object(gen, "is_gemini_configured", return_value=True):
        result = gen.generate_answer(
            query="What does RDBMS provide?",
            passages=passages,
            sufficiency={"sufficient": True, "confidence_score": 0.9},
            doc_title_map={"doc-rdbms": "RDBMS.docx"},
            use_llm=True,
            selected_doc_count=1,
        )

    assert result["answer_status"] == "answered"
    assert result["engine_info"]["fallback_used"] is True
    assert "429" in (result["engine_info"]["fallback_reason"] or "")
    assert result["verification_summary"]["verification_method"] == "neural_nli"
    assert result["generation_latency_ms"] >= 0
    assert result["verification_latency_ms"] >= 0
    assert len(result["claims"]) >= 1
    assert any(c["verificationStatus"] == "SUPPORTED" for c in result["claims"])


def test_claim_verifier_fallback_when_nli_unavailable():
    missing_nli = CachedOnnxCrossEncoder(
        model_name="fake/unavailable-nli",
        model_dir="storage/models/missing-nli",
        onnx_filename="missing.onnx",
        enabled=True,
        allow_download=False,
    )
    verifier = ClaimVerifier(nli_encoder=missing_nli)
    passages = [
        {
            "chunk": _chunk("c1", "The pgvector index provides fast cosine similarity lookup.", doc_id="d1", page=1),
            "rerank_score": 0.9,
        }
    ]
    claims, _ = verifier.verify_claims(
        "The pgvector index never provides fast cosine similarity lookup.",
        passages,
    )
    assert verifier.last_verification_meta["verification_method"] == "heuristic_fallback"
    assert verifier.last_verification_meta["fallback_used"] is True
    assert verifier.last_verification_meta["fallback_reason"]
    assert claims[0]["status"] == "Conflicting"
    assert claims[0]["verificationStatus"] == "CONTRADICTED"


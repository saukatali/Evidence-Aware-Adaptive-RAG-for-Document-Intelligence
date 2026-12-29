import pytest
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.rag.query_analyzer import query_analyzer
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.rag.evidence_evaluator import evidence_evaluator
from app.rag.adaptive_retriever import adaptive_retriever, AdaptiveRetriever
from app.rag.rag_orchestrator import rag_orchestrator
from app.services.embedding_service import embedding_service
from app.core.security import get_password_hash


def test_query_analyzer():
    # Exact keyword with acronym & numbers -> sparse
    res1 = query_analyzer.analyze("What is the MRR 0.84 score?")
    assert res1["strategy"] in ("sparse", "hybrid")

    # Purely conceptual inquiry -> dense or hybrid
    res2 = query_analyzer.analyze("Explain the fundamental architectural philosophy and rationale behind grounded verification")
    assert res2["strategy"] in ("dense", "hybrid")


def test_retrieval_and_rrf_flow():
    # Setup test chunks in memory
    c1 = DocumentChunk(
        id="c1",
        chunk_index=0,
        content="EvidenceAI uses pgvector for high dimensional cosine distance nearest neighbor search.",
        page_number=1,
        embedding=embedding_service.embed_text("EvidenceAI uses pgvector for high dimensional cosine distance nearest neighbor search.")
    )
    c2 = DocumentChunk(
        id="c2",
        chunk_index=1,
        content="BM25 sparse retrieval matches exact tokens, alphanumeric codes, and technical terminology.",
        page_number=2,
        embedding=embedding_service.embed_text("BM25 sparse retrieval matches exact tokens, alphanumeric codes, and technical terminology.")
    )
    c3 = DocumentChunk(
        id="c3",
        chunk_index=2,
        content="Cooking pasta requires boiling salted water for eight to ten minutes.",
        page_number=3,
        embedding=embedding_service.embed_text("Cooking pasta requires boiling salted water for eight to ten minutes.")
    )

    chunks = [c1, c2, c3]

    # Test Hybrid RRF
    fused = hybrid_retriever.retrieve(
        query="pgvector cosine search",
        chunks=chunks,
        top_k=2
    )
    assert len(fused) == 2
    assert fused[0]["chunk"].id == "c1"

    # Test Reranker
    reranked = reranker.rerank(
        query="pgvector cosine search",
        candidates=fused,
        top_n=2
    )
    assert reranked[0]["chunk"].id == "c1"
    assert reranked[0]["rerank_score"] > 0.3

    # Test Evidence Sufficiency
    suff = evidence_evaluator.evaluate("pgvector cosine search", reranked)
    assert suff["sufficient"] is True

    # Test Abstention on totally unrelated query
    fused_unrelated = hybrid_retriever.retrieve(
        query="quantum mechanics dark matter astrophysics",
        chunks=chunks,
        top_k=2
    )
    reranked_unrelated = reranker.rerank(
        query="quantum mechanics dark matter astrophysics",
        candidates=fused_unrelated,
        top_n=2
    )
    suff_unrelated = evidence_evaluator.evaluate("quantum mechanics dark matter astrophysics", reranked_unrelated)
    assert suff_unrelated["sufficient"] is False


def test_rag_orchestrator_end_to_end():
    db = SessionLocal()
    try:
        user = User(
            full_name="RAG Tester",
            email="rag_tester_orchestrator@example.com",
            hashed_password=get_password_hash("Secret123!")
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        doc = Document(
            user_id=user.id,
            title="rag_spec.txt",
            original_filename="rag_spec.txt",
            file_type="txt",
            file_path="dummy_path.txt",
            file_size=1024,
            status="indexed"
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        content = "Reciprocal Rank Fusion k=60 balances dense vectors and sparse inverted index rankings."
        chunk = DocumentChunk(
            document_id=doc.id,
            user_id=user.id,
            chunk_index=0,
            content=content,
            page_number=1,
            embedding=embedding_service.embed_text(content)
        )
        db.add(chunk)
        db.commit()

        # Run orchestrator
        res = rag_orchestrator.retrieve_evidence(
            db=db,
            user_id=user.id,
            query="What is Reciprocal Rank Fusion k value?",
            document_id=doc.id
        )

        assert res["sufficiency"]["sufficient"] is True
        assert len(res["passages"]) >= 1
        assert "retrieval_log_id" in res
        assert res["latency_ms"] >= 0

        # Cleanup
        db.delete(chunk)
        db.delete(doc)
        db.delete(user)
        db.commit()
    finally:
        db.close()


def test_adaptive_retrieval_expansion():
    """
    Verifies that the AdaptiveRetriever iteratively expands retrieval depth
    when initial shallow retrieval is insufficient.
    """
    # 1. Construct corpus where the critical evidence chunk is surrounded by distractor chunks
    distractors = [
        DocumentChunk(
            id=f"distractor-{i}",
            chunk_index=i,
            content=f"General introductory background notes topic section {i} without specific technical metrics.",
            page_number=i,
            embedding=embedding_service.embed_text(f"General introductory background notes topic section {i}")
        )
        for i in range(1, 8)
    ]

    target = DocumentChunk(
        id="target-metric-chunk",
        chunk_index=8,
        content="The neural reranker achieved an MRR of 0.842 and normalized faithfulness of 94.2% on benchmarks.",
        page_number=4,
        embedding=embedding_service.embed_text("The neural reranker achieved an MRR of 0.842 and normalized faithfulness of 94.2% on benchmarks.")
    )

    corpus = distractors + [target]

    # Instantiate adaptive retriever with initial top-k=2, max_top_k=8, expansion_step=3
    adaptive = AdaptiveRetriever(min_top_k=2, max_top_k=8, max_iterations=3)

    query = "What is the MRR benchmark score and faithfulness percentage?"
    result = adaptive.retrieve_adaptive(
        query=query,
        corpus_chunks=corpus
    )

    assert result["iterations_executed"] >= 1
    assert "expansion_history" in result
    assert len(result["expansion_history"]) == result["iterations_executed"]
    assert result["total_unique_chunks_evaluated"] > 0

    # Verify that the target evidence was retrieved
    retrieved_ids = [p["chunk"].id for p in result["passages"]]
    assert "target-metric-chunk" in retrieved_ids
    assert result["sufficiency"]["sufficient"] is True



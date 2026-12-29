import io
import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import SessionLocal
from app.models.user import User
from app.rag.query_analyzer import query_analyzer
from app.rag.adaptive_retriever import adaptive_retriever
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def _create_isolated_user(prefix: str = "ent"):
    rand = uuid.uuid4().hex[:8]
    email = f"{prefix}_{rand}@example.com"
    data = register_verify_and_login(
        client,
        name=f"Tester {rand}",
        email=email,
        password="EnterpriseTestPassword99!",
        institution="EvidenceAI Verification Lab",
    )
    return data["user"]["id"], {"Authorization": f"Bearer {data['token']}"}


def _cleanup_user(user_id: str):
    db = SessionLocal()
    try:
        u = db.get(User, user_id)
        if u:
            db.delete(u)
            db.commit()
    finally:
        db.close()


def test_query_analyzer_rewrite_and_multiquery_decomposition():
    q = "Could you please compare hybrid RRF retrieval and dense vector search?"
    analysis = query_analyzer.analyze(q)
    assert analysis["rewritten_query"].lower().startswith("compare")
    assert analysis["is_comparison"] is True
    assert len(analysis["sub_queries"]) == 2


def test_adaptive_retriever_deduplicates_near_identical_chunks():
    class FakeChunk:
        def __init__(self, cid, text):
            self.id = cid
            self.content = text
            self.document_id = "doc-1"
            self.chunk_index = 0

    cands = [
        {"chunk": FakeChunk("c1", "Adaptive RAG combines pgvector cosine similarity with BM25 ranking cleanly."), "score": 0.9},
        {"chunk": FakeChunk("c2", "Adaptive RAG combines pgvector cosine similarity with BM25 ranking cleanly."), "score": 0.85},
        {"chunk": FakeChunk("c3", "Claim verification enforces strict source citation attribution across passages."), "score": 0.8},
    ]
    unique, removed = adaptive_retriever._deduplicate_passages(cands)
    assert len(unique) == 2
    assert removed == 1


def test_end_to_end_enterprise_ai_workflows_and_tenant_isolation():
    user_a_id, headers_a = _create_isolated_user("ent_a")
    user_b_id, headers_b = _create_isolated_user("ent_b")

    try:
        # 1. Upload two distinct domain documents for User A
        doc1 = client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "rag_architecture.txt",
                    io.BytesIO(
                        b"EvidenceAI Technical Architecture Report. "
                        b"PostgreSQL 18 with pgvector stores normalized 768-dimensional vectors using HNSW indexing. "
                        b"Hybrid retrieval combines semantic vector similarity with BM25Okapi using Reciprocal Rank Fusion RRF at 94.2% evidence coverage."
                    ),
                    "text/plain",
                )
            },
            headers=headers_a,
        )
        assert doc1.status_code == 201
        doc1_id = doc1.json()["data"]["id"]

        doc2 = client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "verification_benchmarks.txt",
                    io.BytesIO(
                        b"Experimental Verification Benchmarks Report. "
                        b"Hybrid retrieval achieved 89.4% Precision@5 and 92.7% Faithfulness across 2025 test evaluations. "
                        b"Claim verification classifies answers into Supported, Partially Supported, Unsupported, or Conflicting statuses."
                    ),
                    "text/plain",
                )
            },
            headers=headers_a,
        )
        assert doc2.status_code == 201
        doc2_id = doc2.json()["data"]["id"]

        # 2. Automated Document & Corpus Insights
        ins_res = client.get(f"/api/documents/{doc1_id}/insights", headers=headers_a)
        assert ins_res.status_code == 200
        ins_data = ins_res.json()["data"]
        assert ins_data["classification"]
        assert len(ins_data["keywords"]) > 0
        assert len(ins_data["suggestedQuestions"]) >= 1

        corpus_ins = client.get("/api/documents/insights/corpus", headers=headers_a)
        assert corpus_ins.status_code == 200
        assert corpus_ins.json()["data"]["totalDocuments"] >= 2

        # Tenant isolation check: User B cannot access User A's document insights
        forbidden_ins = client.get(f"/api/documents/{doc1_id}/insights", headers=headers_b)
        assert forbidden_ins.status_code == 403

        # 3. Multi-Document RAG Question Answering + Follow-Up + Diagnostics + Memory Clear
        ask_res = client.post(
            "/api/chat/ask",
            json={
                "question": "What does the corpus report about pgvector dimensions and Faithfulness benchmarks?",
                "document_ids": [doc1_id, doc2_id],
                "mode": "executive_summary",
            },
            headers=headers_a,
        )
        assert ask_res.status_code == 200
        msg = ask_res.json()["data"]
        chat_id = msg["chatId"]
        assert msg["text"]
        assert len(msg["evidenceList"]) >= 1
        assert "retrievalDiagnostics" in msg
        assert "engineInfo" in msg
        assert isinstance(msg.get("followUpQuestions"), list)

        clear_res = client.post(f"/api/chat/sessions/{chat_id}/clear", headers=headers_a)
        assert clear_res.status_code == 200

        # 4. Cross-Document Comparison Endpoint
        comp_res = client.post(
            "/api/research/compare",
            json={
                "document_ids": [doc1_id, doc2_id],
                "topic": "hybrid retrieval pgvector precision faithfulness",
                "mode": "compare",
            },
            headers=headers_a,
        )
        assert comp_res.status_code == 200
        comp_data = comp_res.json()["data"]
        assert comp_data["documentCount"] == 2
        assert comp_data["coverageScore"] > 0
        assert len(comp_data["documentFindings"]) == 2
        assert comp_data["synthesis"]

        # 5. Global Search across documents, passages, and evidence + User B isolation
        search_res = client.get("/api/search?q=pgvector&mode=hybrid", headers=headers_a)
        assert search_res.status_code == 200
        s_data = search_res.json()["data"]
        assert len(s_data["documents"]) >= 1
        assert len(s_data["passages"]) >= 1

        search_b = client.get("/api/search?q=pgvector&mode=hybrid", headers=headers_b)
        assert search_b.status_code == 200
        assert search_b.json()["data"]["documents"] == []
        assert search_b.json()["data"]["passages"] == []

        # 6. Export Center: PDF, DOCX, CSV real binary downloads
        pdf_res = client.post(
            "/api/export/report",
            json={"report_type": "corpus_inventory", "format": "pdf"},
            headers=headers_a,
        )
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF")

        docx_res = client.post(
            "/api/export/report",
            json={"report_type": "research_compare", "format": "docx", "document_ids": [doc1_id, doc2_id], "topic": "pgvector"},
            headers=headers_a,
        )
        assert docx_res.status_code == 200
        assert docx_res.content.startswith(b"PK")

        csv_res = client.post(
            "/api/export/report",
            json={"report_type": "evidence_audit", "format": "csv"},
            headers=headers_a,
        )
        assert csv_res.status_code == 200
        assert "Citation,Status,Document" in csv_res.text

        # 7. Health endpoint includes non-secret gemini_configured flag
        health_res = client.get("/api/health")
        assert health_res.status_code == 200
        assert "gemini_configured" in health_res.json()["data"]["models"]
    finally:
        _cleanup_user(user_a_id)
        _cleanup_user(user_b_id)


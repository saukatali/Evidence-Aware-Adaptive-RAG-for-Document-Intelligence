import io
import os
import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.citation import Citation
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def _register_and_seed_four_statuses():
    """Create an isolated user with two documents and citations across all 4 verification statuses."""
    rand = uuid.uuid4().hex[:8]
    email = f"ev_filter_{rand}@example.com"
    payload = register_verify_and_login(
        client,
        name="Evidence Filter Tester",
        email=email,
        password="StrongTestPassword99!",
        institution="Filter QA Lab",
    )
    user_id = payload["user"]["id"]
    headers = {"Authorization": f"Bearer {payload['token']}"}

    doc_a_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "filter_alpha.txt",
                io.BytesIO(
                    b"PostgreSQL pgvector stores 768-dimensional vectors for semantic retrieval."
                ),
                "text/plain",
            )
        },
        headers=headers,
    )
    assert doc_a_res.status_code == 201
    doc_a_id = doc_a_res.json()["data"]["id"]

    doc_b_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "filter_beta.txt",
                io.BytesIO(
                    b"BM25 lexical scoring complements dense retrieval cleanly across documents."
                ),
                "text/plain",
            )
        },
        headers=headers,
    )
    assert doc_b_res.status_code == 201
    doc_b_id = doc_b_res.json()["data"]["id"]

    db = SessionLocal()
    cit_ids = {}
    try:
        chunk_a = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_a_id).first()
        chunk_b = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_b_id).first()

        conv = Conversation(user_id=user_id, document_id=doc_a_id, title="Filter Verification")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        ai_msg = Message(
            conversation_id=conv.id,
            role="ai",
            content="Status filter verification fixture response [1][2][3][4].",
            answer_status="answered",
            retrieval_strategy="hybrid_rrf",
        )
        db.add(ai_msg)
        db.commit()
        db.refresh(ai_msg)

        specs = [
            ("Supported", doc_a_id, chunk_a, 1, "[1]", "Vector cosine search uses 768 dimensions.", 0.95),
            ("Partially Supported", doc_a_id, chunk_a, 2, "[2]", "System achieves 99 percent production recall.", 0.72),
            ("Unsupported", doc_b_id, chunk_b, 3, "[3]", "Quantum chips replaced PostgreSQL entirely.", 0.31),
            ("Conflicting", doc_b_id, chunk_b, 4, "[4]", "BM25 never scores keyword overlap.", 0.64),
        ]
        for status_label, d_id, chk, idx, ref, claim_txt, score in specs:
            cid = str(uuid.uuid4())
            cit = Citation(
                id=cid,
                message_id=ai_msg.id,
                document_id=d_id,
                chunk_id=chk.id if chk else None,
                citation_index=idx,
                citation_ref=ref,
                claim_text=claim_txt,
                source_text=chk.content if chk else "Excerpt",
                page_number=1,
                similarity_score=score,
                reranking_score=score,
                verification_status=status_label,
            )
            db.add(cit)
            cit_ids[status_label] = cid
        db.commit()
    finally:
        db.close()

    return {
        "user_id": user_id,
        "headers": headers,
        "doc_a_id": doc_a_id,
        "doc_b_id": doc_b_id,
        "cit_ids": cit_ids,
    }


def _cleanup_user(user_id: str):
    db = SessionLocal()
    try:
        user_docs = db.query(Document).filter(Document.user_id == user_id).all()
        for doc in user_docs:
            if doc.file_path and os.path.isfile(doc.file_path):
                try:
                    os.remove(doc.file_path)
                except OSError:
                    pass
        if os.path.isdir(settings.UPLOAD_DIR):
            prefix = f"{user_id}_"
            for fname in os.listdir(settings.UPLOAD_DIR):
                if fname.startswith(prefix):
                    try:
                        os.remove(os.path.join(settings.UPLOAD_DIR, fname))
                    except OSError:
                        pass
        user_obj = db.get(User, user_id)
        if user_obj:
            db.delete(user_obj)
            db.commit()
    finally:
        db.close()


@pytest.fixture
def evidence_filter_fixture():
    data = _register_and_seed_four_statuses()
    yield data
    _cleanup_user(data["user_id"])


def test_evidence_registry_exact_status_filtering(evidence_filter_fixture):
    """US1: Filtering GET /api/evidence by each status returns strictly matching records with zero leakage."""
    headers = evidence_filter_fixture["headers"]

    # Unfiltered and 'all' return all 4 records
    for params in ({}, {"status": "all"}):
        res = client.get("/api/evidence", params=params, headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 4
        assert {item["status"] for item in body["data"]} == {
            "Supported",
            "Partially Supported",
            "Unsupported",
            "Conflicting",
        }

    # Each individual canonical status isolates strictly that status (Supported MUST NOT include Partially Supported / Unsupported)
    for canonical in ("Supported", "Partially Supported", "Unsupported", "Conflicting"):
        res = client.get("/api/evidence", params={"status": canonical}, headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 1
        assert [item["status"] for item in body["data"]] == [canonical]
        assert body["data"][0]["id"] == evidence_filter_fixture["cit_ids"][canonical]


def test_status_filter_backward_compatible_aliases(evidence_filter_fixture):
    """US2: Snake_case, hyphenated, and mixed-case status aliases match canonical DB values identically."""
    headers = evidence_filter_fixture["headers"]
    alias_cases = [
        ("supported", "Supported"),
        ("  SUPPORTED  ", "Supported"),
        ("partially_supported", "Partially Supported"),
        ("partially-supported", "Partially Supported"),
        ("  Partially_Supported ", "Partially Supported"),
        ("unsupported", "Unsupported"),
        ("conflicting", "Conflicting"),
        ("CONFLICTING", "Conflicting"),
    ]
    for raw_alias, expected_canonical in alias_cases:
        res = client.get("/api/evidence", params={"status": raw_alias}, headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 1
        assert body["data"][0]["status"] == expected_canonical
        assert body["data"][0]["id"] == evidence_filter_fixture["cit_ids"][expected_canonical]


def test_combined_filters_empty_states_and_tenant_isolation(evidence_filter_fixture):
    """US3: Logical AND with documentId/search, safe 200 empty results, 401 auth, and tenant isolation."""
    headers_a = evidence_filter_fixture["headers"]
    doc_a_id = evidence_filter_fixture["doc_a_id"]

    # Combined status + documentId + search intersects cleanly
    combo_res = client.get(
        "/api/evidence",
        params={"status": "partially_supported", "documentId": doc_a_id, "search": "recall"},
        headers=headers_a,
    )
    assert combo_res.status_code == 200
    assert combo_res.json()["count"] == 1
    assert combo_res.json()["data"][0]["status"] == "Partially Supported"

    # Non-overlapping status + document returns empty cleanly
    mismatch_res = client.get(
        "/api/evidence",
        params={"status": "Conflicting", "documentId": doc_a_id},
        headers=headers_a,
    )
    assert mismatch_res.status_code == 200
    assert mismatch_res.json() == {"data": [], "count": 0}

    # Unrecognized status value returns clean empty state without error
    unknown_res = client.get(
        "/api/evidence",
        params={"status": "pending_review"},
        headers=headers_a,
    )
    assert unknown_res.status_code == 200
    assert unknown_res.json() == {"data": [], "count": 0}

    # Unauthenticated access rejected with 401
    unauth_res = client.get("/api/evidence", params={"status": "Partially Supported"})
    assert unauth_res.status_code == 401

    # Separate tenant User B cannot see User A's citations across any status filter
    other_rand = uuid.uuid4().hex[:8]
    auth_b = register_verify_and_login(
        client,
        name="Isolated Tenant B",
        email=f"ev_tenant_b_{other_rand}@example.com",
        password="StrongTestPassword99!",
    )
    user_b_id = auth_b["user"]["id"]
    headers_b = {"Authorization": f"Bearer {auth_b['token']}"}
    try:
        for st in ("all", "Supported", "partially_supported", "Partially Supported", "Unsupported", "Conflicting"):
            b_res = client.get("/api/evidence", params={"status": st, "documentId": doc_a_id}, headers=headers_b)
            assert b_res.status_code == 200
            assert b_res.json() == {"data": [], "count": 0}
    finally:
        _cleanup_user(user_b_id)


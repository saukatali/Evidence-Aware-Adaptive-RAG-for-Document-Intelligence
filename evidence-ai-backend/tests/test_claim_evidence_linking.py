import io
import os
import uuid
import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.citation import Citation
from app.rag.claim_verifier import claim_verifier
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


@pytest.fixture
def isolated_user():
    """Creates an isolated test user with guaranteed DB & upload-file teardown."""
    rand = uuid.uuid4().hex[:8]
    email = f"link_test_{rand}@example.com"
    payload = register_verify_and_login(
        client,
        name="Evidence Link Tester",
        email=email,
        password="StrongTestPassword99!",
        institution="Test Lab",
    )
    user_id = payload["user"]["id"]
    headers = {"Authorization": f"Bearer {payload['token']}"}

    yield {"id": user_id, "email": email, "headers": headers}

    # Cleanup uploaded files and database records created during test
    from app.core.config import settings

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


def test_claim_verifier_captures_ordered_citation_refs():
    """T003/US1: Inline [n] markers are captured before stripping and unsupported claims unlink."""
    passages = [
        {
            "chunk": DocumentChunk(
                id="chk-1",
                chunk_index=0,
                content="Reciprocal Rank Fusion merges dense and sparse rankings using constant k=60.",
                page_number=2,
            ),
            "score": 0.92,
            "documentName": "spec.pdf",
        },
        {
            "chunk": DocumentChunk(
                id="chk-2",
                chunk_index=1,
                content="pgvector HNSW stores 768-dimensional vectors inside PostgreSQL.",
                page_number=5,
            ),
            "score": 0.89,
            "documentName": "spec.pdf",
        },
    ]

    answer = (
        "1. Reciprocal Rank Fusion merges dense and sparse rankings with k=60. [1]\n"
        "2. Vector storage combines HNSW indexing and RRF ranking cleanly. [2][1]\n"
        "3. Astronauts planted lunar greenhouse domes on Mars in 1998. [1]"
    )
    claims, _ = claim_verifier.verify_claims(answer, passages)
    assert len(claims) == 3

    # Claim 1 -> [1]
    assert claims[0]["citationRefs"] == ["[1]"]
    assert claims[0]["citation_ref"] == "[1]"
    assert "[1]" not in claims[0]["text"]
    assert claims[0]["evidence_id"] == "chk-1"

    # Claim 2 -> ordered [2], [1]
    assert claims[1]["citationRefs"] == ["[2]", "[1]"]
    assert claims[1]["citation_ref"] == "[2]"
    assert "[2]" not in claims[1]["text"]

    # Claim 3 -> Unsupported -> unlinked
    assert claims[2]["status"] == "Unsupported"
    assert claims[2]["evidence_id"] is None
    assert claims[2]["citation_ref"] is None
    assert claims[2]["citationRefs"] == []


def test_live_prose_claim_evidence_linking(isolated_user):
    """US1: Live POST /api/chat/ask binds claims[].evidenceId and evidenceIds to evidenceList[].id."""
    headers = isolated_user["headers"]
    prose = (
        "EvidenceAI uses PostgreSQL 18 with pgvector HNSW 768-dimensional vectors for semantic retrieval.\n\n"
        "Reciprocal Rank Fusion combines dense cosine similarity and BM25 lexical search with constant k equals 60."
    )
    up_res = client.post(
        "/api/documents/upload",
        files={"file": ("rag_notes.txt", io.BytesIO(prose.encode("utf-8")), "text/plain")},
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    ask_res = client.post(
        "/api/chat/ask",
        json={"question": "How does Reciprocal Rank Fusion combine vectors in PostgreSQL?", "document_id": doc_id},
        headers=headers,
    )
    assert ask_res.status_code == 200
    msg = ask_res.json()["data"]

    evidence_by_id = {ev["id"]: ev for ev in msg["evidenceList"]}
    assert len(evidence_by_id) >= 1
    assert len(msg["claims"]) >= 1

    # Verify additive provenance fields on every EvidenceItemDTO
    for ev in msg["evidenceList"]:
        assert isinstance(ev["page"], int) and ev["page"] >= 1
        assert isinstance(ev["pageNumber"], int) and ev["pageNumber"] >= 1
        assert ev["sheetName"] is None

    # Verify every linked claim binds to persisted Citation.id (NOT DocumentChunk.id)
    linked = [c for c in msg["claims"] if c["status"] != "Unsupported"]
    assert len(linked) >= 1
    for claim in linked:
        assert claim["evidenceId"] in evidence_by_id
        assert claim["evidenceIds"][0] == claim["evidenceId"]
        assert claim["evidence_id"] == claim["evidenceId"]
        assert len(claim["citationRefs"]) >= 1
        for eid in claim["evidenceIds"]:
            assert eid in evidence_by_id


def test_live_spreadsheet_claim_linking_and_numeric_page_fallback(isolated_user):
    """US1: Spreadsheet responses preserve 'Sheet: <name>' in page and numeric pageNumber >= 1."""
    headers = isolated_user["headers"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Lab_Scores"
    ws.append(["Student", "Score", "Attendance (%)"])
    ws.append(["Aarav Patel", 88, 90.0])
    ws.append(["Maya Nair", 94, 86.0])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    up_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "lab_scores.xlsx",
                buf,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    ask_res = client.post(
        "/api/chat/ask",
        json={"question": "What is the average Score?", "document_id": doc_id},
        headers=headers,
    )
    assert ask_res.status_code == 200
    msg = ask_res.json()["data"]

    assert len(msg["evidenceList"]) >= 1
    ev = msg["evidenceList"][0]
    assert ev["page"] == "Sheet: Lab_Scores"
    assert isinstance(ev["pageNumber"], int) and ev["pageNumber"] >= 1
    assert ev["sheetName"] == "Lab_Scores"

    claim = msg["claims"][0]
    assert claim["status"] == "Supported"
    assert claim["evidenceId"] == ev["id"]
    assert claim["evidence_id"] == ev["id"]
    assert ev["id"] in claim["evidenceIds"]
    assert "[1]" in claim["citationRefs"]


def test_historical_session_parity_with_live_response(isolated_user):
    """US2: Reloaded /api/chat/sessions, /history, and /sessions/{id} match live claims & evidenceList."""
    headers = isolated_user["headers"]
    prose = (
        "EvidenceAI uses PostgreSQL pgvector HNSW with 768 dimensions for dense similarity search.\n\n"
        "Reciprocal Rank Fusion uses constant k equals 60 to merge dense and sparse results."
    )
    up_res = client.post(
        "/api/documents/upload",
        files={"file": ("history_test.txt", io.BytesIO(prose.encode("utf-8")), "text/plain")},
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    ask_res = client.post(
        "/api/chat/ask",
        json={"question": "What vector dimension and RRF k constant does EvidenceAI use?", "document_id": doc_id},
        headers=headers,
    )
    assert ask_res.status_code == 200
    live_msg = ask_res.json()["data"]
    chat_id = live_msg["chatId"]

    for endpoint in ("/api/chat/sessions", "/api/chat/history", f"/api/chat/sessions/{chat_id}"):
        res = client.get(endpoint, headers=headers)
        assert res.status_code == 200
        payload = res.json()["data"]
        session = payload if isinstance(payload, dict) else next(s for s in payload if s["id"] == chat_id)
        ai_msgs = [m for m in session["messages"] if m["sender"] == "ai"]
        assert len(ai_msgs) == 1
        hist_msg = ai_msgs[0]

        assert len(hist_msg["claims"]) == len(live_msg["claims"])
        assert [c["evidenceId"] for c in hist_msg["claims"]] == [c["evidenceId"] for c in live_msg["claims"]]
        assert [c["evidenceIds"] for c in hist_msg["claims"]] == [c["evidenceIds"] for c in live_msg["claims"]]
        assert [c["citationRefs"] for c in hist_msg["claims"]] == [c["citationRefs"] for c in live_msg["claims"]]
        assert [c["status"] for c in hist_msg["claims"]] == [c["status"] for c in live_msg["claims"]]
        assert [e["id"] for e in hist_msg["evidenceList"]] == [e["id"] for e in live_msg["evidenceList"]]
        assert all(isinstance(e["pageNumber"], int) and e["pageNumber"] >= 1 for e in hist_msg["evidenceList"])


def test_historical_spreadsheet_session_parity(isolated_user):
    """US2: Reloaded deterministic spreadsheet chat keeps numeric claim and sheet provenance."""
    headers = isolated_user["headers"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Physics_Grades"
    ws.append(["Student", "Marks"])
    ws.append(["Neha", 80])
    ws.append(["Kabir", 100])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    up_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "physics.xlsx",
                buf,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    ask_res = client.post(
        "/api/chat/ask",
        json={"question": "What is the average Marks?", "document_id": doc_id},
        headers=headers,
    )
    assert ask_res.status_code == 200
    live_msg = ask_res.json()["data"]
    chat_id = live_msg["chatId"]

    sess_res = client.get(f"/api/chat/sessions/{chat_id}", headers=headers)
    assert sess_res.status_code == 200
    hist_msg = [m for m in sess_res.json()["data"]["messages"] if m["sender"] == "ai"][0]

    assert hist_msg["claims"][0]["text"] == live_msg["claims"][0]["text"]
    assert hist_msg["claims"][0]["evidenceId"] == live_msg["claims"][0]["evidenceId"]
    assert hist_msg["claims"][0]["evidenceIds"] == live_msg["claims"][0]["evidenceIds"]
    assert hist_msg["claims"][0]["citationRefs"] == live_msg["claims"][0]["citationRefs"]
    assert hist_msg["evidenceList"][0]["page"] == "Sheet: Physics_Grades"
    assert hist_msg["evidenceList"][0]["sheetName"] == "Physics_Grades"
    assert hist_msg["evidenceList"][0]["pageNumber"] >= 1


def test_legacy_one_to_one_citation_record_preserved(isolated_user):
    """US2: Pre-existing legacy 1-to-1 DB records retain custom claim_text and verification_status."""
    headers = isolated_user["headers"]
    user_id = isolated_user["id"]

    up_res = client.post(
        "/api/documents/upload",
        files={"file": ("legacy.txt", io.BytesIO(b"Legacy passage one content.\n\nLegacy passage two content."), "text/plain")},
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    db = SessionLocal()
    try:
        chunk = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).first()
        conv = Conversation(user_id=user_id, document_id=doc_id, title="Legacy Session")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        ai_msg = Message(
            conversation_id=conv.id,
            role="ai",
            content="Legacy overview response referencing legacy sources cleanly.",
            answer_status="answered",
            retrieval_strategy="hybrid_rrf",
        )
        db.add(ai_msg)
        db.commit()
        db.refresh(ai_msg)

        cit1_id = str(uuid.uuid4())
        cit2_id = str(uuid.uuid4())
        cit1 = Citation(
            id=cit1_id,
            message_id=ai_msg.id,
            document_id=doc_id,
            chunk_id=chunk.id if chunk else None,
            citation_index=1,
            citation_ref="[1]",
            claim_text="Legacy claim one substantiated from page one.",
            source_text="Legacy passage one content.",
            page_number=1,
            similarity_score=0.9,
            reranking_score=0.9,
            verification_status="Supported",
        )
        cit2 = Citation(
            id=cit2_id,
            message_id=ai_msg.id,
            document_id=doc_id,
            chunk_id=chunk.id if chunk else None,
            citation_index=2,
            citation_ref="[2]",
            claim_text="Legacy claim two marked partially supported manually.",
            source_text="Legacy passage two content.",
            page_number=2,
            similarity_score=0.75,
            reranking_score=0.75,
            verification_status="Partially Supported",
        )
        db.add_all([cit1, cit2])
        db.commit()
        conv_id = conv.id
    finally:
        db.close()

    sess_res = client.get(f"/api/chat/sessions/{conv_id}", headers=headers)
    assert sess_res.status_code == 200
    msgs = sess_res.json()["data"]["messages"]
    assert len(msgs) == 1
    ai_loaded = msgs[0]

    assert len(ai_loaded["claims"]) == 2
    assert ai_loaded["claims"][0]["evidenceId"] == cit1_id
    assert ai_loaded["claims"][0]["evidenceIds"] == [cit1_id]
    assert ai_loaded["claims"][0]["citationRefs"] == ["[1]"]
    assert ai_loaded["claims"][0]["status"] == "Supported"

    assert ai_loaded["claims"][1]["evidenceId"] == cit2_id
    assert ai_loaded["claims"][1]["evidenceIds"] == [cit2_id]
    assert ai_loaded["claims"][1]["citationRefs"] == ["[2]"]
    assert ai_loaded["claims"][1]["status"] == "Partially Supported"


def test_multi_citation_and_shared_passage_claims_persist_and_reload(isolated_user):
    """US3: Claims citing [1][2] and distinct claims sharing [1] persist & reload without overwrite."""
    headers = isolated_user["headers"]
    user_id = isolated_user["id"]

    up_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "multi_source.txt",
                io.BytesIO(
                    b"PostgreSQL 18 stores HNSW vector indexes across 768 dimensions.\n\n"
                    b"BM25 sparse retrieval scores keyword overlap before Reciprocal Rank Fusion."
                ),
                "text/plain",
            )
        },
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    db = SessionLocal()
    try:
        chunk = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).first()
        from app.services.citation_service import citation_service
        from app.services.chat_service import chat_service

        conv = Conversation(user_id=user_id, document_id=doc_id, title="Multi & Shared Claims")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        passages = [
            {
                "chunk": DocumentChunk(
                    id=chunk.id if chunk else str(uuid.uuid4()),
                    document_id=doc_id,
                    chunk_index=0,
                    content="PostgreSQL 18 stores HNSW vector indexes across 768 dimensions.",
                    page_number=2,
                ),
                "score": 0.94,
                "rerank_score": 0.94,
                "document_id": doc_id,
            },
            {
                "chunk": DocumentChunk(
                    id=chunk.id if chunk else str(uuid.uuid4()),
                    document_id=doc_id,
                    chunk_index=1,
                    content="BM25 sparse retrieval scores keyword overlap before Reciprocal Rank Fusion.",
                    page_number=4,
                ),
                "score": 0.89,
                "rerank_score": 0.89,
                "document_id": doc_id,
            },
        ]

        answer = (
            "1. PostgreSQL HNSW vector indexes combine with BM25 sparse keyword overlap cleanly. [1][2]\n"
            "2. PostgreSQL 18 stores HNSW indexes across 768 dimensions. [1]\n"
            "3. Mars colonies trade ice blocks on Saturn moons in 1995. [99]"
        )
        verified_claims, _ = claim_verifier.verify_claims(answer, passages)
        assert len(verified_claims) == 3

        ai_msg = Message(
            conversation_id=conv.id,
            role="ai",
            content=answer,
            answer_status="answered",
            retrieval_strategy="hybrid_rrf",
        )
        db.add(ai_msg)
        db.commit()
        db.refresh(ai_msg)

        persisted_cits = citation_service.persist_citations(db, ai_msg.id, passages, verified_claims)
        assert len(persisted_cits) == 2
        # Multi-source claim [1][2] kept its claim text on [1] and [2] without being overwritten by [99] Unsupported
        assert persisted_cits[0].verification_status != "Unsupported"
        assert persisted_cits[1].verification_status != "Unsupported"

        bound_live = chat_service._bind_claims_to_citations(verified_claims, persisted_cits)
        cit1_id = str(persisted_cits[0].id)
        cit2_id = str(persisted_cits[1].id)
        assert bound_live[0]["evidenceId"] == cit1_id
        assert bound_live[0]["evidenceIds"] == [cit1_id, cit2_id]
        assert bound_live[0]["citationRefs"] == ["[1]", "[2]"]
        assert bound_live[1]["evidenceId"] == cit1_id
        assert bound_live[1]["evidenceIds"] == [cit1_id]
        assert bound_live[2]["status"] == "Unsupported"
        assert bound_live[2]["evidenceId"] is None
        assert bound_live[2]["evidenceIds"] == []
        assert bound_live[2]["citationRefs"] == []
        conv_id = conv.id
    finally:
        db.close()

    sess_res = client.get(f"/api/chat/sessions/{conv_id}", headers=headers)
    assert sess_res.status_code == 200
    reloaded = sess_res.json()["data"]["messages"][0]
    assert len(reloaded["claims"]) == 3
    assert reloaded["claims"][0]["evidenceId"] == cit1_id
    assert reloaded["claims"][0]["evidenceIds"] == [cit1_id, cit2_id]
    assert reloaded["claims"][0]["citationRefs"] == ["[1]", "[2]"]
    assert reloaded["claims"][1]["evidenceId"] == cit1_id
    assert reloaded["claims"][2]["status"] == "Unsupported"
    assert reloaded["claims"][2]["evidenceId"] is None
    assert reloaded["claims"][2]["evidenceIds"] == []


def test_conversational_deleted_doc_and_all_four_statuses(isolated_user):
    """US3: Covers greetings, chunk/document deletion fallbacks, and all 4 verification statuses."""
    headers = isolated_user["headers"]
    user_id = isolated_user["id"]

    # 1. Conversational greeting -> clean casual message without synthetic claim/Supported clutter
    hi_res = client.post("/api/chat/ask", json={"question": "Hello!"}, headers=headers)
    assert hi_res.status_code == 200
    hi_msg = hi_res.json()["data"]
    assert hi_msg["evidenceList"] == []
    assert hi_msg["claims"] == []
    assert hi_msg["messageType"] == "casual"
    assert hi_msg["showVerification"] is False

    hi_hist = client.get(f"/api/chat/sessions/{hi_msg['chatId']}", headers=headers)
    assert hi_hist.status_code == 200
    hi_loaded = [m for m in hi_hist.json()["data"]["messages"] if m["sender"] == "ai"][0]
    assert hi_loaded["claims"] == []
    assert hi_loaded["evidenceList"] == []
    assert hi_loaded["messageType"] == "casual"
    assert hi_loaded["showVerification"] is False

    # 2. All 4 statuses preserved + deletion resilience
    up_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "four_statuses.txt",
                io.BytesIO(
                    b"EvidenceAI enforces pgvector cosine similarity thresholds to reject unverified claims."
                ),
                "text/plain",
            )
        },
        headers=headers,
    )
    assert up_res.status_code == 201
    doc_id = up_res.json()["data"]["id"]

    db = SessionLocal()
    try:
        chunk = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).first()
        from app.services.citation_service import citation_service

        conv = Conversation(user_id=user_id, document_id=doc_id, title="Four Statuses")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        passages = [
            {
                "chunk": chunk,
                "score": 0.95,
                "rerank_score": 0.95,
                "document_id": doc_id,
            }
        ]
        answer = (
            "1. EvidenceAI enforces pgvector cosine similarity thresholds to reject unverified claims. [1]\n"
            "2. EvidenceAI uses pgvector cosine similarity achieving 99.5% precision always. [1]\n"
            "3. EvidenceAI never enforces pgvector cosine similarity thresholds to reject claims. [1]\n"
            "4. Submarines navigate Pacific trenches using titanium hulls daily. [1]"
        )
        claims, _ = claim_verifier.verify_claims(answer, passages)
        assert [c["status"] for c in claims] == [
            "Supported",
            "Partially Supported",
            "Conflicting",
            "Unsupported",
        ]

        ai_msg = Message(
            conversation_id=conv.id,
            role="ai",
            content=answer,
            answer_status="answered",
            retrieval_strategy="hybrid_rrf",
        )
        db.add(ai_msg)
        db.commit()
        db.refresh(ai_msg)

        citation_service.persist_citations(db, ai_msg.id, passages, claims)
        conv_id = conv.id
    finally:
        db.close()

    # Check all 4 statuses survive history reload and Supported/Partially/Conflicting link while Unsupported is null
    s_res = client.get(f"/api/chat/sessions/{conv_id}", headers=headers)
    assert s_res.status_code == 200
    loaded = s_res.json()["data"]["messages"][0]
    assert [c["status"] for c in loaded["claims"]] == [
        "Supported",
        "Partially Supported",
        "Conflicting",
        "Unsupported",
    ]
    cit_id = loaded["evidenceList"][0]["id"]
    assert loaded["claims"][0]["evidenceId"] == cit_id
    assert loaded["claims"][1]["evidenceId"] == cit_id
    assert loaded["claims"][2]["evidenceId"] == cit_id
    assert loaded["claims"][3]["evidenceId"] is None
    assert loaded["claims"][3]["evidenceIds"] == []

    # Delete source chunk only -> chunkId becomes None, session loads cleanly
    db = SessionLocal()
    try:
        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).delete()
        db.commit()
    finally:
        db.close()

    chunk_del_res = client.get(f"/api/chat/sessions/{conv_id}", headers=headers)
    assert chunk_del_res.status_code == 200
    chunk_del_msg = chunk_del_res.json()["data"]["messages"][0]
    assert chunk_del_msg["evidenceList"][0]["chunkId"] is None
    assert chunk_del_msg["claims"][0]["evidenceId"] == cit_id

    # Delete entire source document -> citations cascade, claims remain safely unlinked for unavailable card
    del_doc_res = client.delete(f"/api/documents/{doc_id}", headers=headers)
    assert del_doc_res.status_code == 200
    doc_del_res = client.get(f"/api/chat/sessions/{conv_id}", headers=headers)
    assert doc_del_res.status_code == 200
    doc_del_msg = doc_del_res.json()["data"]["messages"][0]
    assert doc_del_msg["evidenceList"] == []
    assert len(doc_del_msg["claims"]) >= 1
    assert all(c["evidenceId"] is None for c in doc_del_msg["claims"])



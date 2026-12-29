import io
import os
import uuid
import pytest
from pptx import Presentation
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.database.connection import SessionLocal
from app.models.document import Document
from app.models.retrieval_log import RetrievalLog
from app.models.user import User
from app.rag.query_analyzer import query_analyzer
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


@pytest.fixture
def isolated_chat_user():
    rand = uuid.uuid4().hex[:8]
    email = f"conv_test_{rand}@example.com"
    payload = register_verify_and_login(
        client,
        name=f"Chat Tester {rand}",
        email=email,
        password="StrongTestPassword99!",
        institution="EvidenceAI QA",
    )
    user_id = payload["user"]["id"]
    headers = {"Authorization": f"Bearer {payload['token']}"}

    yield {"id": user_id, "email": email, "headers": headers}

    db = SessionLocal()
    try:
        for doc in db.query(Document).filter(Document.user_id == user_id).all():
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
        user = db.get(User, user_id)
        if user:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def _build_test_pptx() -> io.BytesIO:
    prs = Presentation()
    slides_content = [
        ("Adaptive RAG Architecture Overview", "SAGE-RAG organizes presentations slide by slide with provenance."),
        ("Hybrid Retrieval Mechanism", "Hybrid retrieval merges pgvector cosine embeddings with BM25 lexical search using RRF."),
        ("Embedding Storage Contract", "PostgreSQL pgvector stores uniform 768-dimensional semantic vectors."),
        ("Claim Verification Engine", "Every generated sentence is classified into Supported, Partially Supported, Unsupported, or Conflicting."),
        ("Grounded Citation Traceability", "Citations link directly back to source slides, bounding boxes, and speaker notes."),
    ]
    layout = prs.slide_layouts[1]
    for title, body in slides_content:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    return buf


def test_query_analyzer_message_type_classification():
    # Casual greetings and small talk
    for casual_q in ("Hi", "Hello!", "Hey", "How are you?", "Thank you", "Thanks!", "Good morning", "Bye"):
        res = query_analyzer.analyze(casual_q)
        assert res["message_type"] == "casual", f"Expected casual for {casual_q}"
        assert res["requires_retrieval"] is False
        assert res["requires_verification"] is False

    # Mixed greetings with real commands must NOT collapse into casual
    mixed = query_analyzer.analyze("Hi, compare slide 2 and slide 5.")
    assert mixed["message_type"] == "research"
    assert mixed["requires_retrieval"] is True

    # Test Case 7 & 8: general knowledge vs explicit document request
    gk = query_analyzer.analyze("What is hybrid retrieval?", has_selected_docs=False)
    assert gk["message_type"] == "general_knowledge"
    assert gk["requires_retrieval"] is False

    doc_q = query_analyzer.analyze("Does my document mention hybrid retrieval?", has_selected_docs=False)
    assert doc_q["message_type"] == "document_qa"
    assert doc_q["requires_retrieval"] is True

    scoped_q = query_analyzer.analyze("What is hybrid retrieval?", has_selected_docs=True)
    assert scoped_q["message_type"] == "document_qa"
    assert scoped_q["requires_retrieval"] is True


def test_end_to_end_eight_conversational_and_grounded_scenarios(isolated_chat_user):
    headers = isolated_chat_user["headers"]
    user_id = isolated_chat_user["id"]

    # Upload a 5-slide PPTX for document/slide/summary tests
    pptx_buf = _build_test_pptx()
    up_res = client.post(
        "/api/documents/upload",
        files={
            "file": (
                "rag_presentation.pptx",
                pptx_buf,
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
        headers=headers,
    )
    assert up_res.status_code == 201, up_res.text
    ppt_id = up_res.json()["data"]["id"]

    db = SessionLocal()
    try:
        initial_logs = db.query(RetrievalLog).filter(RetrievalLog.user_id == user_id).count()
    finally:
        db.close()

    # Scenarios 1-3: Casual conversation skips retrieval & claim verification
    for casual_prompt, expected_sub in [
        ("Hi", "hello"),
        ("How are you?", "thank"),
        ("Thank you", "welcome"),
    ]:
        res = client.post("/api/chat/ask", json={"question": casual_prompt}, headers=headers)
        assert res.status_code == 200
        data = res.json()["data"]
        assert data["messageType"] == "casual"
        assert data["showVerification"] is False
        assert data["claims"] == []
        assert data["evidenceList"] == []
        assert data["followUpQuestions"] == []
        assert data["retrievalDiagnostics"] is None
        assert expected_sub in data["text"].lower()

        # Reload session history confirms zero synthetic claims persisted or reconstructed
        hist = client.get(f"/api/chat/sessions/{data['chatId']}", headers=headers).json()["data"]
        last_ai = [m for m in hist["messages"] if m["sender"] == "ai"][-1]
        assert last_ai["messageType"] == "casual"
        assert last_ai["showVerification"] is False
        assert last_ai["claims"] == []
        assert last_ai["evidenceList"] == []

    # Verify casual turns did NOT pollute RetrievalLog
    db = SessionLocal()
    try:
        after_casual_logs = db.query(RetrievalLog).filter(RetrievalLog.user_id == user_id).count()
        assert after_casual_logs == initial_logs
    finally:
        db.close()

    # Scenario 7a: General knowledge question without document context selected
    gk_res = client.post(
        "/api/chat/ask",
        json={"question": "What is hybrid retrieval?"},
        headers=headers,
    )
    assert gk_res.status_code == 200
    gk_data = gk_res.json()["data"]
    assert gk_data["messageType"] == "general_knowledge"
    assert gk_data["showVerification"] is False
    assert gk_data["claims"] == []
    assert gk_data["evidenceList"] == []

    # Reload general_knowledge history also avoids fake Unsupported claims
    gk_hist = client.get(f"/api/chat/sessions/{gk_data['chatId']}", headers=headers).json()["data"]
    gk_ai = [m for m in gk_hist["messages"] if m["sender"] == "ai"][-1]
    assert gk_ai["messageType"] == "general_knowledge"
    assert gk_ai["claims"] == []

    # Scenario 7b: Same query WITH explicit document context requested triggers grounded RAG
    scoped_res = client.post(
        "/api/chat/ask",
        json={"question": "What is hybrid retrieval?", "document_id": ppt_id},
        headers=headers,
    )
    assert scoped_res.status_code == 200
    scoped_data = scoped_res.json()["data"]
    assert scoped_data["messageType"] == "document_qa"
    assert len(scoped_data["evidenceList"]) >= 1
    assert len(scoped_data["claims"]) >= 1

    # Scenario 4: Main topic of uploaded PPT -> SAGE-RAG with slide citations & claims
    ppt_topic_res = client.post(
        "/api/chat/ask",
        json={"question": "What is the main topic of my uploaded PPT?"},
        headers=headers,
    )
    assert ppt_topic_res.status_code == 200
    ppt_topic = ppt_topic_res.json()["data"]
    assert ppt_topic["messageType"] == "research"
    assert ppt_topic["showVerification"] is True
    assert len(ppt_topic["evidenceList"]) >= 1
    assert len(ppt_topic["claims"]) >= 1

    # Scenario 5: Compare slide 2 and slide 5 -> slide citations preserved
    comp_res = client.post(
        "/api/chat/ask",
        json={"question": "Compare slide 2 and slide 5.", "document_id": ppt_id},
        headers=headers,
    )
    assert comp_res.status_code == 200
    comp_data = comp_res.json()["data"]
    assert comp_data["messageType"] == "research"
    cited_slides = {e.get("slideNumber") for e in comp_data["evidenceList"]}
    assert 2 in cited_slides or 5 in cited_slides
    assert len(comp_data["claims"]) >= 1

    # Scenario 6: Summarize this document
    sum_res = client.post(
        "/api/chat/ask",
        json={"question": "Summarize this document.", "document_id": ppt_id},
        headers=headers,
    )
    assert sum_res.status_code == 200
    sum_data = sum_res.json()["data"]
    assert sum_data["messageType"] == "research"
    assert len(sum_data["evidenceList"]) >= 1
    assert len(sum_data["claims"]) >= 1

    # Scenario 8: Explicit document inquiry ("Does my document mention hybrid retrieval?")
    mention_res = client.post(
        "/api/chat/ask",
        json={"question": "Does my document mention hybrid retrieval?"},
        headers=headers,
    )
    assert mention_res.status_code == 200
    mention_data = mention_res.json()["data"]
    assert mention_data["messageType"] == "document_qa"
    assert mention_data["showVerification"] is True
    assert len(mention_data["evidenceList"]) >= 1
    assert len(mention_data["claims"]) >= 1


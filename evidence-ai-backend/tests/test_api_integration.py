import io
import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def test_full_rag_application_lifecycle():
    # 1. Register User
    uid = str(uuid.uuid4())[:8]
    email = f"lead_researcher_{uid}@evidenceai.io"
    password = "MasterPassword99!"
    auth_data = register_verify_and_login(
        client,
        name="Dr. Sarah Lin",
        email=email,
        password=password,
        institution="MCA AI Lab",
    )
    token = auth_data["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Upload Document
    doc_text = (
        "Evidence-Aware Adaptive RAG implements Reciprocal Rank Fusion with a k constant of 60. "
        "The system evaluates evidence sufficiency before generation to prevent hallucinations. "
        "If evidence confidence falls below the strict verification threshold, the model reliably abstains. "
        "Claim-level NLI verification classifies statements into Supported, Partially Supported, or Conflicting."
    )
    files = {
        "file": ("adaptive_rag_spec.txt", io.BytesIO(doc_text.encode("utf-8")), "text/plain")
    }
    upload_res = client.post("/api/documents/upload", files=files, headers=headers)
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["data"]["id"]

    # 3. Ask In-Domain Question
    ask_payload = {
        "question": "What is the Reciprocal Rank Fusion k constant and why does the system evaluate sufficiency?",
        "document_id": doc_id
    }
    ask_res = client.post("/api/chat/ask", json=ask_payload, headers=headers)
    assert ask_res.status_code == 200
    ai_msg = ask_res.json()["data"]
    assert ai_msg["sender"] == "ai"
    assert len(ai_msg["claims"]) >= 1
    assert len(ai_msg["evidenceList"]) >= 1
    # Verify citation attributes
    first_ev = ai_msg["evidenceList"][0]
    assert first_ev["citationRef"] == "[1]"
    assert first_ev["page"] >= 1
    assert "Reciprocal Rank Fusion" in first_ev["passage"]
    chat_id = ai_msg["chatId"]

    # 4. Check Chat History
    hist_res = client.get("/api/chat/history", headers=headers)
    assert hist_res.status_code == 200
    sessions = hist_res.json()["data"]
    assert len(sessions) >= 1
    assert any(s["id"] == chat_id for s in sessions)

    # 5. Check Single Session Details
    sess_res = client.get(f"/api/chat/sessions/{chat_id}", headers=headers)
    assert sess_res.status_code == 200
    sess_data = sess_res.json()["data"]
    assert len(sess_data["messages"]) == 2  # user msg + ai msg

    # 6. Check Evidence Registry
    ev_res = client.get("/api/evidence", headers=headers)
    assert ev_res.status_code == 200
    ev_data = ev_res.json()
    assert ev_data["count"] >= 1
    assert any(e["documentId"] == doc_id for e in ev_data["data"])
    citation_id = ev_data["data"][0]["id"]

    # 7. Check Citation Deep Link
    cit_res = client.get(f"/api/citations/{citation_id}", headers=headers)
    assert cit_res.status_code == 200
    assert cit_res.json()["data"]["id"] == citation_id

    # 8. Check Analytics
    analytics_res = client.get("/api/analytics", headers=headers)
    assert analytics_res.status_code == 200
    analytics_data = analytics_res.json()["data"]
    assert "totalDocuments" in analytics_data
    assert "totalQuestions" in analytics_data
    assert "evidenceCoverage" in analytics_data
    assert "verificationDistribution" in analytics_data
    assert "retrievalComparison" in analytics_data

    # 9. Test Evidence-Based Abstention on completely ungrounded question
    abstain_payload = {
        "question": "What is the average surface temperature of Proxima Centauri b in Kelvin?",
        "document_id": doc_id,
        "chat_id": chat_id
    }
    abs_res = client.post("/api/chat/ask", json=abstain_payload, headers=headers)
    assert abs_res.status_code == 200
    abs_msg = abs_res.json()["data"]
    # Check that abstention was triggered
    assert (
        "insufficient" in abs_msg["text"].lower()
        or "abstain" in abs_msg["text"].lower()
        or "sufficient supporting evidence" in abs_msg["text"].lower()
    )


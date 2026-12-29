from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token
from app.database.connection import SessionLocal
from app.models.user import User

client = TestClient(app)


def test_chat_cors_preflight():
    res = client.options(
        "/api/chat/ask",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        }
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert res.headers.get("access-control-allow-credentials") == "true"


def test_chat_cors_error_response():
    res = client.get(
        "/api/chat/sessions",
        headers={"Origin": "http://localhost:5173"}
    )
    assert res.status_code == 401
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert res.headers.get("access-control-allow-credentials") == "true"


def test_chat_sessions_and_ask_flow():
    db = SessionLocal()
    try:
        user = db.query(User).first()
        token = create_access_token(user.id)
        headers = {
            "Authorization": f"Bearer {token}",
            "Origin": "http://localhost:5173"
        }

        # 1. Fetch sessions
        res = client.get("/api/chat/sessions", headers=headers)
        assert res.status_code == 200
        assert "data" in res.json()

        # 2. Ask question without document_id (cross-corpus)
        ask_res = client.post(
            "/api/chat/ask",
            json={"question": "What is the hybrid retrieval mechanism?"},
            headers=headers
        )
        assert ask_res.status_code == 200
        data = ask_res.json()["data"]
        assert "text" in data
        assert "chatId" in data
        chat_id = data["chatId"]

        # 3. Ask question with invalid document_id (should not crash with foreign key violation)
        invalid_doc_res = client.post(
            "/api/chat/ask",
            json={"chat_id": chat_id, "question": "Explain ranking fusion", "document_id": "non-existent-doc"},
            headers=headers
        )
        assert invalid_doc_res.status_code == 200

        # 4. Fetch specific session
        session_res = client.get(f"/api/chat/sessions/{chat_id}", headers=headers)
        assert session_res.status_code == 200
        assert len(session_res.json()["data"]["messages"]) >= 2
    finally:
        db.close()


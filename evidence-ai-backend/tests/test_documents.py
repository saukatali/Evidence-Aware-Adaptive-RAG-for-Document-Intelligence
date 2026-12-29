import io
import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def test_document_ingestion_and_management():
    # 1. Register and get token
    random_str = str(uuid.uuid4())[:8]
    email = f"doc_tester_{random_str}@example.com"
    auth_data = register_verify_and_login(client, name="Doc Tester", email=email, password="Password123!")
    token = auth_data["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Upload a sample document (TXT)
    sample_text = (
        "Evidence-Aware Adaptive RAG is an advanced architecture designed to enhance document intelligence. "
        "It achieves this by combining dense vector similarity with sparse BM25 keyword retrieval. "
        "Furthermore, claim-level verification is enforced to ensure that every assertion made by the model "
        "is strictly substantiated by extracted evidence passages. This drastically reduces hallucination."
    )
    file_bytes = sample_text.encode("utf-8")
    files = {
        "file": ("rag_overview.txt", io.BytesIO(file_bytes), "text/plain")
    }

    upload_res = client.post("/api/documents/upload", files=files, headers=headers)
    assert upload_res.status_code == 201, f"Upload failed: {upload_res.text}"
    doc_data = upload_res.json()["data"]
    assert doc_data["title"] == "rag_overview.txt"
    assert doc_data["status"] == "Indexed"
    assert doc_data["chunks"] >= 1
    doc_id = doc_data["id"]

    # 3. List documents
    list_res = client.get("/api/documents", headers=headers)
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["count"] >= 1
    assert any(d["id"] == doc_id for d in list_data["data"])

    # 4. Search documents
    search_res = client.get("/api/documents?search=rag_overview", headers=headers)
    assert search_res.status_code == 200
    assert len(search_res.json()["data"]) == 1

    # 5. Get document by ID
    get_res = client.get(f"/api/documents/{doc_id}", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["data"]["id"] == doc_id

    # 6. Get document chunks
    chunks_res = client.get(f"/api/documents/{doc_id}/chunks", headers=headers)
    assert chunks_res.status_code == 200
    chunks_data = chunks_res.json()
    assert chunks_data["count"] >= 1
    first_chunk = chunks_data["data"][0]
    assert "Evidence-Aware Adaptive RAG" in first_chunk["content"]
    assert first_chunk["page_number"] == 1

    # 7. Download original document file
    file_res = client.get(f"/api/documents/{doc_id}/file", headers=headers)
    assert file_res.status_code == 200
    assert b"Evidence-Aware Adaptive RAG" in file_res.content

    # 8. Delete document
    del_res = client.delete(f"/api/documents/{doc_id}", headers=headers)
    assert del_res.status_code == 200

    # 9. Verify document is gone
    get_after_del = client.get(f"/api/documents/{doc_id}", headers=headers)
    assert get_after_del.status_code == 404


def test_invalid_and_empty_document_handling():
    # Register test user
    random_str = str(uuid.uuid4())[:8]
    email = f"validation_tester_{random_str}@example.com"
    auth_data = register_verify_and_login(client, name="Val Tester", email=email, password="Password123!")
    token = auth_data["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Invalid file extension (.exe)
    invalid_file = {
        "file": ("malicious.exe", io.BytesIO(b"MZ12345"), "application/octet-stream")
    }
    inv_res = client.post("/api/documents/upload", files=invalid_file, headers=headers)
    assert inv_res.status_code == 422
    assert "Unsupported file extension" in inv_res.text

    # 2. Empty document (0 readable characters)
    empty_txt = {
        "file": ("empty.txt", io.BytesIO(b"   \n\n\t  "), "text/plain")
    }
    empty_res = client.post("/api/documents/upload", files=empty_txt, headers=headers)
    assert empty_res.status_code == 422
    assert "contains no readable text" in empty_res.text or "empty" in empty_res.text.lower()

    # 3. Valid multi-page PDF ingestion using PyMuPDF
    import pymupdf as fitz
    pdf_doc = fitz.open()
    # Page 1
    page1 = pdf_doc.new_page()
    page1.insert_text((50, 72), "Chapter 1: EvidenceAI System Architecture and Hybrid Vector Search.")
    # Page 2
    page2 = pdf_doc.new_page()
    page2.insert_text((50, 72), "Chapter 2: Claim-Level Verification and Grounded Citations Protocol.")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    pdf_upload = {
        "file": ("test_multipage.pdf", io.BytesIO(pdf_bytes), "application/pdf")
    }
    pdf_res = client.post("/api/documents/upload", files=pdf_upload, headers=headers)
    assert pdf_res.status_code == 201
    pdf_data = pdf_res.json()["data"]
    assert pdf_data["pages"] == 2
    assert pdf_data["status"] == "Indexed"
    assert pdf_data["chunks"] >= 2



import os
import io
import uuid
import pytest
import pymupdf as fitz
import docx
import openpyxl
import xlwt
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.citation import Citation
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def test_e2e_authentication_and_security():
    """
    1. Authentication & Security:
       - User Registration
       - Duplicate email rejection (422)
       - Invalid password login rejection (401)
       - Token creation and Bearer authorization
       - Unauthorized endpoint access rejection (401)
    """
    rand = uuid.uuid4().hex[:6]
    email = f"e2e_user_{rand}@example.com"
    password = "SecurePassword123!"

    # 1. Register + verify OTP + login User A
    reg_data = register_verify_and_login(client, name="E2E Auditor A", email=email, password=password)
    assert "token" in reg_data
    token_a = reg_data["token"]
    user_a = reg_data["user"]
    assert user_a["email"] == email

    # 2. Reject duplicate registration
    dup_res = client.post(
        "/api/auth/register",
        json={"name": "Duplicate User", "email": email, "password": password}
    )
    assert dup_res.status_code == 422

    # 3. Reject invalid login credentials
    bad_login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"}
    )
    assert bad_login.status_code == 401

    # 4. Successful login
    login_res = client.post(
        "/api/auth/login",
        json={"email": email, "password": password}
    )
    assert login_res.status_code == 200
    assert "access_token" in login_res.json()

    # 5. Unauthorized access rejection without Bearer
    unauth_res = client.get("/api/documents")
    assert unauth_res.status_code == 401

    # 6. Unauthorized access rejection with malformed Bearer
    bad_token_res = client.get("/api/documents", headers={"Authorization": "Bearer invalid_garbage_token"})
    assert bad_token_res.status_code == 401


def test_e2e_all_six_formats_upload_and_indexing():
    """
    2. Upload, Extraction, Chunking & Indexing for all 6 formats:
       - .pdf
       - .txt (with UTF-8 BOM)
       - .docx (with table)
       - .doc (legacy format)
       - .xlsx (multi-sheet with numerical metrics)
       - .xls (binary Excel spreadsheet)
    """
    rand = uuid.uuid4().hex[:6]
    email = f"e2e_ingest_{rand}@example.com"
    reg = register_verify_and_login(client, name="Ingest Tester", email=email, password="Password123!")
    headers = {"Authorization": f"Bearer {reg['token']}"}

    # 1. Upload PDF
    pdf_io = io.BytesIO()
    doc_pdf = fitz.open()
    p1 = doc_pdf.new_page()
    p1.insert_text((50, 72), "EvidenceAI PDF Document: High-assurance verification with Reciprocal Rank Fusion.")
    p2 = doc_pdf.new_page()
    p2.insert_text((50, 72), "Section 2: Dense vectors are indexed using native PostgreSQL HNSW cosine indices.")
    pdf_io.write(doc_pdf.tobytes())
    doc_pdf.close()
    pdf_io.seek(0)
    pdf_res = client.post("/api/documents/upload", files={"file": ("test_doc.pdf", pdf_io, "application/pdf")}, headers=headers)
    assert pdf_res.status_code == 201
    assert pdf_res.json()["data"]["status"] == "Indexed"
    assert pdf_res.json()["data"]["chunks"] >= 2
    pdf_doc_id = pdf_res.json()["data"]["id"]

    # 2. Upload TXT (with UTF-8 BOM)
    txt_bytes = b'\xef\xbb\xbfEvidenceAI TXT Document: Automated claim-to-passage alignment detects ungrounded assertions.'
    txt_res = client.post("/api/documents/upload", files={"file": ("test_doc.txt", io.BytesIO(txt_bytes), "text/plain")}, headers=headers)
    assert txt_res.status_code == 201
    assert txt_res.json()["data"]["status"] == "Indexed"
    txt_doc_id = txt_res.json()["data"]["id"]

    # 3. Upload DOCX (with table)
    docx_io = io.BytesIO()
    doc_w = docx.Document()
    doc_w.add_heading("Deep Document Intelligence", level=1)
    doc_w.add_paragraph("Neural reranking dynamically refines candidate passages.")
    tbl = doc_w.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Metric"
    tbl.cell(0, 1).text = "Value"
    tbl.cell(1, 0).text = "Faithfulness"
    tbl.cell(1, 1).text = "98.5%"
    doc_w.save(docx_io)
    docx_io.seek(0)
    docx_res = client.post("/api/documents/upload", files={"file": ("test_doc.docx", docx_io, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=headers)
    assert docx_res.status_code == 201
    assert docx_res.json()["data"]["status"] == "Indexed"
    docx_doc_id = docx_res.json()["data"]["id"]

    # 4. Upload DOC (legacy word fallback)
    doc_bytes = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32 + b"EvidenceAI Legacy DOC Document for testing OLE binary stream extraction."
    doc_res = client.post("/api/documents/upload", files={"file": ("test_doc.doc", io.BytesIO(doc_bytes), "application/msword")}, headers=headers)
    assert doc_res.status_code == 201
    assert doc_res.json()["data"]["status"] == "Indexed"
    doc_legacy_id = doc_res.json()["data"]["id"]

    # 5. Upload XLSX (multi-sheet with numeric data)
    xlsx_io = io.BytesIO()
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Engineering_Metrics"
    ws1.append(["Module", "Test Coverage (%)", "Latency (ms)", "Bugs Resolved"])
    ws1.append(["Retriever", 96.0, 120, 14])
    ws1.append(["Reranker", 92.5, 45, 8])
    ws1.append(["Verifier", 98.0, 80, 22])
    ws1.append(["Orchestrator", 94.0, 25, 12])
    wb.save(xlsx_io)
    xlsx_io.seek(0)
    xlsx_res = client.post("/api/documents/upload", files={"file": ("metrics.xlsx", xlsx_io, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, headers=headers)
    assert xlsx_res.status_code == 201
    assert xlsx_res.json()["data"]["status"] == "Indexed"
    xlsx_doc_id = xlsx_res.json()["data"]["id"]

    # 6. Upload XLS (via xlwt)
    xls_io = io.BytesIO()
    wb_xls = xlwt.Workbook()
    ws_xls = wb_xls.add_sheet("Sales")
    ws_xls.write(0, 0, "Quarter")
    ws_xls.write(0, 1, "Revenue")
    ws_xls.write(1, 0, "Q1")
    ws_xls.write(1, 1, 50000)
    wb_xls.save(xls_io)
    xls_io.seek(0)
    xls_res = client.post("/api/documents/upload", files={"file": ("sales.xls", xls_io, "application/vnd.ms-excel")}, headers=headers)
    assert xls_res.status_code == 201
    assert xls_res.json()["data"]["status"] == "Indexed"
    xls_doc_id = xls_res.json()["data"]["id"]

    # Verify all 6 documents appear in GET /api/documents
    docs_list = client.get("/api/documents", headers=headers)
    assert docs_list.status_code == 200
    assert docs_list.json()["count"] == 6

    # Verify chunks inspection for PDF
    chunks_res = client.get(f"/api/documents/{pdf_doc_id}/chunks", headers=headers)
    assert chunks_res.status_code == 200
    assert len(chunks_res.json()["data"]) >= 2
    assert chunks_res.json()["data"][0]["page_number"] == 1

    # Verify original file download streaming
    file_stream = client.get(f"/api/documents/{pdf_doc_id}/file", headers=headers)
    assert file_stream.status_code == 200
    assert file_stream.headers["content-type"] == "application/pdf"
    assert len(file_stream.content) > 0


def test_e2e_rag_queries_and_evidence_citations():
    """
    3. Complete RAG Query Testing:
       - Simple query targeting specific doc
       - Complex multi-aspect query across all documents
       - Follow-up query in existing conversation session
       - Deterministic spreadsheet arithmetic (average, max, threshold)
       - Abstention query on absent information
       - Evidence verification statuses & sheet provenance
    """
    rand = uuid.uuid4().hex[:6]
    email = f"e2e_rag_{rand}@example.com"
    reg = register_verify_and_login(client, name="RAG Evaluator", email=email, password="Password123!")
    token = reg["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Upload Test Knowledge Document (TXT)
    corpus_text = (
        "EvidenceAI Architectural Principles:\n"
        "1. The vector index uses native PostgreSQL pgvector with 768 dimensions.\n"
        "2. Dense retrieval is coupled with sparse BM25 via Reciprocal Rank Fusion (k=60).\n"
        "3. Every factual claim generated undergoes automated claim-level NLI verification.\n"
        "4. When evidence confidence falls below 0.28, the system activates evidence-based abstention."
    )
    doc_res = client.post(
        "/api/documents/upload",
        files={"file": ("architecture_spec.txt", io.BytesIO(corpus_text.encode("utf-8")), "text/plain")},
        headers=headers
    )
    assert doc_res.status_code == 201
    doc_id = doc_res.json()["data"]["id"]

    # Upload Test Spreadsheet (XLSX)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Student_Exam"
    ws.append(["Student", "Subject", "Score", "Attendance (%)"])
    ws.append(["Rohan Mehta", "Physics", 92, 85.0])
    ws.append(["Ananya Sen", "Physics", 96, 91.0])
    ws.append(["Dev Sharma", "Physics", 78, 64.0])
    ws.append(["Isha Verma", "Physics", 84, 73.0])
    xlsx_io = io.BytesIO()
    wb.save(xlsx_io)
    xlsx_io.seek(0)
    sheet_res = client.post(
        "/api/documents/upload",
        files={"file": ("grades.xlsx", xlsx_io, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers
    )
    assert sheet_res.status_code == 201
    sheet_doc_id = sheet_res.json()["data"]["id"]

    # --- Scenario 1: Simple Factual Query ---
    q1_res = client.post(
        "/api/chat/ask",
        json={"question": "What is the vector dimension in pgvector?", "document_id": doc_id},
        headers=headers
    )
    assert q1_res.status_code == 200
    q1_data = q1_res.json()["data"]
    assert q1_data["sender"] == "ai"
    assert "768" in q1_data["text"]
    assert len(q1_data["evidenceList"]) >= 1
    assert q1_data["evidenceList"][0]["status"] == "Supported"
    chat_id = q1_data["chatId"]

    # --- Scenario 2: Follow-up Query in Same Chat Session ---
    q2_res = client.post(
        "/api/chat/ask",
        json={"question": "What value of k is used for Reciprocal Rank Fusion?", "conversation_id": chat_id, "document_id": doc_id},
        headers=headers
    )
    assert q2_res.status_code == 200
    q2_data = q2_res.json()["data"]
    assert q2_data["chatId"] == chat_id
    assert "60" in q2_data["text"]

    # --- Scenario 3: Multi-Document Query across Entire User Repository ---
    q3_res = client.post(
        "/api/chat/ask",
        json={"question": "What are the architectural principles of EvidenceAI?", "document_id": None},
        headers=headers
    )
    assert q3_res.status_code == 200
    assert len(q3_res.json()["data"]["evidenceList"]) >= 1

    # --- Scenario 4: Deterministic Spreadsheet Numerical Questions ---
    # 4a. Average Attendance: (85 + 91 + 64 + 73) / 4 = 313 / 4 = 78.25%
    avg_res = client.post(
        "/api/chat/ask",
        json={"question": "What is the average Attendance (%)?", "document_id": sheet_doc_id},
        headers=headers
    )
    assert avg_res.status_code == 200
    assert "78.25" in avg_res.json()["data"]["text"]
    assert avg_res.json()["data"]["claims"][0]["status"] == "Supported"
    assert "Sheet: Student_Exam" in avg_res.json()["data"]["evidenceList"][0]["page"]

    # 4b. Maximum Score: 96 (Ananya Sen)
    max_res = client.post(
        "/api/chat/ask",
        json={"question": "Which student has the highest Score?", "document_id": sheet_doc_id},
        headers=headers
    )
    assert max_res.status_code == 200
    assert "96" in max_res.json()["data"]["text"]
    assert "Ananya Sen" in max_res.json()["data"]["text"]

    # 4c. Threshold Filter: Attendance below 75% -> Dev Sharma (64.0) & Isha Verma (73.0)
    filter_res = client.post(
        "/api/chat/ask",
        json={"question": "Show all records with Attendance below 75%", "document_id": sheet_doc_id},
        headers=headers
    )
    assert filter_res.status_code == 200
    assert "2 record(s)" in filter_res.json()["data"]["text"]
    assert "Dev Sharma" in filter_res.json()["data"]["text"]

    # --- Scenario 5: Evidence-Based Abstention ---
    # Query about completely unrelated domain not present in documents
    abs_res = client.post(
        "/api/chat/ask",
        json={"question": "What was the quarterly revenue of SpaceX in 2012?", "document_id": doc_id},
        headers=headers
    )
    assert abs_res.status_code == 200
    assert (
        "abstain" in abs_res.json()["data"]["text"].lower()
        or "insufficient" in abs_res.json()["data"]["text"].lower()
        or "sufficient supporting evidence" in abs_res.json()["data"]["text"].lower()
    )

    # --- Scenario 6: Evidence Registry & Citation Verification ---
    ev_registry = client.get("/api/evidence", headers=headers)
    assert ev_registry.status_code == 200
    assert ev_registry.json()["count"] >= 1
    first_ev = ev_registry.json()["data"][0]
    assert "claim" in first_ev
    assert "passage" in first_ev
    assert "status" in first_ev
    assert "page" in first_ev

    # --- Scenario 7: Real-Time Analytics API ---
    analytics_res = client.get("/api/analytics", headers=headers)
    assert analytics_res.status_code == 200
    analytics_data = analytics_res.json()["data"]
    assert analytics_data["totalDocuments"] == 2
    assert analytics_data["totalQuestions"] >= 5
    assert len(analytics_data["recentActivity"]) >= 1


def test_e2e_user_isolation_and_cross_tenant_security():
    """
    4. Cross-Tenant Security & User Ownership Isolation:
       - User B cannot see User A's documents (GET /api/documents)
       - User B cannot access User A's document by ID (GET /api/documents/{id} -> 404/403)
       - User B cannot access User A's document chunks (GET /api/documents/{id}/chunks -> 404/403)
       - User B cannot access User A's chat session (GET /api/chat/sessions/{id} -> 404/403)
       - User B cannot delete User A's document (DELETE /api/documents/{id} -> 404/403)
    """
    # Create User A
    rand_a = uuid.uuid4().hex[:6]
    reg_a = register_verify_and_login(client, name="Tenant A", email=f"tenant_a_{rand_a}@example.com", password="Password123!")
    headers_a = {"Authorization": f"Bearer {reg_a['token']}"}

    # Create User B
    rand_b = uuid.uuid4().hex[:6]
    reg_b = register_verify_and_login(client, name="Tenant B", email=f"tenant_b_{rand_b}@example.com", password="Password123!")
    headers_b = {"Authorization": f"Bearer {reg_b['token']}"}

    # User A uploads a private document
    priv_res = client.post(
        "/api/documents/upload",
        files={"file": ("confidential.txt", io.BytesIO(b"Confidential financial data of Tenant A"), "text/plain")},
        headers=headers_a
    )
    assert priv_res.status_code == 201
    priv_doc_id = priv_res.json()["data"]["id"]

    # User A starts a chat session
    chat_res = client.post(
        "/api/chat/sessions",
        json={"title": "Private Chat A", "document_id": priv_doc_id},
        headers=headers_a
    )
    assert chat_res.status_code == 201
    priv_chat_id = chat_res.json()["data"]["id"]

    # 1. User B lists documents -> Private doc should NOT appear
    b_docs = client.get("/api/documents", headers=headers_b)
    assert b_docs.status_code == 200
    assert not any(d["id"] == priv_doc_id for d in b_docs.json()["data"])

    # 2. User B tries to read User A's document directly -> 403 or 404
    b_doc_get = client.get(f"/api/documents/{priv_doc_id}", headers=headers_b)
    assert b_doc_get.status_code in (403, 404)

    # 3. User B tries to get User A's chunks -> 403 or 404
    b_chunks_get = client.get(f"/api/documents/{priv_doc_id}/chunks", headers=headers_b)
    assert b_chunks_get.status_code in (403, 404)

    # 4. User B tries to access User A's chat session -> 403 or 404
    b_chat_get = client.get(f"/api/chat/sessions/{priv_chat_id}", headers=headers_b)
    assert b_chat_get.status_code in (403, 404)

    # 5. User B tries to delete User A's document -> 403 or 404
    b_del = client.delete(f"/api/documents/{priv_doc_id}", headers=headers_b)
    assert b_del.status_code in (403, 404)

    # 6. User A deletes their own document -> 200 Success
    a_del = client.delete(f"/api/documents/{priv_doc_id}", headers=headers_a)
    assert a_del.status_code == 200

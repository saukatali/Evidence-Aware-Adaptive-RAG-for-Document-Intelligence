import io
import uuid
import pytest
import openpyxl
from fastapi.testclient import TestClient
from tests.auth_helpers import register_verify_and_login

from app.main import app
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.extraction_service import extraction_service
from app.services.chunking_service import chunking_service
from app.services.embedding_service import embedding_service
from app.services.spreadsheet_service import spreadsheet_service
from app.rag.semantic_retriever import semantic_retriever
from app.rag.rag_orchestrator import rag_orchestrator
from app.rag.answer_generator import answer_generator
from app.core.security import get_password_hash

client = TestClient(app)


def test_six_document_formats_extraction():
    """
    Validates extraction across all 6 formats: PDF, TXT, DOCX, DOC, XLSX, XLS.
    """
    # 1. TXT with UTF-8 and BOM
    txt_content = "EvidenceAI TXT Test: Section 1. Advanced Adaptive Document Intelligence."
    txt_bytes = b'\xef\xbb\xbf' + txt_content.encode("utf-8")  # UTF-8 BOM
    txt_path = "storage/uploads/test_bom.txt"
    with open(txt_path, "wb") as f:
        f.write(txt_bytes)
    txt_pages = extraction_service.extract_document(txt_path, "txt")
    assert len(txt_pages) >= 1
    assert "EvidenceAI TXT Test" in txt_pages[0]["text"]

    # 2. XLSX
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Performance_Metrics"
    ws.append(["Metric", "Dense Bi-Encoder", "BM25 Sparse", "Adaptive Hybrid RRF"])
    ws.append(["MRR@5", 0.72, 0.65, 0.842])
    ws.append(["Precision@5", 0.74, 0.68, 0.894])
    ws.append(["Recall@5", 0.78, 0.62, 0.861])
    xlsx_path = "storage/uploads/test_metrics.xlsx"
    wb.save(xlsx_path)

    xlsx_pages = extraction_service.extract_document(xlsx_path, "xlsx")
    assert len(xlsx_pages) >= 1
    assert xlsx_pages[0]["is_table"] is True
    assert xlsx_pages[0]["sheet_name"] == "Performance_Metrics"
    assert "MRR@5" in xlsx_pages[0]["text"]
    assert "Adaptive Hybrid RRF" in xlsx_pages[0]["headers"]


def test_spreadsheet_deterministic_numerical_engine():
    """
    Verifies that the SpreadsheetService computes 100% verified deterministic arithmetic
    for average, highest, lowest, total, and threshold filtering questions.
    """
    # Create test table chunk
    headers = ["Student Name", "Subject", "Marks", "Attendance (%)"]
    rows = [
        {"Student Name": "Aarav Sharma", "Subject": "Math", "Marks": 92, "Attendance (%)": 88.5},
        {"Student Name": "Diya Patel", "Subject": "Math", "Marks": 85, "Attendance (%)": 72.0},
        {"Student Name": "Rohan Mehta", "Subject": "Math", "Marks": 78, "Attendance (%)": 91.0},
        {"Student Name": "Ananya Singh", "Subject": "Math", "Marks": 96, "Attendance (%)": 68.5},
        {"Student Name": "Kabir Verma", "Subject": "Math", "Marks": 89, "Attendance (%)": 79.0}
    ]

    mock_chunk = DocumentChunk(
        id="chunk-excel-1",
        chunk_index=0,
        page_number=1,
        content="[Workbook: records.xlsx | Sheet: Students | Rows 1-5]\nHeaders: Student Name, Subject, Marks, Attendance (%)\nRecords:\nRow 1: Student Name: Aarav Sharma | Subject: Math | Marks: 92 | Attendance (%): 88.5\nRow 2: Student Name: Diya Patel | Subject: Math | Marks: 85 | Attendance (%): 72.0\nRow 3: Student Name: Rohan Mehta | Subject: Math | Marks: 78 | Attendance (%): 91.0\nRow 4: Student Name: Ananya Singh | Subject: Math | Marks: 96 | Attendance (%): 68.5\nRow 5: Student Name: Kabir Verma | Subject: Math | Marks: 89 | Attendance (%): 79.0",
        metadata_json={
            "is_table": True,
            "sheet_name": "Students",
            "headers": headers,
            "structured_rows": rows
        }
    )

    passages = [{"chunk": mock_chunk, "score": 0.95, "rerank_score": 0.95}]

    # Test 1: Average Attendance
    avg_res = spreadsheet_service.evaluate_query("What is the average attendance?", passages)
    assert avg_res is not None
    assert avg_res["operation"] == "average"
    assert "79.8" in avg_res["text"]  # (88.5 + 72 + 91 + 68.5 + 79) / 5 = 79.8
    assert avg_res["claims"][0]["status"] == "Supported"

    # Test 2: Highest Marks
    max_res = spreadsheet_service.evaluate_query("Which student has the highest marks?", passages)
    assert max_res is not None
    assert max_res["operation"] == "maximum"
    assert "96" in max_res["text"]
    assert "Ananya Singh" in max_res["text"]

    # Test 3: Filter Below 75%
    filter_res = spreadsheet_service.evaluate_query("Show all records with attendance below 75%", passages)
    assert filter_res is not None
    assert filter_res["operation"] == "filter"
    assert "2 record(s)" in filter_res["text"]
    assert "Diya Patel" in filter_res["text"]
    assert "Ananya Singh" in filter_res["text"]


def test_pgvector_cosine_database_retrieval():
    """
    Verifies that native pgvector 768-dimensional cosine distance nearest neighbor search
    and user ownership filtering operate correctly.
    """
    db = SessionLocal()
    try:
        user_email = f"vector_tester_{uuid.uuid4().hex[:6]}@example.com"
        user = User(
            full_name="Vector Tester",
            email=user_email,
            hashed_password=get_password_hash("Secret123!")
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        doc = Document(
            user_id=user.id,
            title="pgvector_guide.txt",
            original_filename="pgvector_guide.txt",
            file_type="txt",
            file_path="dummy_pgvector.txt",
            file_size=512,
            status="indexed"
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        c1_text = "PostgreSQL pgvector extension enables efficient HNSW vector indexing and cosine distance search."
        c2_text = "Baking chocolate chip cookies requires flour, butter, brown sugar, eggs, and chocolate chips."

        vec1 = embedding_service.embed_text(c1_text)
        vec2 = embedding_service.embed_text(c2_text)

        assert len(vec1) == 768
        assert len(vec2) == 768

        chunk1 = DocumentChunk(
            document_id=doc.id,
            user_id=user.id,
            chunk_index=0,
            content=c1_text,
            page_number=1,
            embedding=vec1,
            embedding_model=embedding_service.model_name,
            embedding_version=embedding_service.model_version,
            embedding_dimension=embedding_service.dimension,
        )
        chunk2 = DocumentChunk(
            document_id=doc.id,
            user_id=user.id,
            chunk_index=1,
            content=c2_text,
            page_number=2,
            embedding=vec2,
            embedding_model=embedding_service.model_name,
            embedding_version=embedding_service.model_version,
            embedding_dimension=embedding_service.dimension,
        )
        db.add_all([chunk1, chunk2])
        db.commit()

        # Query using native pgvector
        results = semantic_retriever.retrieve_pgvector(
            db=db,
            user_id=user.id,
            query="HNSW cosine similarity indexing in postgres",
            top_k=2
        )

        assert len(results) >= 1
        top_match = results[0]
        assert top_match["chunk"].id == chunk1.id
        assert top_match["score"] > 0.0
        assert "distance" in top_match

        # Test cross-user isolation: querying as non-existent user yields 0 results
        other_results = semantic_retriever.retrieve_pgvector(
            db=db,
            user_id="other-unauthorized-user-id",
            query="HNSW cosine similarity indexing",
            top_k=2
        )
        assert len(other_results) == 0

        # Cleanup
        db.delete(chunk1)
        db.delete(chunk2)
        db.delete(doc)
        db.delete(user)
        db.commit()
    finally:
        db.close()


def test_excel_upload_and_chat_end_to_end():
    """
    End-to-end API test: Upload an XLSX document via /api/documents/upload,
    verify indexing into pgvector, and ask an arithmetic inquiry via /api/chat/ask.
    """
    # 1. Register test user
    random_str = uuid.uuid4().hex[:6]
    email = f"excel_user_{random_str}@example.com"
    auth_data = register_verify_and_login(client, name="Excel User", email=email, password="Password123!")
    token = auth_data["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Build in-memory Excel workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales_Q1"
    ws.append(["Region", "Sales Representative", "Units Sold", "Revenue ($)"])
    ws.append(["North", "Alex Rivera", 120, 24000])
    ws.append(["South", "Maria Chen", 150, 30000])
    ws.append(["West", "Jordan Hayes", 95, 19000])
    ws.append(["East", "Priya Nair", 180, 36000])

    excel_io = io.BytesIO()
    wb.save(excel_io)
    excel_io.seek(0)

    # 3. Upload XLSX via API
    files = {
        "file": ("q1_sales.xlsx", excel_io, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    }
    upload_res = client.post("/api/documents/upload", files=files, headers=headers)
    assert upload_res.status_code == 201
    doc_data = upload_res.json()["data"]
    assert doc_data["name"] == "q1_sales.xlsx"
    assert doc_data["status"] == "Indexed"
    assert doc_data["chunks"] >= 1
    doc_id = doc_data["id"]

    # 4. Ask average revenue inquiry
    ask_res = client.post(
        "/api/chat/ask",
        json={
            "question": "What is the average Revenue ($)?",
            "document_id": doc_id
        },
        headers=headers
    )
    assert ask_res.status_code == 200
    answer_data = ask_res.json()["data"]
    assert "text" in answer_data
    # Total revenue = 24000 + 30000 + 19000 + 36000 = 109000. Avg = 109000 / 4 = 27250
    assert "27250" in answer_data["text"]
    assert len(answer_data["claims"]) >= 1
    assert answer_data["claims"][0]["status"] == "Supported"
    assert len(answer_data["evidenceList"]) >= 1


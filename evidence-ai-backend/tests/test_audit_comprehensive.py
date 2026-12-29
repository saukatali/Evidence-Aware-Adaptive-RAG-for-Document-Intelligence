import os
import io
import uuid
import pytest
import pymupdf as fitz
import docx
import openpyxl
import xlwt

from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.extraction_service import extraction_service
from app.services.chunking_service import chunking_service
from app.services.embedding_service import embedding_service
from app.services.spreadsheet_service import spreadsheet_service
from app.services.citation_service import citation_service
from app.rag.query_analyzer import query_analyzer
from app.rag.semantic_retriever import semantic_retriever
from app.rag.keyword_retriever import keyword_retriever
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from app.rag.evidence_evaluator import evidence_evaluator
from app.rag.answer_generator import answer_generator
from app.rag.claim_verifier import claim_verifier
from app.rag.rag_orchestrator import rag_orchestrator
from app.core.security import get_password_hash


@pytest.fixture(scope="module")
def audit_context():
    """Setup a dedicated test user and cleanup after audit tests."""
    db = SessionLocal()
    user = User(
        full_name="Comprehensive Auditor",
        email=f"auditor_{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("AuditPass123!")
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    
    yield {"db": db, "user": user}
    
    # Teardown
    chunks = db.query(DocumentChunk).filter(DocumentChunk.user_id == user.id).all()
    for c in chunks:
        db.delete(c)
    docs = db.query(Document).filter(Document.user_id == user.id).all()
    for d in docs:
        db.delete(d)
    db.delete(user)
    db.commit()
    db.close()


def test_audit_all_six_formats_creation_and_extraction():
    """Audit: Create physical test files for all 6 formats and verify extraction output."""
    os.makedirs("storage/uploads/audit_test", exist_ok=True)
    
    # 1. PDF
    pdf_path = "storage/uploads/audit_test/audit_doc.pdf"
    doc_pdf = fitz.open()
    p1 = doc_pdf.new_page()
    p1.insert_text((50, 72), "EvidenceAI Technical Architecture: Section 1. Overview and Core Objectives.")
    p2 = doc_pdf.new_page()
    p2.insert_text((50, 72), "EvidenceAI Technical Architecture: Section 2. Dense-Sparse Reciprocal Rank Fusion.")
    doc_pdf.save(pdf_path)
    doc_pdf.close()
    
    pdf_pages = extraction_service.extract_document(pdf_path, "pdf")
    assert len(pdf_pages) == 2
    assert "Overview and Core Objectives" in pdf_pages[0]["text"]
    assert "Reciprocal Rank Fusion" in pdf_pages[1]["text"]

    # 2. TXT (with UTF-8 BOM)
    txt_path = "storage/uploads/audit_test/audit_doc.txt"
    with open(txt_path, "wb") as f:
        f.write(b'\xef\xbb\xbfEvidenceAI UTF-8 BOM Test: System successfully parsed unicode text.')
    txt_pages = extraction_service.extract_document(txt_path, "txt")
    assert len(txt_pages) == 1
    assert "EvidenceAI UTF-8 BOM Test" in txt_pages[0]["text"]

    # 3. DOCX (with table)
    docx_path = "storage/uploads/audit_test/audit_doc.docx"
    doc_word = docx.Document()
    doc_word.add_heading("Cloud Architecture & Microservices", level=1)
    doc_word.add_paragraph("The backend utilizes FastAPI with asynchronous concurrency and SQLAlchemy 2.0.")
    table = doc_word.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Component"
    table.cell(0, 1).text = "Technology"
    table.cell(1, 0).text = "Vector Store"
    table.cell(1, 1).text = "PostgreSQL pgvector"
    doc_word.save(docx_path)

    docx_pages = extraction_service.extract_document(docx_path, "docx")
    assert len(docx_pages) >= 1
    assert "Cloud Architecture & Microservices" in docx_pages[0]["text"]
    assert "Vector Store" in docx_pages[0]["text"]

    # 4. DOC (binary text extraction fallback)
    doc_path = "storage/uploads/audit_test/audit_doc.doc"
    with open(doc_path, "wb") as f:
        # Binary content simulating legacy MS Word string segments
        f.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32 + b"Legacy Word Document Content for EvidenceAI OLE Extraction Test")
    doc_pages = extraction_service.extract_document(doc_path, "doc")
    assert len(doc_pages) >= 1
    assert "EvidenceAI OLE Extraction Test" in doc_pages[0]["text"]

    # 5. XLSX (Multi-sheet with summary statistics)
    xlsx_path = "storage/uploads/audit_test/audit_doc.xlsx"
    wb_x = openpyxl.Workbook()
    ws1 = wb_x.active
    ws1.title = "Student_Marks"
    ws1.append(["Student", "Exam", "Score"])
    ws1.append(["Aditya Rao", "Midterm", 94])
    ws1.append(["Sneha Kapoor", "Midterm", 88])
    ws2 = wb_x.create_sheet(title="Attendance")
    ws2.append(["Student", "Days_Attended", "Total_Days"])
    ws2.append(["Aditya Rao", 48, 50])
    wb_x.save(xlsx_path)

    xlsx_pages = extraction_service.extract_document(xlsx_path, "xlsx")
    assert len(xlsx_pages) >= 2
    assert any(p["sheet_name"] == "Student_Marks" for p in xlsx_pages)
    assert any(p["sheet_name"] == "Attendance" for p in xlsx_pages)

    # 6. XLS (via xlwt)
    xls_path = "storage/uploads/audit_test/audit_doc.xls"
    wb_xls = xlwt.Workbook()
    ws_xls = wb_xls.add_sheet("Inventory")
    ws_xls.write(0, 0, "Item")
    ws_xls.write(0, 1, "Stock")
    ws_xls.write(1, 0, "Server Blade X9")
    ws_xls.write(1, 1, 42)
    wb_xls.save(xls_path)

    xls_pages = extraction_service.extract_document(xls_path, "xls")
    assert len(xls_pages) >= 1
    assert "Server Blade X9" in xls_pages[0]["text"]
    assert xls_pages[0]["sheet_name"] == "Inventory"


def test_audit_rag_pipeline_stages(audit_context):
    """Audit: Thoroughly verify Query Analysis, Hybrid Retrieval, RRF, Sufficiency, and Verification."""
    db = audit_context["db"]
    user = audit_context["user"]

    # 1. Query Analyzer
    q_fact = query_analyzer.analyze("What is the vector dimension in pgvector?")
    assert q_fact["intent"] in ("factual", "semantic", "lexical")
    assert q_fact["strategy"] in ("hybrid", "dense", "sparse")

    q_num = query_analyzer.analyze("What is the average score in Student_Marks?")
    assert q_num["is_numerical"] is True

    # 2. Ingest structured document chunk into DB with native pgvector(768)
    doc = Document(
        user_id=user.id,
        title="EvidenceAI System Specification.docx",
        original_filename="EvidenceAI System Specification.docx",
        file_type="docx",
        file_path="storage/uploads/audit_test/spec.docx",
        file_size=2048,
        status="indexed",
        total_pages=3,
        total_chunks=2
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    content_c1 = (
        "EvidenceAI employs an 8-stage adaptive retrieval pipeline combining dense semantic vector search "
        "and sparse BM25 lexical ranking. Dense embeddings are generated as normalized 768-dimensional vectors "
        "stored natively in PostgreSQL using the pgvector extension."
    )
    content_c2 = (
        "For tabular data extracted from Excel spreadsheets, the spreadsheet deterministic numerical engine "
        "computes exact verified calculations including average, sum, minimum, and maximum to eliminate hallucination."
    )

    v1 = embedding_service.embed_text(content_c1)
    v2 = embedding_service.embed_text(content_c2)

    assert len(v1) == 768
    assert len(v2) == 768

    c1 = DocumentChunk(
        document_id=doc.id,
        user_id=user.id,
        chunk_index=0,
        content=content_c1,
        page_number=1,
        embedding=v1,
        embedding_model=embedding_service.model_name,
        embedding_version=embedding_service.model_version,
        embedding_dimension=embedding_service.dimension,
        metadata_json={"heading": "Adaptive Retrieval Pipeline"}
    )
    c2 = DocumentChunk(
        document_id=doc.id,
        user_id=user.id,
        chunk_index=1,
        content=content_c2,
        page_number=2,
        embedding=v2,
        embedding_model=embedding_service.model_name,
        embedding_version=embedding_service.model_version,
        embedding_dimension=embedding_service.dimension,
        metadata_json={"heading": "Spreadsheet Numerical Engine"}
    )
    db.add_all([c1, c2])
    db.commit()

    # 3. Dense Retrieval (pgvector)
    dense_res = semantic_retriever.retrieve_pgvector(
        db=db,
        user_id=user.id,
        query="768-dimensional normalized dense vectors pgvector",
        top_k=2
    )
    assert len(dense_res) >= 1
    assert dense_res[0]["chunk"].id == c1.id

    # 4. Sparse Retrieval (BM25)
    sparse_res = keyword_retriever.retrieve(
        query="spreadsheet deterministic numerical engine",
        chunks=[c1, c2],
        top_k=2
    )
    assert len(sparse_res) >= 1
    assert sparse_res[0]["chunk"].id == c2.id
    assert sparse_res[0]["score"] >= 0.0  # BM25 non-negative guarantee

    # 5. Hybrid Retrieval & RRF
    hybrid_res = hybrid_retriever.retrieve(
        query="adaptive retrieval pipeline with dense and sparse search",
        chunks=[c1, c2],
        top_k=2,
        db=db,
        user_id=user.id
    )
    assert len(hybrid_res) >= 1
    assert hybrid_res[0]["score"] > 0.0

    # 6. Reranking
    reranked = reranker.rerank(
        query="pgvector extension in postgres",
        candidates=hybrid_res,
        top_n=2
    )
    assert len(reranked) >= 1
    assert "rerank_score" in reranked[0]

    # 7. Evidence Sufficiency Evaluation
    suff = evidence_evaluator.evaluate(
        query="pgvector extension in postgres",
        reranked_candidates=reranked
    )
    assert suff["sufficient"] is True
    assert suff["confidence_score"] >= 0.28

    # 8. Answer Generation & Claim Verification
    ans = answer_generator.generate_answer(
        query="How does EvidenceAI store dense embeddings?",
        passages=reranked,
        sufficiency=suff
    )
    assert ans["answer_status"] == "answered"
    assert "768" in ans["text"] or "dense" in ans["text"].lower()
    assert len(ans["claims"]) >= 1
    assert any(c["status"] == "Supported" for c in ans["claims"])


def test_audit_claim_verifier_and_all_statuses():
    """Audit: Directly tests claim verifier entailment across Supported, Partially Supported, Conflicting, Unsupported."""
    passage_text = "The pgvector index on PostgreSQL provides fast cosine similarity nearest-neighbor lookup."
    mock_passage = [{
        "chunk": DocumentChunk(
            id="c-aud-1",
            chunk_index=0,
            content=passage_text,
            page_number=4
        ),
        "score": 0.95
    }]

    # 1. Supported
    claims_sup, faith_sup = claim_verifier.verify_claims(
        "1. The pgvector index on PostgreSQL provides fast cosine similarity nearest-neighbor lookup [1].",
        mock_passage
    )
    assert len(claims_sup) >= 1
    assert claims_sup[0]["status"] == "Supported"
    assert faith_sup == 100.0

    # 2. Conflicting (Polarity Negation mismatch)
    claims_conf, faith_conf = claim_verifier.verify_claims(
        "1. The pgvector index never provides fast cosine similarity nearest-neighbor lookup in PostgreSQL [1].",
        mock_passage
    )
    assert len(claims_conf) >= 1
    assert claims_conf[0]["status"] == "Conflicting"
    assert "contradicts" in claims_conf[0]["explanation"].lower()

    # 3. Partially Supported (Extrapolated numbers not in passage)
    claims_part, faith_part = claim_verifier.verify_claims(
        "1. The pgvector index provides fast cosine similarity nearest-neighbor lookup achieving 99.9% accuracy [1].",
        mock_passage
    )
    assert len(claims_part) >= 1
    assert claims_part[0]["status"] == "Partially Supported"
    assert "99.9%" in claims_part[0]["explanation"]

    # 4. Unsupported
    claims_unsup, faith_unsup = claim_verifier.verify_claims(
        "1. The rocket engine burned cryogenic liquid oxygen and methane to reach low Earth orbit [1].",
        mock_passage
    )
    assert len(claims_unsup) >= 1
    assert claims_unsup[0]["status"] == "Unsupported"


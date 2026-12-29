import io
import os
import tempfile
import uuid

import docx
import openpyxl
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.main import app
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.extracted_table import ExtractedTable
from app.models.knowledge_graph import KGEntity, KGRelationship
from app.models.user import User
from app.rag.multi_hop_retriever import multi_hop_retriever
from app.rag.query_analyzer import query_analyzer
from app.services.embedding_service import embedding_service
from app.services.knowledge_graph_service import knowledge_graph_service
from app.services.table_intelligence_service import table_intelligence_service
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def _create_user_headers(prefix: str = "p3"):
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@gmail.com"
    auth = register_verify_and_login(client, f"{prefix} User", email, "StrongPass@123!")
    return {"Authorization": f"Bearer {auth['access_token']}"}, email


def _make_docx_bytes(paragraphs, table_rows=None):
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table_rows:
        t = d.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_i, row in enumerate(table_rows):
            for c_i, val in enumerate(row):
                t.cell(r_i, c_i).text = str(val)
    buf = io.BytesIO()
    d.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _make_pdf_with_table_bytes():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Quarterly Performance Summary")
    # Draw bordered table so PyMuPDF find_tables detects cells cleanly
    x0, y0 = 50, 80
    col_w = [120, 100, 100]
    row_h = 26
    rows = [
        ["Quarter", "Revenue", "Cost"],
        ["Q1 2026", "100", "60"],
        ["Q2 2026", "150", "80"],
        ["Q3 2026", "200", "90"],
    ]
    for r_i, row in enumerate(rows):
        y = y0 + r_i * row_h
        x = x0
        for c_i, cell in enumerate(row):
            rect = fitz.Rect(x, y, x + col_w[c_i], y + row_h)
            page.draw_rect(rect, color=(0, 0, 0), width=1)
            page.insert_text((x + 6, y + 17), cell, fontsize=10)
            x += col_w[c_i]
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_pptx_with_table_and_chart_bytes():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "System Throughput Metrics"

    tbl_shape = slide.shapes.add_table(3, 3, Inches(0.5), Inches(1.5), Inches(4.2), Inches(1.8))
    data = [["Engine", "Latency_ms", "Throughput"], ["pgvector", "12", "850"], ["BM25", "8", "1200"]]
    for r_i, row in enumerate(data):
        for c_i, val in enumerate(row):
            tbl_shape.table.cell(r_i, c_i).text = val

    chart_data = CategoryChartData()
    chart_data.categories = ["Q1", "Q2"]
    chart_data.add_series("Accuracy", (0.88, 0.94))
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5.0), Inches(1.5), Inches(4.2), Inches(2.5), chart_data)

    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _make_xlsx_bytes():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["Model", "Score", "Latency"])
    ws.append(["Baseline", 70, 120])
    ws.append(["Phase2", 85, 80])
    ws.append(["Phase3", 94, 60])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _cleanup_user_by_email(email: str):
    db = SessionLocal()
    try:
        u = db.scalars(select(User).where(User.email == email)).first()
        if u:
            for d in db.scalars(select(Document).where(Document.user_id == u.id)).all():
                if d.file_path and os.path.exists(d.file_path):
                    try:
                        os.remove(d.file_path)
                    except OSError:
                        pass
            db.delete(u)
            db.commit()
    finally:
        db.close()


def test_kg_prevents_unsupported_relationships_and_links_cross_doc():
    headers_a, email_a = _create_user_headers("p3kga")
    headers_b, email_b = _create_user_headers("p3kgb")
    try:
        txt_a = (
            "PostgreSQL uses pgvector for vector search. "
            "HNSW supports fast similarity queries. "
            "Apples grow on trees in winter."
        ).encode("utf-8")
        txt_b = (
            "EvidenceAI integrates with PostgreSQL and Redis. "
            "FastAPI requires PostgreSQL for persistent records."
        ).encode("utf-8")

        ra = client.post("/api/documents/upload", headers=headers_a, files={"file": ("kg_a.txt", txt_a, "text/plain")})
        rb = client.post("/api/documents/upload", headers=headers_a, files={"file": ("kg_b.txt", txt_b, "text/plain")})
        assert ra.status_code == 201 and rb.status_code == 201
        doc_a_id = ra.json()["data"]["id"]
        doc_b_id = rb.json()["data"]["id"]

        g_res = client.get("/api/graph", headers=headers_a)
        assert g_res.status_code == 200
        g_data = g_res.json()["data"]
        assert g_data["stats"]["entityCount"] >= 3
        assert g_data["stats"]["crossDocumentLinkCount"] >= 1

        # Every relationship must carry verbatim evidence snippet and verifiedByEvidence=True
        for edge in g_data["edges"]:
            assert edge["verifiedByEvidence"] is True
            assert edge["evidenceSnippet"] and len(edge["evidenceSnippet"]) >= 10

        # Ensure unrelated sentence ('Apples') is NOT falsely linked to 'HNSW'
        label_by_id = {n["id"]: n["label"].lower() for n in g_data["nodes"]}
        for edge in g_data["edges"]:
            pair = {label_by_id.get(edge["source"], ""), label_by_id.get(edge["target"], "")}
            assert not ("apples" in pair and "hnsw" in pair)

        # Ensure cross-document entity link connects PostgreSQL across kg_a and kg_b
        assert any(e["relationship"] == "same_entity_across_docs" for e in g_data["edges"])

        # Strict tenant isolation: user B cannot view user A's document graph
        forb = client.get(f"/api/documents/{doc_a_id}/graph", headers=headers_b)
        assert forb.status_code in (403, 404)

        # Relationship-based retrieval stays strictly inside authorized doc_ids
        db = SessionLocal()
        try:
            u_a = db.scalars(select(User).where(User.email == email_a)).first()
            ctx = knowledge_graph_service.get_related_context(
                db=db,
                user_id=u_a.id,
                query="PostgreSQL vector search",
                document_ids=[doc_a_id],
            )
            assert ctx["matchedEntities"]
            assert ctx["relatedChunkIds"]
            # Make sure no chunk from doc_b leaks into doc_a-scoped lookup
            doc_b_chunks = {
                str(c.id)
                for c in db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_b_id)).all()
            }
            assert not set(ctx["relatedChunkIds"]).intersection(doc_b_chunks)
        finally:
            db.close()
    finally:
        _cleanup_user_by_email(email_a)
        _cleanup_user_by_email(email_b)


def test_multiformat_table_extraction_and_validated_calculations():
    # Direct extraction verification for PDF, DOCX, PPTX (table + chart), and XLSX
    with tempfile.TemporaryDirectory() as tmp:
        pdf_p = os.path.join(tmp, "sample.pdf")
        docx_p = os.path.join(tmp, "sample.docx")
        pptx_p = os.path.join(tmp, "sample.pptx")
        xlsx_p = os.path.join(tmp, "sample.xlsx")
        with open(pdf_p, "wb") as f:
            f.write(_make_pdf_with_table_bytes())
        with open(docx_p, "wb") as f:
            f.write(_make_docx_bytes(["Financial Overview"], [["Region", "Sales"], ["North", "40"], ["South", "60"]]))
        with open(pptx_p, "wb") as f:
            f.write(_make_pptx_with_table_and_chart_bytes())
        with open(xlsx_p, "wb") as f:
            f.write(_make_xlsx_bytes())

        pdf_tables = table_intelligence_service.extract_tables_from_file(pdf_p, "pdf")
        docx_tables = table_intelligence_service.extract_tables_from_file(docx_p, "docx")
        pptx_tables = table_intelligence_service.extract_tables_from_file(pptx_p, "pptx")
        xlsx_tables = table_intelligence_service.extract_tables_from_file(xlsx_p, "xlsx")

        assert len(pdf_tables) >= 1 and "Revenue" in pdf_tables[0]["headers"]
        assert len(docx_tables) == 1 and docx_tables[0]["headers"] == ["Region", "Sales"]
        # PPTX extracts BOTH the table and the embedded chart series
        assert len(pptx_tables) == 2
        assert len(xlsx_tables) == 1 and xlsx_tables[0]["stats"]["Score"]["avg"] == 83.0

    # End-to-end API upload + cell evidence + validated deterministic arithmetic
    headers, email = _create_user_headers("p3tbl")
    other_headers, other_email = _create_user_headers("p3tbl2")
    try:
        r = client.post(
            "/api/documents/upload",
            headers=headers,
            files={
                "file": (
                    "metrics_v1.xlsx",
                    _make_xlsx_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r.status_code == 201
        doc_id = r.json()["data"]["id"]

        # Tenant isolation on tables endpoint
        assert client.get(f"/api/documents/{doc_id}/tables", headers=other_headers).status_code == 403

        list_res = client.get(f"/api/documents/{doc_id}/tables", headers=headers)
        assert list_res.status_code == 200
        assert list_res.json()["count"] == 1

        q_avg = client.post(f"/api/documents/{doc_id}/tables/query", headers=headers, json={"query": "What is the average Score?"})
        assert q_avg.status_code == 200
        calc_avg = q_avg.json()["data"][0]["calculation"]
        assert calc_avg["validated"] is True
        assert abs(calc_avg["result"] - 83.0) < 0.01

        q_pct = client.post(
            f"/api/documents/{doc_id}/tables/query",
            headers=headers,
            json={"query": "Calculate percent change in Score between Phase3 and Baseline"},
        )
        assert q_pct.status_code == 200
        calc_pct = q_pct.json()["data"][0]["calculation"]
        assert calc_pct["validated"] is True
        assert calc_pct["operation"] == "percent_change"

        # Verify embedding metadata invariant (Phase 2 regression guard)
        db = SessionLocal()
        try:
            chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all())
            assert chunks
            for ch in chunks:
                assert ch.embedding_model == embedding_service.model_name
                assert ch.embedding_version == embedding_service.model_version
                assert ch.embedding_dimension == 768
        finally:
            db.close()
    finally:
        _cleanup_user_by_email(email)
        _cleanup_user_by_email(other_email)


def test_multihop_decomposition_loop_bound_and_gap_detection():
    # Multilingual / Hinglish / Comparative decomposition
    q_en = "Compare RDBMS ACID guarantees and Hadoop horizontal scalability versus quantum teleportation"
    hops = multi_hop_retriever.decompose_query(q_en, query_analyzer.analyze(q_en))
    assert 2 <= len(hops) <= multi_hop_retriever.MAX_HOPS

    q_hi = "RDBMS के ACID गुण और Hadoop की स्केलेबिलिटी की तुलना करें"
    hops_hi = multi_hop_retriever.decompose_query(q_hi, query_analyzer.analyze(q_hi))
    assert len(hops_hi) >= 2

    headers, email = _create_user_headers("p3mh")
    try:
        doc_bytes = (
            "RDBMS provides strict ACID transactions and structured tables with rows and columns. "
            "PostgreSQL supports pgvector HNSW indexing for fast 768-dimensional semantic search."
        ).encode("utf-8")
        r = client.post("/api/documents/upload", headers=headers, files={"file": ("rdbms_only.txt", doc_bytes, "text/plain")})
        assert r.status_code == 201
        doc_id = r.json()["data"]["id"]

        db = SessionLocal()
        try:
            u = db.scalars(select(User).where(User.email == email)).first()
            chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all())
            res = multi_hop_retriever.execute(
                db=db,
                user_id=u.id,
                query="Explain RDBMS ACID transactions and also quantum warp drive propulsion",
                corpus_chunks=chunks,
                analysis=query_analyzer.analyze("Explain RDBMS ACID transactions and also quantum warp drive propulsion"),
                document_ids=[doc_id],
                doc_title_map={doc_id: "rdbms_only.txt"},
            )
            diag = res["reasoningDiagnostics"]
            assert diag["reflectionPasses"] <= multi_hop_retriever.MAX_REFLECTION_PASSES
            assert diag["totalHops"] <= multi_hop_retriever.MAX_HOPS
            # Second hop mentions absent terms -> missingEvidenceGaps MUST be populated
            assert len(res["missingEvidenceGaps"]) >= 1
            assert any("quantum" in g["missingTerms"] for g in res["missingEvidenceGaps"])
        finally:
            db.close()
    finally:
        _cleanup_user_by_email(email)


def test_cross_doc_compare_nli_contradiction_and_version_diff():
    headers, email = _create_user_headers("p3xd")
    try:
        v1 = _make_docx_bytes(
            [
                "EvidenceAI uses PostgreSQL for vector storage and supports 50 MB uploads.",
                "Reranking is performed strictly with BM25 lexical scores.",
                "All responses are cached permanently in memory.",
            ],
            [["Metric", "Value"], ["Recall@3", "82"], ["Latency_ms", "150"]],
        )
        v2 = _make_docx_bytes(
            [
                "EvidenceAI uses PostgreSQL for vector storage and supports 25 MB uploads.",
                "Reranking is performed strictly with Neural Cross-Encoder ONNX models and never uses lexical scores only.",
                "Document version tracking records added, removed, and modified facts.",
            ],
            [["Metric", "Value"], ["Recall@3", "95"], ["Latency_ms", "110"]],
        )
        r1 = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("spec_v1.docx", v1, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        r2 = client.post(
            "/api/documents/upload",
            headers=headers,
            files={"file": ("spec_v2.docx", v2, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert r1.status_code == 201 and r2.status_code == 201
        d1 = r1.json()["data"]["id"]
        d2 = r2.json()["data"]["id"]

        # Assign version metadata
        vp1 = client.patch(f"/api/documents/{d1}/version", headers=headers, json={"version_group": "evidence-spec", "version_number": 1})
        vp2 = client.patch(f"/api/documents/{d2}/version", headers=headers, json={"version_group": "evidence-spec", "version_number": 2})
        assert vp1.status_code == 200 and vp2.status_code == 200

        # Cross-document comparison (themes + contradictions + backwards compatibility)
        cmp_res = client.post("/api/research/compare", headers=headers, json={"document_ids": [d1, d2], "topic": "reranking and uploads"})
        assert cmp_res.status_code == 200
        cdata = cmp_res.json()["data"]
        assert "commonThemes" in cdata and "uniqueTopics" in cdata
        assert "contradictionMethod" in cdata
        assert "coverageScore" in cdata and "synthesis" in cdata

        # Version diff endpoint
        diff_res = client.post("/api/research/version-diff", headers=headers, json={"old_document_id": d1, "new_document_id": d2})
        assert diff_res.status_code == 200
        diff = diff_res.json()["data"]
        assert 0.0 < diff["overallSimilarity"] < 1.0
        assert diff["addedSections"] or diff["modifiedFacts"]
        assert len(diff["tableChanges"]) == 1
        changes = diff["tableChanges"][0]["cellChanges"]
        assert any(c["rowKey"] == "Recall@3" and c["oldValue"] == "82" and c["newValue"] == "95" for c in changes)
    finally:
        _cleanup_user_by_email(email)

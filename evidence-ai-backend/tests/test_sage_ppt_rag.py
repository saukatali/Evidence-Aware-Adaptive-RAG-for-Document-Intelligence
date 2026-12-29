import io
import os
import uuid
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from pptx.enum.shapes import MSO_SHAPE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import SessionLocal
from app.models.user import User
from app.models.document_chunk import DocumentChunk
from app.services.ppt_service import ppt_service
from app.rag.hybrid_retriever import hybrid_retriever
from app.rag.reranker import reranker
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def _create_isolated_user(prefix: str = "ppt"):
    rand = uuid.uuid4().hex[:8]
    email = f"{prefix}_{rand}@example.com"
    data = register_verify_and_login(
        client,
        name=f"PPT Researcher {rand}",
        email=email,
        password="StrongPptTestPassword99!",
        institution="SAGE-RAG Verification Lab",
    )
    return data["user"]["id"], {"Authorization": f"Bearer {data['token']}"}


def _cleanup_user(user_id: str):
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def _build_test_pptx_bytes() -> bytes:
    """Create a rich 4-slide .pptx presentation covering titles, bullets, definitions, diagram shapes, chart, table, PNG image, and speaker notes."""
    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(5.625)
    blank_layout = prs.slide_layouts[1]

    # Slide 1: Core Overview & Speaker Notes
    s1 = prs.slides.add_slide(blank_layout)
    s1.shapes.title.text = "SAGE-RAG Architecture Overview"
    tf1 = s1.placeholders[1].text_frame
    tf1.text = "Hybrid Retrieval: Combines pgvector dense cosine vectors (768 dimensions) with BM25 lexical ranking via RRF."
    p1 = tf1.add_paragraph()
    p1.text = "Slide Provenance Engine retains slide numbers, visual coordinates, and speaker notes."
    p1.level = 1
    s1.notes_slide.notes_text_frame.text = (
        "Speaker reminder: Emphasize that 768-dimensional vectors preserve backward compatibility with existing PostgreSQL records."
    )

    # Slide 2: Diagram Workflow + Embedded Image
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Multimodal Ingestion & Diagram Flow"
    b1 = s2.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(0.8), Inches(1.8), Inches(2.0), Inches(0.8))
    b1.text = "XML Extractor"
    b2 = s2.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(3.2), Inches(1.8), Inches(2.2), Inches(0.8))
    b2.text = "Coordinate Mapper"
    b3 = s2.shapes.add_shape(MSO_SHAPE.FLOWCHART_PROCESS, Inches(5.8), Inches(1.8), Inches(2.4), Inches(0.8))
    b3.text = "Knowledge Graph"

    img_buf = io.BytesIO()
    Image.new("RGB", (120, 80), color=(48, 86, 211)).save(img_buf, format="PNG")
    img_buf.seek(0)
    s2.shapes.add_picture(img_buf, Inches(1.0), Inches(3.0), Inches(2.2), Inches(1.4))

    # Slide 3: Definitions, Concepts & Native PPTX Chart
    s3 = prs.slides.add_slide(blank_layout)
    s3.shapes.title.text = "Slide Knowledge Graph & Claim Entailment"
    tf3 = s3.placeholders[1].text_frame
    tf3.text = "ClaimVerifier: Decomposes generated answers into Supported, Partially Supported, Unsupported, or Conflicting claims."
    p3 = tf3.add_paragraph()
    p3.text = "Cross-Slide Aggregation maintains topical diversity across distinct presentation slides."
    p3.level = 1

    chart_data = CategoryChartData()
    chart_data.categories = ["Dense", "Hybrid", "SAGE-RAG"]
    chart_data.add_series("FaithfulnessPct", (78.5, 89.2, 95.4))
    s3.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5.5), Inches(1.8), Inches(4.0), Inches(2.8), chart_data)
    s3.notes_slide.notes_text_frame.text = "Note for audience: SAGE-RAG achieved 95.4% FaithfulnessPct in internal ablation notes."

    # Slide 4: Structured Table Metrics
    s4 = prs.slides.add_slide(prs.slide_layouts[5])
    s4.shapes.title.text = "Quantitative Pipeline Benchmarks"
    table_shape = s4.shapes.add_table(3, 3, Inches(0.8), Inches(1.6), Inches(8.4), Inches(2.4))
    tbl = table_shape.table
    headers = ["Module", "MetricTarget", "ConfiguredValue"]
    rows = [
        ["VectorStore", "EmbeddingDimension", "768-d"],
        ["FusionEngine", "RRFConstant", "k=60"],
    ]
    for ci, h in enumerate(headers):
        tbl.cell(0, ci).text = h
    for ri, r in enumerate(rows, start=1):
        for ci, val in enumerate(r):
            tbl.cell(ri, ci).text = val

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_ppt_capabilities_honest_reporting():
    uid, headers = _create_isolated_user("pptcaps")
    try:
        res = client.get("/api/documents/ppt/capabilities", headers=headers)
        assert res.status_code == 200
        caps = res.json()["data"]
        assert caps["python_pptx_available"] is True
        assert "libreoffice_available" in caps
        assert "ocr_available" in caps
        assert "multimodal_vision_available" in caps
        assert isinstance(caps["status_note"], str) and len(caps["status_note"]) > 10

        health = client.get("/api/health").json()["data"]
        assert "ppt_capabilities" in health
        assert health["ppt_capabilities"]["python_pptx_available"] is True
        cap_keys = {item["key"]: item for item in health["capabilities"]}
        for expected in (
            "gemini_api",
            "gemini_text_generation",
            "gemini_vision",
            "postgresql",
            "pgvector",
            "pptx_extraction",
            "libreoffice",
            "slide_rendering",
            "tesseract_ocr",
            "slide_knowledge_graph",
            "sage_rag_retrieval",
        ):
            assert expected in cap_keys
            assert cap_keys[expected]["status"] in ("Available", "Unavailable", "Not configured", "Error")
    finally:
        _cleanup_user(uid)


def test_full_sage_ppt_pipeline_slides_graph_citations_study_benchmarks_and_isolation():
    uid_a, headers_a = _create_isolated_user("ppta")
    uid_b, headers_b = _create_isolated_user("pptb")
    doc_id = None
    try:
        pptx_bytes = _build_test_pptx_bytes()
        upload_res = client.post(
            "/api/documents/upload",
            headers=headers_a,
            files={
                "file": (
                    "sage_architecture_deck.pptx",
                    pptx_bytes,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
            },
        )
        assert upload_res.status_code == 201, upload_res.text
        doc = upload_res.json()["data"]
        doc_id = doc["id"]
        assert doc["type"] == "pptx"
        assert doc["pages"] == 4
        assert doc["status"] == "Indexed"

        # 1. Slide Extraction & Rich Metadata + Visual Asset Streaming
        slides_res = client.get(f"/api/documents/{doc_id}/slides", headers=headers_a)
        assert slides_res.status_code == 200
        s_payload = slides_res.json()["data"]
        assert s_payload["totalSlides"] == 4
        slides = s_payload["slides"]
        assert len(slides) == 4
        assert "SAGE-RAG Architecture Overview" in (slides[0]["title"] or "")
        assert "768-dimensional vectors" in (slides[0]["speakerNotes"] or "")
        assert slides[1]["hasDiagrams"] is True
        assert slides[1]["hasImages"] is True
        assert slides[2]["hasCharts"] is True
        assert slides[3]["hasTables"] is True

        # Verify coordinates and embedded image asset streaming
        img_elements = [el for el in slides[1]["elements"] if el["elementType"] == "image"]
        assert len(img_elements) == 1
        assert img_elements[0]["hasAsset"] is True
        coords = img_elements[0]["coordinates"]
        assert 0.0 <= coords["x_pct"] <= 100.0
        assert coords["w_pct"] > 0.0
        asset_res = client.get(img_elements[0]["assetEndpoint"], headers=headers_a)
        assert asset_res.status_code == 200
        assert asset_res.headers["content-type"].startswith("image/")

        # 2. Chunk-to-Slide Mapping (No merging across slides + 768-d vectors preserved)
        chunks_res = client.get(f"/api/documents/{doc_id}/chunks", headers=headers_a)
        assert chunks_res.status_code == 200
        chunks = chunks_res.json()["data"]
        assert len(chunks) >= 4
        for chk in chunks:
            meta = chk["metadata_json"]
            assert meta["is_slide"] is True
            assert 1 <= meta["slide_number"] <= 4
            assert meta["element_id"]
            assert meta["element_type"]
            assert meta["coordinates"]
            assert f"Slide {meta['slide_number']}" in chk["content"]

        db = SessionLocal()
        try:
            db_chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).all()
            assert len(db_chunks) == len(chunks)
            for dc in db_chunks:
                assert dc.embedding is not None
                assert len(dc.embedding) == 768
        finally:
            db.close()

        # 3. Genuine Slide Knowledge Graph Relationships & Slide Filtering
        graph_res = client.get(f"/api/documents/{doc_id}/slide-graph", headers=headers_a)
        assert graph_res.status_code == 200
        graph = graph_res.json()["data"]
        assert graph["stats"]["conceptCount"] >= 4
        assert graph["stats"]["relationshipCount"] >= 1
        assert any("Slide" not in n["label"] or len(n["label"]) > 3 for n in graph["nodes"])
        for n in graph["nodes"]:
            assert isinstance(n["slideNumbers"], list) and len(n["slideNumbers"]) >= 1
            assert isinstance(n["sourceElements"], list) and len(n["sourceElements"]) >= 1

        # Slide-scoped graph filter
        s2_graph = client.get(f"/api/documents/{doc_id}/slide-graph?slide_number=2", headers=headers_a).json()["data"]
        for n in s2_graph["nodes"]:
            assert 2 in n["slideNumbers"]

        # 4. Hybrid Retrieval & Slide-Aware Reranking
        db = SessionLocal()
        try:
            orm_chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).all()
            ret_res = hybrid_retriever.retrieve("RRFConstant k=60", orm_chunks, top_k=5, strategy="hybrid")
            ranked = reranker.rerank(
                "RRFConstant k=60 slide 4",
                ret_res,
                top_n=3,
                query_analysis={"target_slide_numbers": [4], "requested_element_type": "table"},
            )
            assert len(ranked) >= 1
            assert ranked[0]["chunk"].metadata_json["slide_number"] == 4
            assert ranked[0]["chunk"].metadata_json["element_type"] == "table"
        finally:
            db.close()

        # 5. Live Question Answering + Slide Citations + Historical Session Preservation
        ask_res = client.post(
            "/api/chat/ask",
            headers=headers_a,
            json={
                "question": "What RRFConstant and EmbeddingDimension values are shown in slide 4 table?",
                "document_id": doc_id,
            },
        )
        assert ask_res.status_code == 200, ask_res.text
        ans = ask_res.json()["data"]
        assert "abstains from unverified" not in ans["text"].lower()
        assert "768" in ans["text"] or "k=60" in ans["text"]
        assert len(ans["evidenceList"]) >= 1
        slide4_ev = [e for e in ans["evidenceList"] if e.get("slideNumber") == 4]
        assert len(slide4_ev) >= 1
        assert slide4_ev[0]["isSlide"] is True
        assert slide4_ev[0]["elementId"]
        assert slide4_ev[0]["visualRegion"]
        assert len(ans["claims"]) >= 1
        assert any(c.get("evidenceId") for c in ans["claims"])

        # Reload saved conversation history and confirm slide provenance persists
        chat_id = ans["chatId"]
        hist_res = client.get(f"/api/chat/sessions/{chat_id}", headers=headers_a)
        assert hist_res.status_code == 200
        ai_hist_msgs = [m for m in hist_res.json()["data"]["messages"] if m["sender"] == "ai"]
        assert len(ai_hist_msgs) >= 1
        assert any(e.get("slideNumber") == 4 and e.get("elementId") for e in ai_hist_msgs[0]["evidenceList"])
        assert any(c.get("evidenceId") for c in ai_hist_msgs[0]["claims"])

        # 6. Cross-Slide Question Expansion
        cross_res = client.post(
            "/api/chat/ask",
            headers=headers_a,
            json={
                "chat_id": chat_id,
                "question": "Compare slide 1 architecture overview and slide 3 ClaimVerifier entailment.",
                "document_id": doc_id,
            },
        )
        assert cross_res.status_code == 200
        cross_data = cross_res.json()["data"]
        assert cross_data["retrievalDiagnostics"]["slide_expansion_used"] is True
        cited_slides = {e.get("slideNumber") for e in cross_data["evidenceList"]}
        assert 1 in cited_slides and 3 in cited_slides

        # 7. Insufficient Evidence Abstention (Out-of-domain & zero-match slide query)
        ood_res = client.post(
            "/api/chat/ask",
            headers=headers_a,
            json={
                "question": "What is the submarine waffle tariff on slide 2 during Jupiter orbital winter 3099?",
                "document_id": doc_id,
            },
        )
        assert ood_res.status_code == 200
        ood_data = ood_res.json()["data"]
        assert (
            "abstain" in ood_data["text"].lower()
            or "insufficient" in ood_data["text"].lower()
            or "could not locate" in ood_data["text"].lower()
            or "sufficient supporting evidence" in ood_data["text"].lower()
        )
        assert ood_data["evidenceList"] == []
        assert ood_data["claims"] == []

        # 7b. Target slide + speaker notes structural question ("What is covered on slide 1 speaker notes?")
        notes_res = client.post(
            "/api/chat/ask",
            headers=headers_a,
            json={
                "question": "What is covered on slide 1 speaker notes?",
                "document_id": doc_id,
            },
        )
        assert notes_res.status_code == 200
        notes_data = notes_res.json()["data"]
        assert len(notes_data["evidenceList"]) >= 1
        assert notes_data["evidenceList"][0]["slideNumber"] == 1
        assert "768" in notes_data["text"] or "backward" in notes_data["text"].lower() or "postgresql" in notes_data["text"].lower()

        # 8. PPT Research & Education Tasks with Verified Slide References
        for study_task in ("cross_slide_compare", "concept_explain", "quiz", "exam_prep", "mind_map", "rehearsal", "research_summary"):
            st_res = client.post(
                "/api/ppt/study",
                headers=headers_a,
                json={"document_id": doc_id, "task": study_task, "num_questions": 3},
            )
            assert st_res.status_code == 200, f"{study_task} failed: {st_res.text}"
            st_data = st_res.json()["data"]
            assert st_data["task"] == study_task
            assert len(st_data["citations"]) >= 1
            assert all(1 <= s <= 4 for s in st_data["slideReferences"])
            assert all(c.get("slideNumber") in (1, 2, 3, 4) for c in st_data["citations"])

        # 9. Reproducible Labelled Benchmarking Framework
        ds_res = client.get("/api/benchmarks/dataset", headers=headers_a)
        assert ds_res.status_code == 200
        assert ds_res.json()["data"]["casesCount"] >= 5

        bench_res = client.post("/api/benchmarks/run", headers=headers_a, json={"k": 3})
        assert bench_res.status_code == 200
        bench = bench_res.json()["data"]
        assert len(bench["summary"]) == 3
        by_sys = {row["system"]: row for row in bench["summary"]}
        assert "Basic Dense RAG" in by_sys
        assert "Existing Hybrid RAG" in by_sys
        assert "Proposed SAGE-RAG" in by_sys
        sage = by_sys["Proposed SAGE-RAG"]
        assert 0.0 <= sage["precisionAtK"] <= 1.0
        assert 0.0 <= sage["recallAtK"] <= 1.0
        assert 0.0 <= sage["mrr"] <= 1.0
        assert 0.0 <= sage["ndcgAtK"] <= 1.0
        assert sage["avgE2eResponseTimeMs"] > 0

        # 10. Strict Multi-Tenant User Isolation
        assert client.get(f"/api/documents/{doc_id}/slides", headers=headers_b).status_code == 403
        assert client.get(f"/api/documents/{doc_id}/slide-graph", headers=headers_b).status_code == 403
        assert client.get(img_elements[0]["assetEndpoint"], headers=headers_b).status_code == 403
        assert client.post(
            "/api/ppt/study",
            headers=headers_b,
            json={"document_id": doc_id, "task": "quiz"},
        ).status_code == 403
        assert client.post(
            "/api/benchmarks/run",
            headers=headers_b,
            json={
                "k": 3,
                "document_id": doc_id,
                "custom_cases": [{"query": "test", "relevant_slides": [1]}],
            },
        ).status_code == 403

        # Cleanup document & verify PNG asset directory removal
        del_res = client.delete(f"/api/documents/{doc_id}", headers=headers_a)
        assert del_res.status_code == 200
        assert not os.path.exists(os.path.join(ppt_service.ASSETS_ROOT, str(doc_id)))
    finally:
        _cleanup_user(uid_a)
        _cleanup_user(uid_b)


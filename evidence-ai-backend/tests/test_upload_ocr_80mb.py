import io
import os
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor

import docx
import numpy as np
import openpyxl
import psutil
import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from sqlalchemy import select

from app.core.config import settings
from app.database.connection import SessionLocal
from app.main import app
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.services.document_service import document_service
from app.services.ocr_service import ocr_service
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def _new_user_headers(prefix="uocr"):
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@gmail.com"
    auth = register_verify_and_login(client, f"{prefix} Tester", email, "StrongPass@123!")
    return {"Authorization": f"Bearer {auth['access_token']}"}, email


def _cleanup_user(email: str):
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


def _load_font(size=34, devanagari=False):
    candidates = (
        [
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\NirmalaB.ttf",
            r"C:\Windows\Fonts\mangal.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
        if devanagari
        else [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf"]
    )
    for c in candidates:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _make_scanned_pdf(lines, num_pages=1, pad_bytes=0, devanagari=False, target_path=None):
    """Render pure raster image pages into a PDF (NO text layer!) so real OCR must execute."""
    pdf = fitz.open()
    font = _load_font(size=34, devanagari=devanagari)
    for p_idx in range(num_pages):
        img = Image.new("RGB", (1400, 900), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        y = 100
        draw.text((80, y), f"Page {p_idx + 1}", fill=(20, 20, 20), font=font)
        y += 80
        for line in lines:
            draw.text((80, y), line, fill=(10, 10, 10), font=font)
            y += 70
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        pg = pdf.new_page(width=700, height=450)
        pg.insert_image(pg.rect, stream=buf.getvalue())

    raw = pdf.tobytes()
    pdf.close()

    # Optional harmless PDF trailing comment padding (valid PDF!) to exact byte target
    if pad_bytes > 0 and len(raw) < pad_bytes:
        raw += b"\n%" + (b"0" * max(0, pad_bytes - len(raw) - 3)) + b"\n"

    if target_path:
        with open(target_path, "wb") as f:
            f.write(raw)
        return target_path
    return raw


def _make_searchable_pdf(text, num_pages=2, pad_bytes=0, password=None, target_path=None):
    pdf = fitz.open()
    for i in range(num_pages):
        pg = pdf.new_page()
        pg.insert_text((50, 72), f"Page {i + 1}: {text}", fontsize=12)
    if password:
        raw = pdf.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password)
    else:
        raw = pdf.tobytes()
    pdf.close()
    if pad_bytes > 0 and len(raw) < pad_bytes and not password:
        raw += b"\n%" + (b"0" * max(0, pad_bytes - len(raw) - 3)) + b"\n"
    if target_path:
        with open(target_path, "wb") as f:
            f.write(raw)
        return target_path
    return raw


def _make_large_docx(pad_mb=4):
    buf = io.BytesIO()
    d = docx.Document()
    for i in range(40):
        d.add_paragraph(f"EvidenceAI Large DOCX Paragraph {i + 1}: Hybrid pgvector BM25 retrieval with neural NLI verification.")
    d.save(buf)
    # Add valid stored ZIP comment/extra padding entry inside DOCX to reach realistic MB without decompression bomb
    buf.seek(0)
    out = io.BytesIO()
    with zipfile.ZipFile(buf, "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("word/media/pad.bin", b"\xab" * (pad_mb * 1024 * 1024))
    return out.getvalue()


def _make_large_pptx(pad_mb=4):
    buf = io.BytesIO()
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Large Deck Enterprise Test"
    s.placeholders[1].text = "EvidenceAI supports 80 MB streaming uploads and automatic Tesseract OCR."
    prs.save(buf)
    buf.seek(0)
    out = io.BytesIO()
    with zipfile.ZipFile(buf, "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("ppt/media/pad.bin", b"\xcd" * (pad_mb * 1024 * 1024))
    return out.getvalue()


def _make_large_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "LargeData"
    ws.append(["Record", "Category", "Revenue", "Latency_ms"])
    for i in range(250):
        ws.append([f"Item-{i}", "Enterprise", 100 + (i % 50), 20 + (i % 30)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_ocr_capabilities_and_upload_config():
    assert settings.MAX_UPLOAD_SIZE_MB == 80
    caps = ocr_service.get_capabilities()
    assert caps["available"] is True, f"OCR unavailable: {caps}"
    assert "eng" in caps["languages_available"]
    assert "hin" in caps["languages_available"]

    headers, email = _new_user_headers("cfg")
    try:
        r = client.get("/api/documents/upload/config", headers=headers)
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["maxUploadSizeMb"] == 80
        assert "pdf" in data["supportedFormats"] and "pptx" in data["supportedFormats"]
        assert data["ocr"]["available"] is True
    finally:
        _cleanup_user(email)


def test_size_limits_80mb_accepted_81mb_rejected_and_streaming():
    headers, email = _new_user_headers("sz")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            # 1. 81 MB PDF MUST be rejected cleanly with HTTP 413
            p81 = _make_searchable_pdf("Oversized test", num_pages=1, pad_bytes=81 * 1024 * 1024, target_path=os.path.join(tmp, "big81.pdf"))
            with open(p81, "rb") as f:
                r81 = client.post("/api/documents/upload", headers=headers, files={"file": ("big81.pdf", f, "application/pdf")})
            assert r81.status_code == 413, f"Expected 413 got {r81.status_code}: {r81.text}"
            assert "80 MB" in r81.json()["message"]

            # 2. 80 MB PDF (slightly under boundary) MUST succeed!
            p80 = _make_searchable_pdf("Exact 80 MB enterprise PDF verification document", num_pages=1, pad_bytes=80 * 1024 * 1024, target_path=os.path.join(tmp, "ok80.pdf"))
            proc = psutil.Process(os.getpid())
            rss_before = proc.memory_info().rss / (1024 * 1024)
            t0 = time.perf_counter()
            with open(p80, "rb") as f:
                r80 = client.post("/api/documents/upload", headers=headers, files={"file": ("ok80.pdf", f, "application/pdf")})
            elapsed = time.perf_counter() - t0
            rss_after = proc.memory_info().rss / (1024 * 1024)
            assert r80.status_code == 201, f"Expected 201 for 80MB got {r80.status_code}: {r80.text}"
            assert r80.json()["data"]["status"] == "Indexed"
            assert r80.json()["data"]["processingStage"] == "completed"
            print(f"[BENCH] 80MB PDF upload+index: {elapsed:.2f}s | RSS delta: {rss_after - rss_before:.1f} MB")

            # Verify zero stray .part files left in storage/uploads
            parts = [n for n in os.listdir(settings.UPLOAD_DIR) if n.endswith(".part")]
            assert not parts, f"Leftover temp .part files: {parts}"
        finally:
            _cleanup_user(email)


def test_real_ocr_english_hindi_mixed_and_rag_search():
    headers, email = _new_user_headers("ocrml")
    try:
        # English scanned PDF
        en_pdf = _make_scanned_pdf(
            ["EvidenceAI Automated OCR Verification", "Cloud computing provides scalable elastic resources."],
            num_pages=1,
        )
        r_en = client.post("/api/documents/upload", headers=headers, files={"file": ("scanned_en.pdf", en_pdf, "application/pdf")})
        assert r_en.status_code == 201, r_en.text
        en_doc = r_en.json()["data"]
        assert en_doc["ocrUsed"] is True
        assert en_doc["ocrPagesCount"] == 1
        assert en_doc["ocrConfidence"] is not None and en_doc["ocrConfidence"] > 40

        # Verify OCR content is searchable via RAG chat
        chat_res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={"question": "What does cloud computing provide?", "document_id": en_doc["id"]},
        )
        assert chat_res.status_code == 200
        assert "scalable" in chat_res.json()["data"]["text"].lower() or "elastic" in chat_res.json()["data"]["text"].lower()

        # Hindi scanned PDF (Devanagari)
        hi_pdf = _make_scanned_pdf(
            ["क्लाउड कंप्यूटिंग से डेटा सुरक्षित रहता है", "यह दस्तावेज हिंदी भाषा में है"],
            num_pages=1,
            devanagari=True,
        )
        r_hi = client.post("/api/documents/upload", headers=headers, files={"file": ("scanned_hi.pdf", hi_pdf, "application/pdf")})
        assert r_hi.status_code == 201, r_hi.text
        hi_doc = r_hi.json()["data"]
        assert hi_doc["ocrUsed"] is True

        # Mixed Hindi-English scanned PDF
        mix_pdf = _make_scanned_pdf(
            ["EvidenceAI Hybrid OCR System", "भारत में AI और डेटा एनालिटिक्स तेजी से बढ़ रहे हैं"],
            num_pages=1,
            devanagari=True,
        )
        r_mix = client.post("/api/documents/upload", headers=headers, files={"file": ("scanned_mix.pdf", mix_pdf, "application/pdf")})
        assert r_mix.status_code == 201, r_mix.text
        mix_doc = r_mix.json()["data"]
        assert mix_doc["ocrUsed"] is True

        # Verify embedding dimension invariant = 768 on all OCR chunks
        db = SessionLocal()
        try:
            for d_id in (en_doc["id"], hi_doc["id"], mix_doc["id"]):
                chks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == d_id)).all())
                assert chks
                for ch in chks:
                    assert ch.embedding_model == "Xenova/multilingual-e5-base"
                    assert ch.embedding_version == "1.0.0"
                    assert ch.embedding_dimension == 768
                    assert ch.metadata_json and ch.metadata_json.get("ocr_used") is True
        finally:
            db.close()
    finally:
        _cleanup_user(email)


def test_corrupted_encrypted_disguised_and_retry_without_duplicates():
    headers, email = _new_user_headers("sec")
    try:
        # Corrupted PDF
        bad_pdf = b"%PDF-1.4\nthis is definitely corrupted garbage bytes not a real pdf structure"
        r_bad = client.post("/api/documents/upload", headers=headers, files={"file": ("corrupt.pdf", bad_pdf, "application/pdf")})
        assert r_bad.status_code == 422

        # Disguised executable claiming to be PDF
        exe_fake = b"MZ\x90\x00\x03\x00\x00\x00fake executable payload"
        r_exe = client.post("/api/documents/upload", headers=headers, files={"file": ("evil.pdf", exe_fake, "application/pdf")})
        assert r_exe.status_code == 422

        # Password-protected PDF
        enc_pdf = _make_searchable_pdf("Secret content", num_pages=1, password="LockedPassword!9")
        r_enc = client.post("/api/documents/upload", headers=headers, files={"file": ("locked.pdf", enc_pdf, "application/pdf")})
        assert r_enc.status_code == 422
        assert "password" in r_enc.json()["message"].lower()

        # Retry idempotency: no duplicate chunks!
        ok_pdf = _make_searchable_pdf("Retry idempotency test document verifying zero duplicate chunks.", num_pages=2)
        r_ok = client.post("/api/documents/upload", headers=headers, files={"file": ("retry_doc.pdf", ok_pdf, "application/pdf")})
        assert r_ok.status_code == 201
        doc_id = r_ok.json()["data"]["id"]
        orig_chunks = r_ok.json()["data"]["chunks"]

        ret = client.post(f"/api/documents/{doc_id}/retry?async_mode=false", headers=headers)
        assert ret.status_code == 202
        assert ret.json()["data"]["chunks"] == orig_chunks
        assert ret.json()["data"]["retryCount"] == 1
    finally:
        _cleanup_user(email)


def test_large_office_async_polling_and_concurrent_users():
    headers_a, email_a = _new_user_headers("conca")
    headers_b, email_b = _new_user_headers("concb")
    try:
        docx_bytes = _make_large_docx(pad_mb=4)
        pptx_bytes = _make_large_pptx(pad_mb=4)
        xlsx_bytes = _make_large_xlsx()

        # Test concurrent uploads from 2 distinct users
        def _upload(hdrs, fname, content, mime):
            return client.post(
                "/api/documents/upload?async_mode=true",
                headers=hdrs,
                files={"file": (fname, content, mime)},
            )

        with ThreadPoolExecutor(max_workers=3) as ex:
            fa = ex.submit(_upload, headers_a, "big_a.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            fb = ex.submit(_upload, headers_b, "big_b.pptx", pptx_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation")
            fc = ex.submit(_upload, headers_a, "big_c.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            ra, rb, rc = fa.result(), fb.result(), fc.result()

        assert ra.status_code == 202 and rb.status_code == 202 and rc.status_code == 202
        id_a, id_b, id_c = ra.json()["data"]["id"], rb.json()["data"]["id"], rc.json()["data"]["id"]

        # Cross-tenant isolation on /status and /retry
        assert client.get(f"/api/documents/{id_a}/status", headers=headers_b).status_code == 403
        assert client.post(f"/api/documents/{id_a}/retry", headers=headers_b).status_code == 403

        # Poll all 3 until completed
        for hdrs, did in ((headers_a, id_a), (headers_b, id_b), (headers_a, id_c)):
            done = False
            for _ in range(90):
                st = client.get(f"/api/documents/{did}/status", headers=hdrs).json()["data"]
                if st["processingStage"] == "completed":
                    done = True
                    break
                assert st["processingStage"] != "failed", f"Doc {did} failed: {st}"
                time.sleep(0.5)
            assert done, f"Doc {did} did not complete in time"
    finally:
        _cleanup_user(email_a)
        _cleanup_user(email_b)


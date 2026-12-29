"""Real performance benchmark for EvidenceAI 80 MB Upload + Hybrid OCR pipeline (including user's real scanned PDF!)."""
import glob
import io
import json
import os
import sys
import tempfile
import time
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import psutil
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

from app.main import app  # noqa: F401 - initializes package graph cleanly
from app.services.extraction_service import extraction_service
from app.services.ocr_service import ocr_service
from app.services.embedding_service import embedding_service
from app.services.chunking_service import chunking_service


def _measure_rss_mb():
    return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)


def _make_padded_pdf(path, scanned=False, size_mb=5, num_pages=2):
    pdf = fitz.open()
    for i in range(num_pages):
        pg = pdf.new_page(width=612, height=792)
        if scanned:
            img = Image.new("RGB", (1200, 800), color=(255, 255, 255))
            d = ImageDraw.Draw(img)
            try:
                font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 36)
            except Exception:
                font = ImageFont.load_default()
            d.text((80, 120), f"Scanned Benchmark Page {i+1}", fill=(0, 0, 0), font=font)
            d.text((80, 200), "Cloud computing offers elastic scaling and high availability.", fill=(0, 0, 0), font=font)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            pg.insert_image(pg.rect, stream=buf.getvalue())
        else:
            pg.insert_text((50, 72), f"Searchable Benchmark Page {i+1}: EvidenceAI supports 80 MB uploads with pgvector.", fontsize=12)
    raw = pdf.tobytes()
    pdf.close()
    target = size_mb * 1024 * 1024
    if len(raw) < target:
        raw += b"\n%" + (b"0" * max(0, target - len(raw) - 3)) + b"\n"
    with open(path, "wb") as f:
        f.write(raw)
    return os.path.getsize(path)


def main():
    results = {"ocr_capabilities": ocr_service.get_capabilities(), "benchmarks": []}
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)

    # 1. Test REAL user scanned PDF (`clode computing_compressed.pdf` — 18 pages, 5.73 MB!)
    clode_matches = sorted(glob.glob(os.path.join("storage", "uploads", "*clode*.pdf")))
    if clode_matches:
        cpath = clode_matches[0]
        c_size = os.path.getsize(cpath)
        rss0 = _measure_rss_mb()
        t0 = time.perf_counter()
        pages, meta = extraction_service.extract_document_with_meta(cpath, "pdf")
        ext_ms = (time.perf_counter() - t0) * 1000.0
        rss1 = _measure_rss_mb()
        cpu_pct = proc.cpu_percent(interval=None)

        t_chk = time.perf_counter()
        chunks = chunking_service.create_chunks(pages, document_id="bench-clode", source_filename="clode computing_compressed.pdf")
        chk_ms = (time.perf_counter() - t_chk) * 1000.0

        t_emb = time.perf_counter()
        vecs = embedding_service.embed_documents([c["content"] for c in chunks[:16]])
        emb_ms = (time.perf_counter() - t_emb) * 1000.0

        sample_txt = next((p["text"][:220].replace("\n", " ") for p in pages if p["text"]), "")
        results["real_user_clode_pdf"] = {
            "file": os.path.basename(cpath),
            "size_mb": round(c_size / (1024 * 1024), 2),
            "pages": len(pages),
            "ocr_pages": meta.get("ocr_pages_count"),
            "extraction_mode": meta.get("extraction_mode"),
            "ocr_confidence_avg": meta.get("ocr_confidence"),
            "total_chars": sum(len(p["text"]) for p in pages),
            "chunks_created": len(chunks),
            "embedding_dim": len(vecs[0]) if vecs else 0,
            "ocr_total_ms": round(ext_ms, 1),
            "ocr_ms_per_page": round(ext_ms / max(len(pages), 1), 1),
            "chunking_ms": round(chk_ms, 1),
            "embedding_16_chunks_ms": round(emb_ms, 1),
            "rss_before_mb": round(rss0, 1),
            "rss_after_mb": round(rss1, 1),
            "cpu_pct_sample": round(cpu_pct, 1),
            "sample_text": sample_txt,
        }

    # 2. Synthetic 5 MB & 50 MB searchable + scanned PDFs
    with tempfile.TemporaryDirectory() as tmp:
        specs = [
            ("5mb_searchable_pdf", False, 5, 2),
            ("5mb_scanned_pdf", True, 5, 2),
            ("50mb_searchable_pdf", False, 50, 2),
            ("50mb_scanned_pdf", True, 50, 2),
        ]
        for label, is_scanned, size_mb, num_pages in specs:
            p = os.path.join(tmp, f"{label}.pdf")
            sz = _make_padded_pdf(p, scanned=is_scanned, size_mb=size_mb, num_pages=num_pages)
            rss0 = _measure_rss_mb()
            t0 = time.perf_counter()
            pages, meta = extraction_service.extract_document_with_meta(p, "pdf")
            ms = (time.perf_counter() - t0) * 1000.0
            rss1 = _measure_rss_mb()
            results["benchmarks"].append({
                "scenario": label,
                "size_mb": round(sz / (1024 * 1024), 2),
                "pages": len(pages),
                "mode": meta.get("extraction_mode"),
                "ocr_pages": meta.get("ocr_pages_count"),
                "ocr_conf": meta.get("ocr_confidence"),
                "extract_ocr_ms": round(ms, 1),
                "ms_per_page": round(ms / max(len(pages), 1), 1),
                "throughput_mb_per_s": round((sz / (1024 * 1024)) / max(ms / 1000.0, 0.001), 2),
                "rss_delta_mb": round(rss1 - rss0, 1),
            })

    out_file = os.path.join("storage", "eval_upload_ocr_benchmarks.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

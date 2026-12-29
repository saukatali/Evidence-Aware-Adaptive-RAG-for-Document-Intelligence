from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import time
from app.core.config import settings
from app.core.observability import metrics
from app.core.redis_client import redis_service
from app.database.connection import get_db, check_db_connection, engine
from app.rag.answer_generator import answer_generator
from app.rag.reranker import reranker
from app.rag.claim_verifier import claim_verifier
from app.services.embedding_service import embedding_service
from app.services.ocr_service import ocr_service
from app.services.ppt_service import ppt_service

router = APIRouter(tags=["Health"])

_PROBE_CACHE = {"ts": 0.0, "data": None}


def _check_pgvector_status() -> dict:
    try:
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                return {"status": "Unavailable", "version": None, "details": "SQLite mode active"}
            ver = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector';")).scalar()
            if ver:
                return {"status": "Available", "version": str(ver), "details": f"pgvector v{ver} loaded"}
            return {"status": "Unavailable", "version": None, "details": "vector extension not installed"}
    except Exception as e:
        return {"status": "Error", "version": None, "details": str(e)[:140]}


@router.get("/health")
@router.get("/healthz")
@router.get("/api/health")
def health_check(
    live_gemini_probe: bool = Query(
        False,
        description="Run live Gemini API text & vision probe (cached 180s unless uncached)"
    )
):
    db_info = check_db_connection()
    is_healthy = db_info.get("status") == "connected"
    pgvector_info = _check_pgvector_status()
    ppt_caps = ppt_service.get_multimodal_capabilities()
    gemini_configured = answer_generator.is_gemini_configured()
    reranker_status = reranker.get_status()
    verifier_status = claim_verifier.get_status()
    embedding_status = embedding_service.get_status()
    ocr_status = ocr_service.get_capabilities()
    redis_status = redis_service.get_status()
    gemini_health = answer_generator.get_provider_health()

    probe = answer_generator.last_probe_result
    if live_gemini_probe:
        now = time.monotonic()
        if _PROBE_CACHE["data"] and (now - _PROBE_CACHE["ts"]) < 180.0 and gemini_configured:
            probe = _PROBE_CACHE["data"]
        else:
            probe = answer_generator.probe_live_capabilities(test_vision=True)
            _PROBE_CACHE["ts"] = now
            _PROBE_CACHE["data"] = probe

    if not gemini_configured:
        gem_api_status = "Not configured"
        gem_text_status = "Not configured"
        gem_vision_status = "Not configured"
        gem_details = "GEMINI_API_KEY is not set in backend environment."
    elif probe:
        gem_api_status = probe.get("gemini_api", "Unavailable")
        gem_text_status = probe.get("gemini_text_generation", "Unavailable")
        gem_vision_status = probe.get("gemini_vision", "Unavailable")
        gem_details = probe.get("details")
    else:
        gem_api_status = "Available"
        gem_text_status = "Available"
        gem_vision_status = "Available" if ppt_caps.get("multimodal_vision_available") else "Not configured"
        gem_details = "API key configured (click live probe to verify model permissions)."

    capabilities_matrix = [
        {"key": "gemini_api", "label": "Gemini API Connection", "status": gem_api_status, "detail": gem_details},
        {"key": "gemini_text_generation", "label": "Gemini Text Generation", "status": gem_text_status, "detail": f"Model: {settings.GEMINI_MODEL}"},
        {"key": "gemini_vision", "label": "Gemini Vision", "status": gem_vision_status, "detail": f"Vision model: {getattr(settings, 'GEMINI_VISION_MODEL', settings.GEMINI_MODEL)}"},
        {"key": "postgresql", "label": "PostgreSQL", "status": "Available" if is_healthy else "Error", "detail": db_info.get("version") or db_info.get("message")},
        {"key": "pgvector", "label": "pgvector Extension", "status": pgvector_info["status"], "detail": pgvector_info["details"]},
        {"key": "pptx_extraction", "label": "PPTX Extraction", "status": "Available" if ppt_caps.get("python_pptx_available") else "Unavailable", "detail": "python-pptx structured slide/shape/table/chart/notes parser"},
        {"key": "libreoffice", "label": "LibreOffice", "status": "Available" if ppt_caps.get("libreoffice_available") else "Unavailable", "detail": "Headless soffice binary for .ppt conversion & PDF export"},
        {"key": "slide_rendering", "label": "Slide Rendering", "status": "Available" if ppt_caps.get("libreoffice_available") else "Unavailable", "detail": ppt_caps.get("render_mode")},
        {"key": "tesseract_ocr", "label": "Tesseract OCR", "status": "Available" if ocr_status.get("available") else "Unavailable", "detail": f"{ocr_status.get('version') or 'Tesseract'} ({ocr_status.get('effective_languages') or 'no langs'})" if ocr_status.get("available") else "Tesseract binary or traineddata missing"},
        {"key": "slide_knowledge_graph", "label": "Slide Knowledge Graph", "status": "Available" if is_healthy else "Error", "detail": "PostgreSQL slide_concepts & slide_concept_edges store"},
        {"key": "sage_rag_retrieval", "label": "SAGE-RAG Retrieval", "status": "Available" if is_healthy else "Error", "detail": f"Hybrid pgvector ({getattr(settings, 'EMBEDDING_DIMENSION', 768)}-d) + BM25 RRF"},
        {"key": "neural_reranker", "label": "Neural Cross-Encoder Reranker", "status": "Available" if reranker_status.get("available") else "Fallback", "detail": reranker_status.get("error") or f"{reranker_status.get('model')} ({reranker_status.get('backend')})"},
        {"key": "claim_verifier", "label": "Claim-Level NLI Verifier", "status": "Available" if verifier_status.get("available") else "Fallback", "detail": verifier_status.get("error") or f"{verifier_status.get('model')} ({verifier_status.get('backend')})"},
        {"key": "embedding_service", "label": "Embedding Service", "status": "Available" if embedding_status.get("available") else "Error", "detail": embedding_status.get("error") or f"{embedding_status.get('provider')}/{embedding_status.get('model')}@{embedding_status.get('version')} ({embedding_status.get('dimension')}-d)"},
        {"key": "redis", "label": "Redis Infrastructure", "status": "Available" if redis_status.get("available") else "Fallback", "detail": redis_status.get("error") or "Connected (rate limits, revocation, shared cache)"},
    ]

    return {
        "success": is_healthy,
        "message": "EvidenceAI API service is operational" if is_healthy else "EvidenceAI service degraded",
        "data": {
            "app_name": settings.APP_NAME,
            "environment": settings.APP_ENV,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "database": db_info,
            "pgvector": pgvector_info,
            "models": {
                "gemini_model": settings.GEMINI_MODEL,
                "gemini_vision_model": getattr(settings, "GEMINI_VISION_MODEL", settings.GEMINI_MODEL),
                "gemini_fallback_model": getattr(settings, "GEMINI_FALLBACK_MODEL", settings.GEMINI_MODEL),
                "gemini_configured": gemini_configured,
                "gemini_api_status": gem_api_status,
                "multimodal_vision_available": gem_vision_status == "Available",
                "embedding_model": settings.EMBEDDING_MODEL,
                "embedding_provider": embedding_status.get("provider"),
                "embedding_version": embedding_status.get("version"),
                "embedding_dimension": getattr(settings, "EMBEDDING_DIMENSION", 768),
                "embedding_status": embedding_status,
                "redis_status": redis_status,
                "gemini_provider_health": gemini_health,
                "reranker_model": settings.RERANKER_MODEL,
                "reranker_status": reranker_status,
                "claim_verifier_model": getattr(settings, "CLAIM_VERIFIER_MODEL", "Xenova/nli-deberta-v3-xsmall"),
                "claim_verifier_status": verifier_status,
            },
            "ppt_capabilities": ppt_caps,
            "ocr_capabilities": ocr_status,
            "max_upload_size_mb": int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 80)),
            "capabilities": capabilities_matrix,
            "rag_config": {
                "rrf_k": settings.RRF_K,
                "min_top_k": settings.RETRIEVAL_MIN_TOP_K,
                "max_top_k": settings.RETRIEVAL_MAX_TOP_K,
            },
        },
    }


@router.get("/metrics", tags=["Observability"])
def get_metrics(format: str = Query("json", description="json or prom")):
    emb_meta = embedding_service.get_metadata()
    redis_st = redis_service.get_status()
    gem_health = answer_generator.get_provider_health()
    rr_enc = getattr(reranker, "_cross_encoder", None)
    nli_enc = getattr(claim_verifier, "_nli_encoder", None)

    def _hit_rate(hits: int, misses: int) -> float:
        total = hits + misses
        return round(hits / total, 4) if total > 0 else 0.0

    caches = {
        "embedding": {
            "hits": embedding_service.cache_hits,
            "misses": embedding_service.cache_misses,
            "hit_rate": _hit_rate(embedding_service.cache_hits, embedding_service.cache_misses),
        },
        "reranker": {
            "hits": getattr(rr_enc, "cache_hits", 0),
            "misses": getattr(rr_enc, "cache_misses", 0),
            "hit_rate": _hit_rate(getattr(rr_enc, "cache_hits", 0), getattr(rr_enc, "cache_misses", 0)),
        },
        "nli_verifier": {
            "hits": getattr(nli_enc, "cache_hits", 0),
            "misses": getattr(nli_enc, "cache_misses", 0),
            "hit_rate": _hit_rate(getattr(nli_enc, "cache_hits", 0), getattr(nli_enc, "cache_misses", 0)),
        },
        "redis_shared": {
            "hits": redis_st.get("cache_hits", 0),
            "misses": redis_st.get("cache_misses", 0),
            "hit_rate": _hit_rate(redis_st.get("cache_hits", 0), redis_st.get("cache_misses", 0)),
        },
    }
    snap = metrics.snapshot(extra={
        "embedding": emb_meta,
        "redis": {"available": redis_st["available"], "backend": redis_st["backend"]},
        "gemini": gem_health,
        "caches": caches,
    })

    if format.lower() == "prom":
        lines = [
            f'evidenceai_redis_available {1 if redis_st["available"] else 0}',
            f'evidenceai_embedding_cache_hit_rate {caches["embedding"]["hit_rate"]}',
            f'evidenceai_reranker_cache_hit_rate {caches["reranker"]["hit_rate"]}',
            f'evidenceai_nli_cache_hit_rate {caches["nli_verifier"]["hit_rate"]}',
            f'evidenceai_gemini_failures_total {gem_health["total_failures"]}',
            f'evidenceai_gemini_retries_total {gem_health["total_retries"]}',
        ]
        for stage, st in (snap.get("latencies") or {}).items():
            safe_stage = stage.replace("-", "_")
            lines.append(f'evidenceai_stage_avg_ms{{stage="{safe_stage}"}} {st["avg_ms"]}')
            lines.append(f'evidenceai_stage_p95_ms{{stage="{safe_stage}"}} {st["p95_ms"]}')
        for cname, cval in (snap.get("counters") or {}).items():
            lines.append(f'evidenceai_{cname}_total {cval}')
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    return {"success": True, "data": snap}


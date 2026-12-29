import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import (
    EvidenceAIException,
    evidenceai_exception_handler,
    validation_exception_handler,
    generic_exception_handler
)
from app.database.connection import check_db_connection
from app.api.routes import health, auth, documents, chat, evidence, analytics, research, search, export, ppt, benchmarks, intelligence


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup tasks
    logger.info(f"Starting {settings.APP_NAME} in {settings.APP_ENV} mode...")
    
    # Ensure upload directory exists
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    logger.info(f"Upload directory ensured at: {os.path.abspath(settings.UPLOAD_DIR)}")
    
    # Check Database connection
    db_status = check_db_connection()
    if db_status.get("status") == "connected":
        logger.info("Database connection verified successfully.")
    else:
        logger.warning(f"Database connection issue on startup: {db_status.get('message')}")

    # Security enforcement (never print secret values)
    if settings.APP_ENV.lower() == "production":
        bad_secret = (
            "development_secret_key" in (settings.JWT_SECRET_KEY or "")
            or "REPLACE_WITH" in (settings.JWT_SECRET_KEY or "")
            or len(settings.JWT_SECRET_KEY or "") < 32
        )
        strict_mode = bool(getattr(settings, "STRICT_PRODUCTION_CHECKS", True))
        if bad_secret:
            msg = "SECURITY ERROR: Default, placeholder, or short (<32 char) JWT_SECRET_KEY is disallowed in production mode."
            if strict_mode:
                logger.error(msg)
                raise RuntimeError(msg)
            logger.warning(msg)
        if settings.DEBUG:
            msg = "SECURITY ERROR: DEBUG=true is disallowed in production mode."
            if strict_mode:
                logger.error(msg)
                raise RuntimeError(msg)
            logger.warning(msg)
        
    yield
    
    # Shutdown tasks
    logger.info(f"Shutting down {settings.APP_NAME}...")


app = FastAPI(
    title=f"{settings.APP_NAME} — Intelligence You Can Verify",
    description=(
        "Production-grade Evidence-Aware Adaptive RAG Backend for Document Intelligence. "
        "Features hybrid dense/sparse retrieval (pgvector + BM25), reciprocal rank fusion (RRF), "
        "cross-encoder reranking, claim-level evidence verification, and citation traceability."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# CORS Configuration for React Frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response

# Centralized Exception Handlers
app.add_exception_handler(EvidenceAIException, evidenceai_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)

# Register Core Routes
app.include_router(health.router)
app.include_router(auth.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(evidence.router, prefix="/api")
app.include_router(analytics.router, prefix="/api")
app.include_router(research.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(ppt.router, prefix="/api")
app.include_router(benchmarks.router, prefix="/api")
app.include_router(intelligence.router, prefix="/api")


@app.get("/", tags=["Root"])
def root():
    return {
        "success": True,
        "message": f"Welcome to {settings.APP_NAME} API — Intelligence You Can Verify.",
        "data": {
            "version": "1.0.0",
            "documentation": "/docs",
            "health_check": "/health"
        }
    }


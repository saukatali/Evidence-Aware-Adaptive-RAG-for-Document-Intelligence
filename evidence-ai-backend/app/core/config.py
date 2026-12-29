from typing import List, Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "EvidenceAI"
    APP_ENV: str = "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "postgresql+psycopg://postgres:admin@localhost:5432/evidenceai"

    # Security
    JWT_SECRET_KEY: str = "evidenceai_secure_development_secret_key_2026_mca_rag"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Redis & Multi-Worker Coordination
    REDIS_URL: str = ""
    STRICT_PRODUCTION_CHECKS: bool = True

    # Gemini & AI Models
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash"
    GEMINI_FALLBACK_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_VISION_MODEL: str = "gemini-3.5-flash"
    GEMINI_TIMEOUT_SECONDS: int = 25
    GEMINI_MAX_RETRIES: int = 2
    GEMINI_MAX_RETRY_DELAY_SECONDS: float = 8.0
    GEMINI_QUOTA_COOLDOWN_SECONDS: int = 60

    # Consistent Production Embedding Model (Local ONNX default eliminates HTTP 429 & mixed vector spaces)
    EMBEDDING_PROVIDER: str = "onnx"  # "onnx" | "gemini"
    EMBEDDING_MODEL: str = "Xenova/multilingual-e5-base"
    EMBEDDING_VERSION: str = "1.0.0"
    EMBEDDING_DIMENSION: int = 768
    EMBEDDING_MODEL_DIR: str = "storage/models/multilingual-e5-base"
    EMBEDDING_ONNX_FILE: str = "model_quantized.onnx"
    EMBEDDING_BATCH_SIZE: int = 16
    EMBEDDING_MAX_LENGTH: int = 512

    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RERANKER_ENABLED: bool = True
    RERANKER_BATCH_SIZE: int = 16
    RERANKER_MAX_LENGTH: int = 512
    RERANKER_MODEL_DIR: str = "storage/models/ms-marco-MiniLM-L-6-v2"
    RERANKER_ONNX_FILE: str = "model.onnx"
    RERANKER_ALLOW_DOWNLOAD: bool = False
    CLAIM_VERIFIER_NEURAL_ENABLED: bool = True
    CLAIM_VERIFIER_MODEL: str = "Xenova/nli-deberta-v3-xsmall"
    CLAIM_VERIFIER_MODEL_DIR: str = "storage/models/nli-deberta-v3-xsmall"
    CLAIM_VERIFIER_ONNX_FILE: str = "model_quantized.onnx"
    CLAIM_VERIFIER_BATCH_SIZE: int = 12
    CLAIM_VERIFIER_MAX_LENGTH: int = 384
    CLAIM_VERIFIER_ALLOW_DOWNLOAD: bool = False

    # Storage & Large Upload Safeguards
    UPLOAD_DIR: str = "storage/uploads"
    MAX_UPLOAD_SIZE_MB: int = 80
    UPLOAD_STREAM_CHUNK_BYTES: int = 1048576  # 1 MB streaming chunks
    UPLOAD_MAX_PDF_PAGES: int = 500
    UPLOAD_MAX_UNCOMPRESSED_OFFICE_MB: int = 300
    UPLOAD_RATE_LIMIT_PER_MIN: int = 30

    # OCR Configuration (Hybrid PDF Extraction — English, Hindi & Mixed)
    OCR_ENABLED: bool = True
    OCR_ENGINE: str = "tesseract"
    OCR_LANGUAGES: str = "eng+hin"
    OCR_DPI: int = 200
    OCR_MAX_PAGES: int = 200
    OCR_PAGE_TIMEOUT_SECONDS: int = 45
    OCR_MIN_TEXT_CHARS_PER_PAGE: int = 40
    OCR_TESSDATA_DIR: str = "storage/tessdata"
    OCR_DESKEW_ENABLED: bool = True
    OCR_OSD_ROTATION_ENABLED: bool = True
    OCR_MAX_IMAGE_SIDE_PX: int = 3200
    OCR_MAX_RETRY_COUNT: int = 2

    # CORS
    CORS_ORIGINS: Union[str, List[str]] = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    CORS_ORIGIN_REGEX: str = r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$|^https://([a-zA-Z0-9_\-]+\.)*(vercel\.app|netlify\.app)$"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            return [i.strip() for i in v.split(",") if i.strip()]
        return v

    # Email & SMTP Verification
    EMAIL_ENABLED: bool = False
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = ""
    EMAIL_FROM_NAME: str = "EvidenceAI"
    SUPPORT_EMAIL: str = ""
    SMTP_TIMEOUT_SECONDS: int = 15

    # OTP Verification Security
    OTP_EXPIRE_MINUTES: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 60
    OTP_MAX_ATTEMPTS: int = 5
    OTP_MAX_REQUESTS_PER_HOUR: int = 5

    # RAG Engine Parameters
    RRF_K: int = 60
    RETRIEVAL_MIN_TOP_K: int = 3
    RETRIEVAL_MAX_TOP_K: int = 15
    SIMILARITY_THRESHOLD: float = 0.65
    FAITHFULNESS_THRESHOLD: float = 0.85

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()


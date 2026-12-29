import hashlib
import random
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import status

from app.core.config import settings
from app.core.exceptions import EvidenceAIException
from app.core.logging import logger
from app.core.observability import metrics
from app.core.redis_client import redis_service
from app.rag.onnx_embeddings import OnnxSentenceEmbedder

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    _GENAI_AVAILABLE = False


class EmbeddingServiceError(EvidenceAIException):
    """Raised when the configured embedding model fails (no silent incompatible fallback)."""

    def __init__(self, message: str, data: Optional[dict] = None):
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="EMBEDDING_UNAVAILABLE",
            data=data or {},
        )


class EmbeddingService:
    """
    Consistent production embedding service producing L2-normalized 768-dimensional vectors.

    - Default provider: local cached ONNX (`Xenova/multilingual-e5-base`, version `1.0.0`, 768-d)
      eliminating Gemini HTTP 429 failures and guaranteeing one identical vector space across
      English, Hinglish, and multilingual documents and queries.
    - Optional provider: `EMBEDDING_PROVIDER=gemini` (strictly validated; never mixes spaces).
    - NEVER silently falls back to incompatible hashed n-gram vectors during live ingestion/query.
    - L1 thread-safe LRU cache + L2 Redis shared cache for multi-worker deployments.
    """

    DIMENSION = int(getattr(settings, "EMBEDDING_DIMENSION", 768) or 768)

    def __init__(self):
        self._genai_client = None
        self._last_api_key = None
        self._onnx_embedder: Optional[OnnxSentenceEmbedder] = None
        self._cache_lock = threading.Lock()
        self._cache: "OrderedDict[str, List[float]]" = OrderedDict()
        self.cache_hits = 0
        self.cache_misses = 0
        self.last_error: Optional[str] = None

    @property
    def provider(self) -> str:
        return (getattr(settings, "EMBEDDING_PROVIDER", "onnx") or "onnx").strip().lower()

    @property
    def model_name(self) -> str:
        return (settings.EMBEDDING_MODEL or "Xenova/multilingual-e5-base").strip()

    @property
    def model_version(self) -> str:
        return (getattr(settings, "EMBEDDING_VERSION", "1.0.0") or "1.0.0").strip()

    @property
    def dimension(self) -> int:
        return int(getattr(settings, "EMBEDDING_DIMENSION", self.DIMENSION) or self.DIMENSION)

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model_name,
            "version": self.model_version,
            "dimension": self.dimension,
        }

    def get_active_provider(self) -> str:
        return f"{self.provider}/{self.model_name}@{self.model_version} ({self.dimension}-d)"

    def _get_onnx_embedder(self) -> OnnxSentenceEmbedder:
        if self._onnx_embedder is None or self._onnx_embedder.model_name != self.model_name:
            self._onnx_embedder = OnnxSentenceEmbedder(
                model_name=self.model_name,
                model_dir=getattr(settings, "EMBEDDING_MODEL_DIR", "storage/models/multilingual-e5-base"),
                onnx_filename=getattr(settings, "EMBEDDING_ONNX_FILE", "model_quantized.onnx"),
                dimension=self.dimension,
                max_length=getattr(settings, "EMBEDDING_MAX_LENGTH", 512),
                batch_size=getattr(settings, "EMBEDDING_BATCH_SIZE", 16),
            )
        return self._onnx_embedder

    def _get_genai_client(self):
        api_key = (settings.GEMINI_API_KEY or "").strip()
        if not _GENAI_AVAILABLE or not api_key:
            return None
        if self._genai_client is None or self._last_api_key != api_key:
            timeout_ms = int(getattr(settings, "GEMINI_TIMEOUT_SECONDS", 25)) * 1000
            self._genai_client = genai.Client(
                api_key=api_key,
                http_options=genai_types.HttpOptions(timeout=timeout_ms),
            )
            self._last_api_key = api_key
        return self._genai_client

    def get_status(self) -> Dict[str, Any]:
        if self.provider == "onnx":
            emb = self._get_onnx_embedder()
            ok = emb.is_available()
            return {
                **self.get_metadata(),
                "available": ok,
                "error": None if ok else emb.load_error,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
            }
        client = self._get_genai_client()
        ok = client is not None
        return {
            **self.get_metadata(),
            "available": ok,
            "error": None if ok else "GEMINI_API_KEY not configured or google-genai unavailable.",
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
        }

    def _cache_key(self, text: str, input_type: str) -> str:
        raw = f"{self.provider}:{self.model_name}:{self.model_version}:{input_type}:{text}".encode("utf-8", errors="ignore")
        return f"emb:{hashlib.sha256(raw).hexdigest()}"

    def _validate_vectors(self, vectors: List[List[float]]) -> None:
        exp = self.dimension
        for idx, vec in enumerate(vectors):
            if len(vec) != exp:
                raise EmbeddingServiceError(
                    f"Embedding dimension mismatch at index {idx}: got {len(vec)}, expected {exp} for {self.model_name}.",
                    data=self.get_metadata(),
                )

    def embed_query(self, text: str) -> List[float]:
        return self.embed_text(text, input_type="query")

    def embed_text(self, text: str, input_type: str = "query") -> List[float]:
        ckey = self._cache_key(text or "", input_type)
        with self._cache_lock:
            cached = self._cache.get(ckey)
            if cached is not None:
                self._cache.move_to_end(ckey)
                self.cache_hits += 1
                metrics.inc("embedding_cache_hit_l1")
                return cached

        # Check L2 shared Redis cache across FastAPI workers
        shared = redis_service.get_json(ckey)
        if isinstance(shared, list) and len(shared) == self.dimension:
            with self._cache_lock:
                self._cache[ckey] = shared
                self._cache.move_to_end(ckey)
                while len(self._cache) > 512:
                    self._cache.popitem(last=False)
            self.cache_hits += 1
            metrics.inc("embedding_cache_hit_l2")
            return shared

        self.cache_misses += 1
        metrics.inc("embedding_cache_miss")
        results = self.embed_documents([text], input_type=input_type)
        vec = results[0]
        with self._cache_lock:
            self._cache[ckey] = vec
            self._cache.move_to_end(ckey)
            while len(self._cache) > 512:
                self._cache.popitem(last=False)
        redis_service.set_json(ckey, vec, ttl_seconds=86400)
        return vec

    def embed_documents(self, texts: List[str], input_type: str = "passage") -> List[List[float]]:
        if not texts:
            return []

        t0 = time.perf_counter()
        if self.provider == "onnx":
            embedder = self._get_onnx_embedder()
            vecs, err = embedder.encode(texts, input_type=input_type)
            if err or vecs is None:
                self.last_error = err or "ONNX embedding failed."
                metrics.inc("embedding_failures")
                raise EmbeddingServiceError(self.last_error, data=self.get_metadata())
            self._validate_vectors(vecs)
            self.last_error = None
            metrics.observe_latency("embedding", (time.perf_counter() - t0) * 1000.0)
            return vecs

        if self.provider == "gemini":
            client = self._get_genai_client()
            if not client:
                self.last_error = "Gemini embedding provider configured but API key unavailable."
                metrics.inc("embedding_failures")
                raise EmbeddingServiceError(self.last_error, data=self.get_metadata())

            max_retries = max(0, int(getattr(settings, "GEMINI_MAX_RETRIES", 2)))
            max_delay = float(getattr(settings, "GEMINI_MAX_RETRY_DELAY_SECONDS", 8.0))
            last_err = "Unknown Gemini embedding error"
            for attempt in range(max_retries + 1):
                try:
                    embeddings: List[List[float]] = []
                    embed_cfg = genai_types.EmbedContentConfig(output_dimensionality=self.dimension)
                    for i in range(0, len(texts), 20):
                        batch = texts[i:i + 20]
                        response = client.models.embed_content(
                            model=self.model_name,
                            contents=batch,
                            config=embed_cfg,
                        )
                        for emb in response.embeddings:
                            vec = np.asarray(emb.values, dtype=np.float32)
                            if len(vec) != self.dimension:
                                raise EmbeddingServiceError(
                                    f"Gemini embedding dim {len(vec)} != expected {self.dimension}",
                                    data=self.get_metadata(),
                                )
                            norm = float(np.linalg.norm(vec))
                            if norm > 0:
                                vec = vec / norm
                            embeddings.append(vec.tolist())
                    self.last_error = None
                    metrics.observe_latency("embedding", (time.perf_counter() - t0) * 1000.0)
                    return embeddings
                except EmbeddingServiceError:
                    metrics.inc("embedding_failures")
                    raise
                except Exception as exc:
                    err_txt = str(exc)
                    last_err = err_txt[:180]
                    is_transient = any(t in err_txt.upper() for t in ("429", "500", "502", "503", "504", "UNAVAILABLE", "TIMEOUT", "DEADLINE"))
                    if "PER_DAY" in err_txt.upper() or "QUOTA" in err_txt.upper():
                        is_transient = False
                    if is_transient and attempt < max_retries:
                        delay = min(max_delay, (0.5 * (2 ** attempt)) + random.uniform(0.0, 0.4))
                        time.sleep(delay)
                        continue
                    break

            self.last_error = f"Gemini embedding failed ({self.model_name}): {last_err}"
            metrics.inc("embedding_failures")
            metrics.inc("gemini_failures")
            # NEVER silently fall back to incompatible hashed vectors!
            raise EmbeddingServiceError(self.last_error, data=self.get_metadata())

        raise EmbeddingServiceError(f"Unsupported EMBEDDING_PROVIDER '{self.provider}'. Use 'onnx' or 'gemini'.")

    def _generate_dense_vector(self, text: str) -> List[float]:
        """
        Explicit offline-only deterministic hashed vector helper for unit tests/offline eval scripts.
        NEVER invoked automatically by live ingestion or retrieval (prevents mixed vector spaces).
        """
        words = (text or "").lower().split()
        vec = np.zeros(self.dimension, dtype=np.float32)
        if not words:
            vec[0] = 1.0
            return vec.tolist()
        for w in words:
            h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dimension
            sign = 1.0 if ((h >> 8) % 2 == 0) else -1.0
            vec[idx] += sign
        for i in range(len(words) - 1):
            bigram = f"{words[i]}_{words[i+1]}"
            h = int(hashlib.sha256(bigram.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dimension
            sign = 1.0 if ((h >> 8) % 2 == 0) else -1.0
            vec[idx] += sign * 1.5
        for i in range(len(words) - 2):
            trigram = f"{words[i]}_{words[i+1]}_{words[i+2]}"
            h = int(hashlib.sha1(trigram.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dimension
            sign = 1.0 if ((h >> 8) % 2 == 0) else -1.0
            vec[idx] += sign * 1.2
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        else:
            vec[0] = 1.0
        return vec.tolist()

    @staticmethod
    def cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
        a = np.asarray(vec1, dtype=np.float32)
        b = np.asarray(vec2, dtype=np.float32)
        if a.shape != b.shape:
            return 0.0
        norm_a = float(np.linalg.norm(a))
        norm_b = float(np.linalg.norm(b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))


embedding_service = EmbeddingService()

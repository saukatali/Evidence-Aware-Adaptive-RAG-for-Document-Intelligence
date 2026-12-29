import hashlib
import json
import threading
import time
from collections import OrderedDict, defaultdict, deque
from typing import Any, Deque, Dict, Optional, Tuple

from app.core.config import settings
from app.core.logging import logger

try:
    import redis as redis_lib
    _REDIS_PKG_AVAILABLE = True
except ImportError:
    redis_lib = None
    _REDIS_PKG_AVAILABLE = False


class RedisService:
    """
    Production Redis service supporting multi-worker:
    - Sliding-window rate limiting (API & OTP endpoints)
    - JWT token revocation blacklist
    - Shared cache (embeddings / metadata)

    When Redis is unavailable or unconfigured, falls back explicitly to
    process-local thread-safe structures and reports `available=False`
    (never silently claiming Redis is active).
    """

    def __init__(self, redis_url: Optional[str] = None, client: Any = None):
        self.redis_url = (redis_url if redis_url is not None else getattr(settings, "REDIS_URL", "") or "").strip()
        self._client = client
        self._lock = threading.Lock()
        self._last_probe_ts = 0.0
        self._probe_cooldown_sec = 15.0
        self._connected = bool(client is not None)
        self._last_error: Optional[str] = None

        # Process-local fallback structures (clearly surfaced as fallback mode)
        self._local_rl: Dict[str, Deque[float]] = defaultdict(deque)
        self._local_revoked: Dict[str, float] = {}
        self._local_cache: "OrderedDict[str, Tuple[float, str]]" = OrderedDict()
        self._local_cache_max = 512

        # Cache telemetry
        self.cache_hits = 0
        self.cache_misses = 0

    def reset_local(self) -> None:
        """Reset process-local fallback state (intended for isolated test fixtures)."""
        with self._lock:
            self._local_rl.clear()
            self._local_revoked.clear()
            self._local_cache.clear()
            self.cache_hits = 0
            self.cache_misses = 0

    def _get_client(self):
        if self._client is not None and self._connected:
            return self._client
        if not self.redis_url or not _REDIS_PKG_AVAILABLE:
            if not _REDIS_PKG_AVAILABLE:
                self._last_error = "redis Python package not installed"
            else:
                self._last_error = "REDIS_URL not configured"
            self._connected = False
            return None

        now = time.monotonic()
        with self._lock:
            if self._connected and self._client is not None:
                return self._client
            if (now - self._last_probe_ts) < self._probe_cooldown_sec:
                return None
            self._last_probe_ts = now
            try:
                client = redis_lib.Redis.from_url(
                    self.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=0.5,
                    health_check_interval=30,
                )
                client.ping()
                self._client = client
                self._connected = True
                self._last_error = None
                logger.info("Connected to Redis infrastructure service successfully.")
                return client
            except Exception as exc:
                self._connected = False
                self._client = None
                self._last_error = str(exc)[:160]
                logger.warning(f"Redis unavailable ({self._last_error}); using process-local fallback.")
                return None

    def _mark_disconnected(self, exc: Exception) -> None:
        with self._lock:
            self._connected = False
            self._client = None
            self._last_error = str(exc)[:160]
            self._last_probe_ts = time.monotonic()
        logger.warning(f"Redis operation failed ({self._last_error}); degrading to local fallback.")

    def get_status(self) -> Dict[str, Any]:
        client = self._get_client()
        if client is not None:
            try:
                client.ping()
                return {
                    "configured": bool(self.redis_url),
                    "available": True,
                    "backend": "redis",
                    "error": None,
                    "cache_hits": self.cache_hits,
                    "cache_misses": self.cache_misses,
                }
            except Exception as exc:
                self._mark_disconnected(exc)
        return {
            "configured": bool(self.redis_url),
            "available": False,
            "backend": "in_memory_fallback",
            "error": self._last_error,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
        }

    # ---------- Multi-Worker Sliding-Window Rate Limiter ----------

    def check_rate_limit(self, key: str, limit: int, window_seconds: int) -> Tuple[bool, int]:
        client = self._get_client()
        if client is not None:
            now_ms = int(time.time() * 1000)
            window_ms = int(window_seconds * 1000)
            cutoff_ms = now_ms - window_ms
            rkey = f"rl:{key}"
            member = f"{now_ms}:{threading.get_ident()}"
            try:
                pipe = client.pipeline(transaction=True)
                pipe.zremrangebyscore(rkey, 0, cutoff_ms)
                pipe.zcard(rkey)
                _, current_count = pipe.execute()
                if int(current_count) >= limit:
                    oldest = client.zrange(rkey, 0, 0, withscores=True)
                    if oldest:
                        oldest_ms = int(oldest[0][1])
                        retry_after = max(1, int((oldest_ms + window_ms - now_ms) / 1000))
                    else:
                        retry_after = max(1, int(window_seconds))
                    return False, retry_after
                pipe = client.pipeline(transaction=True)
                pipe.zadd(rkey, {member: now_ms})
                pipe.expire(rkey, max(1, int(window_seconds) + 2))
                pipe.execute()
                return True, 0
            except Exception as exc:
                self._mark_disconnected(exc)

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._local_rl[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    # ---------- Token Revocation (Logout / Compromise Protection) ----------

    @staticmethod
    def _token_key(token: str) -> str:
        digest = hashlib.sha256((token or "").encode("utf-8")).hexdigest()
        return f"revoked_tok:{digest}"

    def revoke_token(self, token: str, ttl_seconds: int = 86400) -> bool:
        if not token:
            return False
        ttl = max(1, int(ttl_seconds))
        rkey = self._token_key(token)
        client = self._get_client()
        if client is not None:
            try:
                client.setex(rkey, ttl, "1")
                return True
            except Exception as exc:
                self._mark_disconnected(exc)

        with self._lock:
            self._local_revoked[rkey] = time.time() + ttl
            # Opportunistic pruning of expired entries
            if len(self._local_revoked) > 2048:
                now = time.time()
                expired = [k for k, exp in self._local_revoked.items() if exp <= now]
                for k in expired:
                    self._local_revoked.pop(k, None)
        return True

    def is_token_revoked(self, token: str) -> bool:
        if not token:
            return False
        rkey = self._token_key(token)
        client = self._get_client()
        if client is not None:
            try:
                return bool(client.exists(rkey))
            except Exception as exc:
                self._mark_disconnected(exc)

        with self._lock:
            exp = self._local_revoked.get(rkey)
            if exp is None:
                return False
            if exp <= time.time():
                self._local_revoked.pop(rkey, None)
                return False
            return True

    # ---------- Shared JSON Cache (L2 Redis + Local Fallback) ----------

    def get_json(self, key: str) -> Optional[Any]:
        rkey = f"cache:{key}"
        client = self._get_client()
        if client is not None:
            try:
                raw = client.get(rkey)
                if raw is not None:
                    self.cache_hits += 1
                    return json.loads(raw)
                self.cache_misses += 1
                return None
            except Exception as exc:
                self._mark_disconnected(exc)

        with self._lock:
            entry = self._local_cache.get(rkey)
            if entry is None:
                self.cache_misses += 1
                return None
            exp, raw = entry
            if exp <= time.time():
                self._local_cache.pop(rkey, None)
                self.cache_misses += 1
                return None
            self._local_cache.move_to_end(rkey)
            self.cache_hits += 1
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 3600) -> bool:
        rkey = f"cache:{key}"
        payload = json.dumps(value)
        ttl = max(1, int(ttl_seconds))
        client = self._get_client()
        if client is not None:
            try:
                client.setex(rkey, ttl, payload)
                return True
            except Exception as exc:
                self._mark_disconnected(exc)

        with self._lock:
            self._local_cache[rkey] = (time.time() + ttl, payload)
            self._local_cache.move_to_end(rkey)
            while len(self._local_cache) > self._local_cache_max:
                self._local_cache.popitem(last=False)
        return True


redis_service = RedisService()


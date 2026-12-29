import json
import math
import threading
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List

from app.core.logging import logger


class ObservabilityRegistry:
    """
    Thread-safe structured event logger and latency/counter metrics registry.
    NEVER logs passwords, JWTs, API keys, SMTP credentials, or private document content.
    """

    MAX_SAMPLES = 500
    REDACTED_KEYS = {"password", "jwt", "token", "authorization", "api_key", "secret", "smtp_password", "content", "passage"}

    def __init__(self):
        self._lock = threading.Lock()
        self._latencies: Dict[str, Deque[float]] = defaultdict(lambda: deque(maxlen=self.MAX_SAMPLES))
        self._counters: Dict[str, int] = defaultdict(int)

    def observe_latency(self, stage: str, latency_ms: float) -> None:
        if latency_ms is None or latency_ms < 0:
            return
        with self._lock:
            self._latencies[stage].append(float(latency_ms))

    def inc(self, counter: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[counter] += int(amount)

    def log_event(self, event: str, **fields: Any) -> None:
        safe: Dict[str, Any] = {"event": event}
        for k, v in fields.items():
            if k.lower() in self.REDACTED_KEYS:
                safe[k] = "[REDACTED]"
            else:
                safe[k] = v
        logger.info("METRIC " + json.dumps(safe, default=str))

    @staticmethod
    def _stats(values: List[float]) -> Dict[str, Any]:
        if not values:
            return {"count": 0, "avg_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        ordered = sorted(values)
        idx = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * 0.95) - 1))
        return {
            "count": len(ordered),
            "avg_ms": round(sum(ordered) / len(ordered), 2),
            "p95_ms": round(ordered[idx], 2),
            "max_ms": round(ordered[-1], 2),
        }

    def snapshot(self, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
        with self._lock:
            lat_out = {k: self._stats(list(v)) for k, v in self._latencies.items()}
            cnt_out = dict(self._counters)
        payload: Dict[str, Any] = {
            "latencies": lat_out,
            "counters": cnt_out,
        }
        if extra:
            payload.update(extra)
        return payload


metrics = ObservabilityRegistry()


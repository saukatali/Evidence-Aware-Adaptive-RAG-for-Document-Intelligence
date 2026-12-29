import hashlib
import json
import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.core.logging import logger


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[2]


def resolve_model_dir(configured_dir: str) -> Path:
    """Resolve model directory relative to backend root unless absolute."""
    p = Path(configured_dir)
    if p.is_absolute():
        return p
    cwd_candidate = Path.cwd() / p
    if cwd_candidate.exists():
        return cwd_candidate
    return _backend_root() / p


class CachedOnnxCrossEncoder:
    """
    Lightweight, thread-safe cached ONNX Runtime + HuggingFace `tokenizers` wrapper
    for sequence-pair Transformer Cross-Encoders (reranking and NLI verification).

    Avoids PyTorch/sentence-transformers bloat while executing genuine pretrained
    Cross-Encoder Transformer weights with batched CPU inference.
    """

    def __init__(
        self,
        model_name: str,
        model_dir: str,
        onnx_filename: str = "model.onnx",
        max_length: int = 512,
        batch_size: int = 16,
        enabled: bool = True,
        allow_download: bool = False,
        hf_repo_url: Optional[str] = None,
        hf_onnx_subpath: Optional[str] = None,
    ):
        self.model_name = model_name
        self.model_dir_cfg = model_dir
        self.onnx_filename = onnx_filename
        self.max_length = max(32, int(max_length))
        self.batch_size = max(1, int(batch_size))
        self.enabled = enabled
        self.allow_download = allow_download
        self.hf_repo_url = hf_repo_url
        self.hf_onnx_subpath = hf_onnx_subpath or f"onnx/{onnx_filename}"

        self._lock = threading.Lock()
        self._loaded = False
        self._session = None
        self._tokenizer = None
        self._config: Dict[str, Any] = {}
        self._input_names: List[str] = []
        self._load_error: Optional[str] = None
        self._score_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
        self._cache_max_entries = 2048
        self.cache_hits = 0
        self.cache_misses = 0

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    @property
    def id2label(self) -> Dict[int, str]:
        raw = self._config.get("id2label") or {}
        out: Dict[int, str] = {}
        for k, v in raw.items():
            try:
                out[int(k)] = str(v).lower()
            except (TypeError, ValueError):
                continue
        return out

    def is_available(self) -> bool:
        """Attempt lazy load once and report whether inference session is ready."""
        return self._ensure_loaded()

    def _try_download(self, target_dir: Path) -> Optional[str]:
        if not self.allow_download or not self.hf_repo_url:
            return None
        try:
            import requests

            target_dir.mkdir(parents=True, exist_ok=True)
            downloads = [
                ("config.json", f"{self.hf_repo_url}/config.json"),
                ("tokenizer.json", f"{self.hf_repo_url}/tokenizer.json"),
                (self.onnx_filename, f"{self.hf_repo_url}/{self.hf_onnx_subpath}"),
            ]
            for local_name, url in downloads:
                dest = target_dir / local_name
                if dest.exists() and dest.stat().st_size > 0:
                    continue
                logger.info(f"Downloading ONNX model artifact: {url}")
                resp = requests.get(url, timeout=120)
                resp.raise_for_status()
                dest.write_bytes(resp.content)
            return None
        except Exception as exc:
            return f"Download failed for {self.model_name}: {str(exc)[:180]}"

    def _ensure_loaded(self) -> bool:
        if self._loaded and self._session is not None and self._tokenizer is not None:
            return True
        with self._lock:
            if self._loaded:
                return self._session is not None and self._tokenizer is not None

            if not self.enabled:
                self._load_error = f"Model '{self.model_name}' disabled by configuration."
                self._loaded = True
                return False

            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as exc:
                self._load_error = f"Required ONNX inference dependency missing: {exc}"
                logger.warning(self._load_error)
                self._loaded = True
                return False

            model_dir = resolve_model_dir(self.model_dir_cfg)
            onnx_path = model_dir / self.onnx_filename
            tok_path = model_dir / "tokenizer.json"
            cfg_path = model_dir / "config.json"

            if not (onnx_path.exists() and tok_path.exists()):
                dl_err = self._try_download(model_dir)
                if dl_err:
                    self._load_error = dl_err
                    logger.warning(self._load_error)
                    self._loaded = True
                    return False

            if not onnx_path.exists():
                self._load_error = f"ONNX model file not found: {onnx_path}"
                logger.warning(self._load_error)
                self._loaded = True
                return False

            if not tok_path.exists():
                self._load_error = f"Tokenizer file not found: {tok_path}"
                logger.warning(self._load_error)
                self._loaded = True
                return False

            try:
                if cfg_path.exists():
                    with cfg_path.open("r", encoding="utf-8") as fh:
                        self._config = json.load(fh)

                tokenizer = Tokenizer.from_file(str(tok_path))
                pad_id = int(self._config.get("pad_token_id", 0) or 0)
                if hasattr(tokenizer, "enable_truncation"):
                    tokenizer.enable_truncation(max_length=self.max_length)
                    tokenizer.enable_padding(pad_id=pad_id, pad_token="[PAD]")
                else:
                    from tokenizers import Padding, Truncation
                    pad_token = str(self._config.get("pad_token") or "[PAD]")
                    tokenizer.truncation = Truncation(max_length=self.max_length)
                    tokenizer.padding = Padding(pad_id=pad_id, pad_token=pad_token)
                    tokenizer = tokenizer.compile()

                sess_opts = ort.SessionOptions()
                sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                # Keep thread footprint modest for server concurrency
                cpu_count = os.cpu_count() or 2
                sess_opts.intra_op_num_threads = max(1, min(4, cpu_count))

                session = ort.InferenceSession(
                    str(onnx_path),
                    sess_options=sess_opts,
                    providers=["CPUExecutionProvider"],
                )
                self._tokenizer = tokenizer
                self._session = session
                self._input_names = [inp.name for inp in session.get_inputs()]
                self._load_error = None
                self._loaded = True
                logger.info(
                    f"Loaded cached ONNX Cross-Encoder '{self.model_name}' from {onnx_path} "
                    f"(inputs={self._input_names}, batch_size={self.batch_size})"
                )
                return True
            except MemoryError as exc:
                self._load_error = f"Insufficient memory loading '{self.model_name}': {exc}"
                logger.warning(self._load_error)
                self._loaded = True
                return False
            except Exception as exc:
                self._load_error = f"Failed to load ONNX Cross-Encoder '{self.model_name}': {str(exc)[:200]}"
                logger.warning(self._load_error)
                self._loaded = True
                return False

    def reset(self) -> None:
        """Clear cached state (useful for unit tests simulating reload or unavailability)."""
        with self._lock:
            self._loaded = False
            self._session = None
            self._tokenizer = None
            self._config = {}
            self._input_names = []
            self._load_error = None
            self._score_cache.clear()
            self.cache_hits = 0
            self.cache_misses = 0

    def _pair_cache_key(self, a: str, b: str) -> str:
        payload = f"{self.model_name}\x00{a[:2000]}\x00{b[:2000]}".encode("utf-8", errors="ignore")
        return hashlib.sha256(payload).hexdigest()

    def predict_batch(
        self,
        pairs: List[Tuple[str, str]],
        batch_size: Optional[int] = None,
    ) -> Tuple[Optional[np.ndarray], int, Optional[str]]:
        """
        Run batched sequence-pair inference with:
        1. Exact-pair bounded LRU cache (eliminates redundant ONNX passes across retries/expansion).
        2. Length-sorted micro-batching (minimizes attention padding overhead with zero accuracy loss).
        Returns (logits_array, num_batches, error_message).
        """
        if not pairs:
            return np.zeros((0, 1), dtype=np.float32), 0, None

        if not self._ensure_loaded():
            return None, 0, self._load_error or f"Model '{self.model_name}' unavailable."

        norm_pairs = [(str(a or ""), str(b or "")) for a, b in pairs]
        results: List[Optional[np.ndarray]] = [None] * len(norm_pairs)
        missing_indices: List[int] = []
        missing_keys: List[str] = []

        with self._lock:
            for idx, (a, b) in enumerate(norm_pairs):
                key = self._pair_cache_key(a, b)
                cached = self._score_cache.get(key)
                if cached is not None:
                    self._score_cache.move_to_end(key)
                    results[idx] = cached
                    self.cache_hits += 1
                else:
                    missing_indices.append(idx)
                    missing_keys.append(key)
                    self.cache_misses += 1

        if not missing_indices:
            return np.vstack(results), 0, None

        # Sort uncached pairs by approximate length so each batch minimizes wasted padding tokens
        order = sorted(
            range(len(missing_indices)),
            key=lambda pos: len(norm_pairs[missing_indices[pos]][0]) + len(norm_pairs[missing_indices[pos]][1]),
        )
        eff_batch = max(1, int(batch_size or self.batch_size))
        num_batches = 0

        try:
            computed_entries: List[Tuple[str, np.ndarray]] = []
            for start in range(0, len(order), eff_batch):
                slice_pos = order[start:start + eff_batch]
                batch_pairs = [norm_pairs[missing_indices[pos]] for pos in slice_pos]
                encodings = self._tokenizer.encode_batch(batch_pairs)
                input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
                attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)
                token_type_ids = np.array([enc.type_ids for enc in encodings], dtype=np.int64)

                feed: Dict[str, np.ndarray] = {}
                if "input_ids" in self._input_names:
                    feed["input_ids"] = input_ids
                if "attention_mask" in self._input_names:
                    feed["attention_mask"] = attention_mask
                if "token_type_ids" in self._input_names:
                    feed["token_type_ids"] = token_type_ids

                raw_out = np.asarray(self._session.run(None, feed)[0], dtype=np.float32)
                for row_idx, pos in enumerate(slice_pos):
                    row_vec = raw_out[row_idx:row_idx + 1]
                    results[missing_indices[pos]] = row_vec
                    computed_entries.append((missing_keys[pos], row_vec))
                num_batches += 1

            with self._lock:
                for key, row_vec in computed_entries:
                    self._score_cache[key] = row_vec
                    self._score_cache.move_to_end(key)
                    while len(self._score_cache) > self._cache_max_entries:
                        self._score_cache.popitem(last=False)

            return np.vstack(results), num_batches, None
        except MemoryError as exc:
            err = f"Out of memory during ONNX inference ({self.model_name}): {exc}"
            logger.warning(err)
            return None, 0, err
        except Exception as exc:
            err = f"ONNX inference error ({self.model_name}): {str(exc)[:200]}"
            logger.warning(err)
            return None, 0, err

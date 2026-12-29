import json
import os
import threading
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from app.core.logging import logger
from app.rag.neural_models import resolve_model_dir


class OnnxSentenceEmbedder:
    """
    Cached local ONNX Runtime sentence embedding engine supporting mean-pooling
    models (e.g. `Xenova/multilingual-e5-base` producing L2-normalized 768-d vectors).

    - Thread-safe lazy initialization (no repeated model load).
    - Length-sorted micro-batching for fast CPU inference.
    - Explicit E5 prefixes ("query: " / "passage: ") when model name contains "e5".
    - Exact dimension verification against expected DB vector(768).
    """

    def __init__(
        self,
        model_name: str,
        model_dir: str,
        onnx_filename: str = "model_quantized.onnx",
        dimension: int = 768,
        max_length: int = 512,
        batch_size: int = 16,
    ):
        self.model_name = model_name
        self.model_dir_cfg = model_dir
        self.onnx_filename = onnx_filename
        self.dimension = int(dimension)
        self.max_length = max(32, int(max_length))
        self.batch_size = max(1, int(batch_size))
        self.is_e5 = "e5" in model_name.lower()

        self._lock = threading.Lock()
        self._loaded = False
        self._session = None
        self._tokenizer = None
        self._input_names: List[str] = []
        self._load_error: Optional[str] = None

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def is_available(self) -> bool:
        return self._ensure_loaded()

    def _ensure_loaded(self) -> bool:
        if self._loaded and self._session is not None and self._tokenizer is not None:
            return True
        with self._lock:
            if self._loaded:
                return self._session is not None and self._tokenizer is not None
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as exc:
                self._load_error = f"ONNX embedding dependency missing: {exc}"
                logger.error(self._load_error)
                self._loaded = True
                return False

            model_dir = resolve_model_dir(self.model_dir_cfg)
            onnx_path = model_dir / self.onnx_filename
            tok_path = model_dir / "tokenizer.json"
            cfg_path = model_dir / "config.json"

            if not onnx_path.exists() or not tok_path.exists():
                self._load_error = f"ONNX embedding artifacts missing in {model_dir}"
                logger.error(self._load_error)
                self._loaded = True
                return False

            try:
                cfg = {}
                if cfg_path.exists():
                    with cfg_path.open("r", encoding="utf-8") as fh:
                        cfg = json.load(fh)
                hidden_size = cfg.get("hidden_size")
                if hidden_size is not None and int(hidden_size) != self.dimension:
                    self._load_error = (
                        f"Embedding dimension mismatch: model '{self.model_name}' outputs {hidden_size}-d, "
                        f"expected {self.dimension}-d."
                    )
                    logger.error(self._load_error)
                    self._loaded = True
                    return False

                tokenizer = Tokenizer.from_file(str(tok_path))
                pad_id = int(cfg.get("pad_token_id", 1) or 0)
                pad_token = str(cfg.get("pad_token") or "<pad>")
                if hasattr(tokenizer, "enable_truncation"):
                    tokenizer.enable_truncation(max_length=self.max_length)
                    tokenizer.enable_padding(pad_id=pad_id, pad_token=pad_token)
                else:
                    from tokenizers import Padding, Truncation
                    tokenizer.truncation = Truncation(max_length=self.max_length)
                    tokenizer.padding = Padding(pad_id=pad_id, pad_token=pad_token)
                    tokenizer = tokenizer.compile()

                sess_opts = ort.SessionOptions()
                sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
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
                    f"Loaded cached ONNX Embedder '{self.model_name}' from {onnx_path} "
                    f"(dim={self.dimension}, e5_prefix={self.is_e5}, inputs={self._input_names})"
                )
                return True
            except Exception as exc:
                self._load_error = f"Failed to load ONNX embedder '{self.model_name}': {str(exc)[:200]}"
                logger.error(self._load_error)
                self._loaded = True
                return False

    def encode(self, texts: List[str], input_type: str = "passage") -> Tuple[Optional[List[List[float]]], Optional[str]]:
        if not texts:
            return [], None
        if not self._ensure_loaded():
            return None, self._load_error or f"ONNX embedder '{self.model_name}' unavailable."

        prefix = ""
        if self.is_e5:
            prefix = "query: " if input_type == "query" else "passage: "
        prepared = [f"{prefix}{(t or '').strip()[:3000]}" for t in texts]

        # Sort by length to reduce padding overhead inside each micro-batch
        order = sorted(range(len(prepared)), key=lambda i: len(prepared[i]))
        vectors: List[Optional[List[float]]] = [None] * len(prepared)

        try:
            for start in range(0, len(order), self.batch_size):
                idxs = order[start:start + self.batch_size]
                batch = [prepared[i] for i in idxs]
                encs = self._tokenizer.encode_batch(batch)
                input_ids = np.array([e.ids for e in encs], dtype=np.int64)
                attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
                feed = {}
                if "input_ids" in self._input_names:
                    feed["input_ids"] = input_ids
                if "attention_mask" in self._input_names:
                    feed["attention_mask"] = attention_mask
                if "token_type_ids" in self._input_names:
                    feed["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)

                out = np.asarray(self._session.run(None, feed)[0], dtype=np.float32)
                if out.ndim == 3:
                    # Mean pooling masked by attention_mask
                    mask = attention_mask[..., None].astype(np.float32)
                    pooled = (out * mask).sum(axis=1) / np.clip(mask.sum(axis=1), 1e-9, None)
                else:
                    pooled = out

                if pooled.shape[1] != self.dimension:
                    return None, f"Embedding output dim {pooled.shape[1]} != expected {self.dimension}"

                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                normalized = pooled / np.clip(norms, 1e-12, None)
                for row_i, orig_i in enumerate(idxs):
                    vectors[orig_i] = normalized[row_i].tolist()

            return vectors, None
        except Exception as exc:
            err = f"ONNX embedding inference failed ({self.model_name}): {str(exc)[:200]}"
            logger.error(err)
            return None, err


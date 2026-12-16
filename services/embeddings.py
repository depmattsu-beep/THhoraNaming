from __future__ import annotations

import hashlib
import importlib.util
import logging
import math
import re
import threading
from typing import Iterable, Sequence

from app.config import settings

logger = logging.getLogger(__name__)

_THAI_RUN_RE = re.compile(r"[\u0E00-\u0E7F]+")
_WORD_RE = re.compile(r"[a-zA-Z0-9]+")


class EmbeddingUnavailable(RuntimeError):
    pass


def normalise_vector(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0:
        return [0.0 for _ in vector]
    return [value / norm for value in vector]


def dot(left: Sequence[float], right: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right:
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot(left, right) / (left_norm * right_norm)


class HashEmbedder:
    """Deterministic offline fallback.

    It is not a replacement for a multilingual model. It hashes Thai character
    n-grams and words into a fixed vector so that the API can run and be tested
    without downloading a model. Query expansion adds synonyms and trait labels
    before hashing, which makes the fallback useful for demos.
    """

    provider_name = "hash"
    model_name = "local-hash-embedding"
    dim = 1024

    @property
    def signature(self) -> str:
        return f"hash-v1-{self.dim}"

    def _features(self, text: str) -> Iterable[tuple[str, float]]:
        lowered = (text or "").lower()
        for run in _THAI_RUN_RE.findall(lowered):
            if len(run) > 1:
                yield run, 1.4
            for size, weight in ((2, 0.55), (3, 0.75), (4, 0.9)):
                if len(run) < size:
                    continue
                for index in range(0, len(run) - size + 1):
                    yield run[index : index + size], weight
        for word in _WORD_RE.findall(lowered):
            yield word, 1.2
            if len(word) > 3:
                for index in range(0, len(word) - 2):
                    yield word[index : index + 3], 0.4

    def _encode_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for feature, weight in self._features(text):
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign * weight
        return normalise_vector(vector)

    def encode(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]:
        return [self._encode_one(text) for text in texts]


class SentenceTransformerEmbedder:
    provider_name = "sentence-transformers"

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as exc:  # pragma: no cover - depends on optional install
            raise EmbeddingUnavailable(
                "ยังไม่ได้ติดตั้ง sentence-transformers; ติดตั้งด้วย pip install -r requirements-ml.txt"
            ) from exc

        self.model_name = model_name
        self.device = device
        try:
            self._model = SentenceTransformer(model_name, device=device)
        except Exception as exc:  # pragma: no cover - depends on model cache/network
            raise EmbeddingUnavailable(f"โหลดโมเดล {model_name} ไม่สำเร็จ: {exc}") from exc
        self.dim = int(self._model.get_sentence_embedding_dimension())
        self._is_e5 = "e5" in model_name.lower()
        self._is_bge_m3 = "bge-m3" in model_name.lower()

    @property
    def signature(self) -> str:
        return f"st-{self.model_name}-{self.dim}"

    def _prefix(self, is_query: bool) -> str:
        if self._is_e5:
            return "query: " if is_query else "passage: "
        return ""

    def encode(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]:
        prefix = self._prefix(is_query)
        prepared = [f"{prefix}{text}" for text in texts]
        vectors = self._model.encode(
            prepared,
            batch_size=settings.embedding_batch_size,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return [normalise_vector([float(value) for value in row]) for row in vectors]


_embedder = None
_embedder_lock = threading.Lock()


def _provider_requested() -> str:
    provider = (settings.embedding_provider or "auto").lower()
    if provider in {"st", "sentence_transformers", "sentence-transformers", "model"}:
        return "sentence-transformers"
    return provider


def get_embedder(force_provider: str | None = None):
    global _embedder
    requested = (force_provider or _provider_requested()).lower()
    if requested in {"st", "sentence_transformers", "sentence-transformers", "model"}:
        requested = "sentence-transformers"

    with _embedder_lock:
        if _embedder is not None and force_provider is None:
            return _embedder

        if requested == "hash":
            _embedder = HashEmbedder()
            return _embedder

        if requested in {"auto", "sentence-transformers"}:
            if importlib.util.find_spec("sentence_transformers") is None:
                if requested == "sentence-transformers":
                    raise EmbeddingUnavailable(
                        "ไม่พบแพ็กเกจ sentence-transformers กรุณาติดตั้ง requirements-ml.txt"
                    )
                logger.warning("sentence-transformers not installed; falling back to hash embedder")
                _embedder = HashEmbedder()
                return _embedder
            try:
                _embedder = SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_device)
                logger.info("Loaded embedding model %s", settings.embedding_model)
                return _embedder
            except EmbeddingUnavailable:
                if requested == "sentence-transformers":
                    raise
                logger.exception("Could not load %s; falling back to hash embedder", settings.embedding_model)
                _embedder = HashEmbedder()
                return _embedder

        raise EmbeddingUnavailable(f"ไม่รู้จัก EMBEDDING_PROVIDER={requested}")


def embedding_status() -> dict[str, object]:
    requested = _provider_requested()
    installed = importlib.util.find_spec("sentence_transformers") is not None
    actual = _embedder.provider_name if _embedder is not None else None

    if _embedder is not None:
        model = _embedder.model_name
        active = actual
        dimension = _embedder.dim
    elif requested == "hash":
        model = HashEmbedder.model_name
        active = "hash"
        dimension = HashEmbedder.dim
    elif requested == "auto" and not installed:
        model = HashEmbedder.model_name
        active = "hash (fallback)"
        dimension = HashEmbedder.dim
    else:
        model = settings.embedding_model
        active = "not_loaded"
        dimension = None

    return {
        "requested_provider": requested,
        "active_provider": active,
        "model": model,
        "dimension": dimension,
        "sentence_transformers_installed": installed,
        "fallback_available": True,
        "note": (
            "โหมด hash เป็น fallback สำหรับพัฒนา/ทดสอบ หากต้องการคุณภาพความหมายภาษาไทยให้ใช้ "
            "BAAI/bge-m3 หรือ intfloat/multilingual-e5-base"
        ),
    }

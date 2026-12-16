from __future__ import annotations

import hashlib
import json
import logging
import threading
from array import array
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Sequence

from app.config import settings
from app.data_loader import get_nicknames, get_real_names, get_trait_map, get_zodiacs, get_zodiac_traits
from app.services.embeddings import get_embedder, normalise_vector, dot

logger = logging.getLogger(__name__)


def _trait_text(traits: list[str], *, include_synonyms: bool = True) -> str:
    trait_map = get_trait_map()
    parts: list[str] = []
    for trait in traits:
        meta = trait_map.get(trait)
        if not meta:
            continue
        parts.append(meta["label_th"])
        if include_synonyms:
            parts.extend(meta.get("synonyms", [])[:2])
    return " ".join(parts)


def build_real_name_text(record: dict[str, Any]) -> str:
    parts = [
        f"ชื่อจริง {record['name']}",
        f"ความหมาย {record.get('meaning', '')}",
        f"ลักษณะ {_trait_text(record.get('traits', []))}",
    ]
    if record.get("origin"):
        parts.append(f"ที่มา {record['origin']}")
    return ". ".join(part for part in parts if part.strip(" .")) + "."


def build_nickname_text(record: dict[str, Any]) -> str:
    parts = [
        f"ชื่อเล่น {record['name']}",
        f"ความหมาย {record.get('meaning', '')}",
        f"ลักษณะ {_trait_text(record.get('traits', []))}",
    ]
    if record.get("origin"):
        parts.append(f"ที่มา {record['origin']}")
    return ". ".join(part for part in parts if part.strip(" .")) + "."


def build_zodiac_text(zodiac: dict[str, Any], detail: dict[str, Any] | None = None) -> str:
    detail = detail or {}
    pieces = [
        f"ราศี{zodiac['name_th']} {zodiac['name_en']} {zodiac['symbol']}",
        detail.get("tagline", ""),
        detail.get("overview", ""),
        " ".join(detail.get("keywords", [])),
        " ".join(detail.get("strengths", [])),
        " ".join(detail.get("weaknesses", [])),
        " ".join(detail.get("careers", [])),
        (detail.get("male") or {}).get("summary", ""),
        (detail.get("female") or {}).get("summary", ""),
    ]
    return ". ".join(piece for piece in pieces if piece).strip()


def _signature_slug(signature: str) -> str:
    safe = "".join(char if char.isalnum() or char in {"-", "_", "."} else "_" for char in signature)
    digest = hashlib.sha1(signature.encode("utf-8")).hexdigest()[:8]
    return f"{safe[:70]}-{digest}"


class EmbeddingBank:
    def __init__(self, name: str, records: list[dict[str, Any]], text_builder: Callable[[dict[str, Any]], str]):
        self.name = name
        self.records = records
        self.texts = [text_builder(record) for record in records]
        self.vectors: list[list[float]] | None = None
        self.embedder = None
        self.dimension = 0

    def ensure_ready(self) -> None:
        if self.vectors is not None:
            return
        embedder = get_embedder()
        self.embedder = embedder
        self.dimension = embedder.dim
        self.vectors = self._load_or_build(embedder)

    def _cache_paths(self, embedder) -> tuple[Path, Path]:
        text_hash = hashlib.sha1("\n".join(self.texts).encode("utf-8")).hexdigest()[:16]
        stem = f"{self.name}-{_signature_slug(embedder.signature)}-{text_hash}"
        return settings.cache_dir / f"{stem}.f32", settings.cache_dir / f"{stem}.json"

    def _load_or_build(self, embedder) -> list[list[float]]:
        if settings.embedding_cache:
            vector_path, meta_path = self._cache_paths(embedder)
            if vector_path.exists() and meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if (
                        meta.get("signature") == embedder.signature
                        and meta.get("count") == len(self.records)
                        and meta.get("dim") == embedder.dim
                    ):
                        raw = array("f")
                        raw.frombytes(vector_path.read_bytes())
                        if len(raw) == len(self.records) * embedder.dim:
                            logger.info("Loaded cached embeddings for %s", self.name)
                            return [
                                list(raw[index * embedder.dim : (index + 1) * embedder.dim])
                                for index in range(len(self.records))
                            ]
                except Exception:
                    logger.exception("Could not read embedding cache for %s; rebuilding", self.name)

        logger.info("Encoding %s records for %s", len(self.records), self.name)
        vectors = embedder.encode(self.texts)
        if settings.embedding_cache:
            self._save_cache(embedder, vectors)
        return vectors

    def _save_cache(self, embedder, vectors: list[list[float]]) -> None:
        try:
            settings.cache_dir.mkdir(parents=True, exist_ok=True)
            vector_path, meta_path = self._cache_paths(embedder)
            flat = array("f")
            for vector in vectors:
                flat.extend(vector)
            vector_path.write_bytes(flat.tobytes())
            meta = {
                "signature": embedder.signature,
                "provider": embedder.provider_name,
                "model": embedder.model_name,
                "count": len(vectors),
                "dim": embedder.dim,
                "text_hash": hashlib.sha1("\n".join(self.texts).encode("utf-8")).hexdigest(),
            }
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info("Saved embedding cache for %s to %s", self.name, vector_path)
        except Exception:
            logger.exception("Could not save embedding cache for %s", self.name)


class NameIndex:
    def __init__(self) -> None:
        self.real = EmbeddingBank("real", get_real_names(), build_real_name_text)
        self.nick = EmbeddingBank("nick", get_nicknames(), build_nickname_text)
        self.zodiac_vectors: dict[str, list[float]] = {}
        self.weekday_vectors: dict[str, list[float]] = {}
        self._query_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._query_cache_size = 256
        self._ready = False
        self._lock = threading.RLock()
        self._build_error: str | None = None

    def ensure_ready(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            try:
                self.real.ensure_ready()
                self.nick.ensure_ready()
                self._build_zodiac_vectors()
                self._ready = True
                self._build_error = None
            except Exception as exc:
                self._build_error = str(exc)
                raise

    def _build_zodiac_vectors(self) -> None:
        embedder = self.real.embedder or get_embedder()
        zodiacs = get_zodiacs()
        details = get_zodiac_traits()
        texts = [build_zodiac_text(zodiac, details.get(zodiac["id"])) for zodiac in zodiacs]
        vectors = embedder.encode(texts)
        self.zodiac_vectors = {
            zodiac["id"]: normalise_vector(vector) for zodiac, vector in zip(zodiacs, vectors)
        }

    def query_vector(self, text: str) -> list[float]:
        self.ensure_ready()
        key = text.strip()
        cached = self._query_cache.get(key)
        if cached is not None:
            self._query_cache.move_to_end(key)
            return cached
        embedder = self.real.embedder
        vector = normalise_vector(embedder.encode([key], is_query=True)[0])
        self._query_cache[key] = vector
        if len(self._query_cache) > self._query_cache_size:
            self._query_cache.popitem(last=False)
        return vector

    def vector_for_zodiac(self, zodiac_id: str) -> list[float] | None:
        self.ensure_ready()
        return self.zodiac_vectors.get(zodiac_id)

    def vector_for_weekday(self, weekday_id: str) -> list[float] | None:
        self.ensure_ready()
        return self.weekday_vectors.get(weekday_id)

    def similarity(self, record_vector: Sequence[float], other: Sequence[float]) -> float:
        return max(-1.0, min(1.0, dot(record_vector, other)))

    def status(self) -> dict[str, Any]:
        return {
            "ready": self._ready,
            "error": self._build_error,
            "real_records": len(self.real.records),
            "nickname_records": len(self.nick.records),
            "dimension": self.real.dimension or None,
            "provider": self.real.embedder.provider_name if self.real.embedder else None,
            "model": self.real.embedder.model_name if self.real.embedder else None,
            "cache_dir": str(settings.cache_dir),
        }


_index: NameIndex | None = None
_index_lock = threading.Lock()


def get_name_index() -> NameIndex:
    global _index
    with _index_lock:
        if _index is None:
            _index = NameIndex()
        return _index


def index_status() -> dict[str, Any]:
    if _index is None:
        return {
            "ready": False,
            "error": None,
            "real_records": len(get_real_names()),
            "nickname_records": len(get_nicknames()),
            "dimension": None,
            "provider": None,
            "model": None,
            "cache_dir": str(settings.cache_dir),
        }
    return _index.status()

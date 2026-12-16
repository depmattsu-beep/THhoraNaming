from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import settings


def _read_json(filename: str) -> Any:
    path = settings.data_dir / filename
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def get_traits() -> list[dict[str, Any]]:
    return _read_json("traits.json")


@lru_cache(maxsize=1)
def get_trait_map() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in get_traits()}


@lru_cache(maxsize=1)
def get_zodiacs() -> list[dict[str, Any]]:
    items = _read_json("zodiacs.json")
    for item in items:
        _validate_traits(item.get("traits", []), f"zodiac {item.get('id')}")
    return items


@lru_cache(maxsize=1)
def get_zodiac_map() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in get_zodiacs()}


@lru_cache(maxsize=1)
def get_zodiac_traits() -> dict[str, dict[str, Any]]:
    return _read_json("zodiac_traits.json")


@lru_cache(maxsize=1)
def get_weekday_letters() -> dict[str, Any]:
    return _read_json("weekday_letters.json")


@lru_cache(maxsize=1)
def get_compound_words() -> dict[str, Any]:
    return _read_json("compound_words.json")


@lru_cache(maxsize=1)
def get_numerology_data() -> dict[str, Any]:
    return _read_json("numerology_meanings.json")


@lru_cache(maxsize=1)
def get_numerology_meanings() -> dict[str, Any]:
    return get_numerology_data()["meanings"]


@lru_cache(maxsize=1)
def get_weekdays() -> list[dict[str, Any]]:
    items = _read_json("weekdays.json")
    for item in items:
        _validate_traits(item.get("traits", []), f"weekday {item.get('id')}")
    return items


@lru_cache(maxsize=1)
def get_weekday_map() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in get_weekdays()}


@lru_cache(maxsize=1)
def get_meaning_expansions() -> dict[str, dict[str, Any]]:
    return _read_json("meaning_expansions.json")


@lru_cache(maxsize=1)
def get_numerology() -> dict[str, Any]:
    # Compatibility accessor; the runtime uses the attached numerology bank only.
    return get_numerology_data()


@lru_cache(maxsize=1)
def get_site() -> dict[str, Any]:
    return _read_json("site.json")


def _validate_traits(traits: list[str], label: str) -> None:
    trait_map = get_trait_map()
    unknown = [trait for trait in traits if trait not in trait_map]
    if unknown:
        raise ValueError(f"Unknown traits in {label}: {unknown}")


def _stable_id(prefix: str, name: str) -> str:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def _normalise_gender(value: str | None) -> str:
    if not value:
        return "unknown"
    value = value.strip().lower()
    mapping = {
        "male": "male",
        "ชาย": "male",
        "female": "female",
        "หญิง": "female",
        "unisex": "unisex",
        "ไม่ระบุ": "unknown",
        "unknown": "unknown",
        "not_specified": "unknown",
        "any": "unisex",
    }
    return mapping.get(value, "unknown")


def _normalise_record(record: dict[str, Any], prefix: str) -> dict[str, Any]:
    name = str(record.get("name", "")).strip()
    if not name:
        raise ValueError(f"Record without a name in {prefix}: {record!r}")
    traits = list(dict.fromkeys(record.get("traits") or []))
    _validate_traits(traits, f"name {name}")
    return {
        "id": record.get("id") or _stable_id(prefix, name),
        "name": name,
        "roman": record.get("roman") or None,
        "gender": _normalise_gender(record.get("gender")),
        "meaning": str(record.get("meaning", "")).strip(),
        "traits": traits,
        "style": record.get("style") or None,
        "origin": record.get("origin") or None,
        "source": record.get("source") or None,
        "source_url": record.get("source_url") or None,
        "gender_source": record.get("gender_source") or None,
        "popularity": float(record.get("popularity") or 0.5),
    }


@lru_cache(maxsize=1)
def get_real_names() -> list[dict[str, Any]]:
    raw = _read_json("names.json")
    records = [_normalise_record(item, "real") for item in raw]
    _ensure_unique_ids(records, "real names")
    return records


@lru_cache(maxsize=1)
def get_nicknames() -> list[dict[str, Any]]:
    raw = _read_json("nicknames.json")
    records = [_normalise_record(item, "nick") for item in raw]
    _ensure_unique_ids(records, "nicknames")
    return records


def _ensure_unique_ids(records: list[dict[str, Any]], label: str) -> None:
    seen: set[str] = set()
    for record in records:
        if record["id"] in seen:
            raise ValueError(f"Duplicate id {record['id']} in {label}")
        seen.add(record["id"])


def bank_stats() -> dict[str, Any]:
    return {
        "zodiacs": len(get_zodiacs()),
        "weekdays": len(get_weekdays()),
        "real_names": len(get_real_names()),
        "nicknames": len(get_nicknames()),
        "traits": len(get_traits()),
        "zodiac_details": len(get_zodiac_traits()),
        "weekday_letter_banks": len(get_weekday_letters().get("days", {})),
        "numerology_numbers": len(get_numerology_meanings()),
    }


def resolve_data_file(filename: str) -> Path:
    return settings.data_dir / filename

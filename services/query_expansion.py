from __future__ import annotations

from typing import Any

from app.data_loader import get_meaning_expansions, get_trait_map


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def analyse_query(query: str | None) -> dict[str, Any]:
    text = (query or "").strip()
    if not text:
        return {
            "text": "",
            "matched_phrases": [],
            "traits": [],
            "matched_trait_labels": [],
            "synonyms": [],
            "expanded_text": "",
        }

    expansions = get_meaning_expansions()
    trait_map = get_trait_map()
    matched_phrases: list[str] = []
    traits: list[str] = []
    synonyms: list[str] = []

    for phrase, meta in expansions.items():
        if phrase in text:
            matched_phrases.append(phrase)
            traits.extend(meta.get("traits", []))
            synonyms.extend(meta.get("synonyms", []))

    traits = _unique(traits)
    synonyms = _unique(synonyms)
    labels = [trait_map[trait]["label_th"] for trait in traits if trait in trait_map]
    trait_synonyms: list[str] = []
    for trait in traits:
        trait_synonyms.extend(trait_map.get(trait, {}).get("synonyms", []))

    expansion_terms = _unique(matched_phrases + synonyms + labels + trait_synonyms)
    expanded_text = text
    if expansion_terms:
        expanded_text = f"{text} {' '.join(expansion_terms)}"

    return {
        "text": text,
        "matched_phrases": matched_phrases,
        "traits": traits,
        "matched_trait_labels": labels,
        "synonyms": synonyms,
        "expanded_text": expanded_text,
    }


def record_match_reason(analysis: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    trait_map = get_trait_map()
    record_traits = set(record.get("traits") or [])
    matched_traits = [trait for trait in analysis["traits"] if trait in record_traits]
    matched_trait_labels = [trait_map[trait]["label_th"] for trait in matched_traits if trait in trait_map]

    trait_synonyms: list[str] = []
    for trait in record_traits:
        synonyms = trait_map.get(trait, {}).get("synonyms", [])
        if synonyms:
            trait_synonyms.append(synonyms[0])

    haystack = " ".join(
        [
            record.get("name", ""),
            record.get("meaning", ""),
            record.get("origin") or "",
            " ".join(trait_map.get(trait, {}).get("label_th", "") for trait in record_traits),
            " ".join(trait_synonyms),
        ]
    )
    matched_terms = [
        term
        for term in _unique(analysis["matched_phrases"] + analysis["synonyms"])
        if term and term in haystack
    ][:6]

    return {
        "matched_traits": matched_traits,
        "matched_trait_labels": matched_trait_labels,
        "matched_terms": matched_terms,
    }

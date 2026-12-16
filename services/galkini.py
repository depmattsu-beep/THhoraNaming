from __future__ import annotations

import unicodedata
from typing import Any

from app.data_loader import get_weekday_map
from app.services.weekday import normalise_weekday_id

THAI_CONSONANTS = set("กขฃคฅฆงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ")
THAI_VOWELS = set("ะัาำิีึืุูเแโใไๅ")
THAI_TONE_MARKS = set("่้๊๋")
THAI_DIACRITICS = set("็์ํ๎")
THAI_LEADING_VOWELS = set("เแโใไ")
THAI_ALLOWED = THAI_CONSONANTS | THAI_VOWELS | THAI_TONE_MARKS | THAI_DIACRITICS


def normalise_name(value: str) -> str:
    text = unicodedata.normalize("NFC", value or "")
    cleaned = "".join(char for char in text if char in THAI_ALLOWED)
    if not cleaned:
        raise ValueError("กรุณาระบุชื่อเป็นภาษาไทย")
    return cleaned


def _initial_consonant(chars: list[str]) -> str:
    for char in chars:
        if char in THAI_CONSONANTS:
            return char
    return chars[0] if chars else ""


def galkini_letters_for(weekday_id: str, include_vowels: bool | None = None) -> dict[str, Any]:
    normalised = normalise_weekday_id(weekday_id)
    if normalised is None:
        raise ValueError("กรุณาระบุวันในสัปดาห์")
    weekday = get_weekday_map()[normalised]
    info = weekday["galkini"]
    letters = set(info["letters"]) | set(info.get("extra") or [])
    use_vowels = info.get("include_vowels", False) if include_vowels is None else include_vowels
    if use_vowels:
        letters |= THAI_VOWELS
    return {
        "weekday_id": normalised,
        "letters": sorted(letters),
        "include_vowels": use_vowels,
        "note": info.get("note", ""),
    }


def analyse_name(
    name: str,
    weekday_id: str,
    *,
    mode: str = "initial",
    include_vowels: bool | None = None,
) -> dict[str, Any]:
    """Check a Thai name against the galkini letters of a weekday.

    mode="initial"  → the name is blocked only when its initial consonant is galkini.
    mode="all"      → the name is blocked when any galkini letter appears.
    """

    if mode not in {"initial", "all"}:
        raise ValueError("mode must be 'initial' or 'all'")

    cleaned = normalise_name(name)
    chars = list(cleaned)
    info = galkini_letters_for(weekday_id, include_vowels=include_vowels)
    forbidden = set(info["letters"])
    phonetic_chars = [
        char
        for char in chars
        if char in THAI_CONSONANTS or char in THAI_VOWELS or char in set(info.get("letters") or [])
    ]
    hits = [
        {"index": index, "char": char}
        for index, char in enumerate(chars)
        if char in forbidden
    ]
    initial_char = _initial_consonant(chars)
    initial_hit = initial_char in forbidden
    blocked = initial_hit if mode == "initial" else bool(hits)
    day_score = 1.0 if not phonetic_chars else max(0.0, 1.0 - (len(hits) / len(phonetic_chars)))

    return {
        "name": cleaned,
        "weekday_id": info["weekday_id"],
        "mode": mode,
        "mode_label_th": "ตรวจอักษรแรก" if mode == "initial" else "ตรวจทุกอักษร",
        "forbidden_letters": info["letters"],
        "include_vowels": info["include_vowels"],
        "note": info["note"],
        "initial_char": initial_char,
        "initial_hit": initial_hit,
        "hits": hits,
        "hit_chars": sorted({hit["char"] for hit in hits}),
        "hit_count": len(hits),
        "blocked": blocked,
        "passed": not blocked,
        "day_score": round(day_score, 6),
    }


def check_name(name: str, weekday_id: str, *, strict: bool = False) -> dict[str, Any]:
    return analyse_name(name, weekday_id, mode="all" if strict else "initial")


def galkini_summary(weekday_id: str) -> dict[str, Any]:
    info = galkini_letters_for(weekday_id)
    weekday = get_weekday_map()[info["weekday_id"]]
    return {
        "weekday_id": weekday["id"],
        "weekday_th": weekday["name_th"],
        "letters": info["letters"],
        "include_vowels": info["include_vowels"],
        "note": info["note"],
    }

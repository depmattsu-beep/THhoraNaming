from __future__ import annotations

from typing import Any

from app.data_loader import get_numerology_data, get_numerology_meanings
from app.services.galkini import normalise_name

_RATING_META = {
    "very_good": ("มงคลมาก", "A", 1.0, True),
    "good": ("มงคล", "B", 0.8, True),
    "fair": ("พอใช้", "C", 0.5, False),
    "medium": ("กลาง", "C", 0.5, False),
    "mixed": ("กลาง", "C", 0.5, False),
    "bad_leaning": ("ควรระวัง", "D", 0.2, False),
    "bad": ("ควรระวัง", "D", 0.2, False),
}


def _effective_total(total: int) -> int:
    """Apply the reduction rule described in the attached numerology source."""
    if total <= 100:
        return total
    digits = str(total)
    if digits[-2] == "0":
        # 101–109 / 200: use the hundreds digit and the unit digit.
        return int(digits[0]) * 10 + int(digits[-1])
    return int(digits[-2:])


def _digital_root(value: int) -> int:
    if value == 0:
        return 0
    while value > 9:
        value = sum(int(digit) for digit in str(value))
    return value


def _map_text(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    data = get_numerology_data()
    values: dict[str, int] = data["letter_values"]
    keys = sorted(values, key=len, reverse=True)
    breakdown: list[dict[str, Any]] = []
    unknown: list[str] = []
    index = 0
    while index < len(text):
        matched = None
        for key in keys:
            if text.startswith(key, index):
                matched = key
                break
        if matched is None:
            char = text[index]
            if not char.isspace() and char not in {"-", "–", ".", "ๆ"}:
                unknown.append(char)
            index += 1
            continue
        breakdown.append({"char": matched, "value": values[matched], "position": index})
        index += len(matched)
    return breakdown, unknown


def _classify(total: int) -> dict[str, Any]:
    item = get_numerology_meanings().get(str(total), {})
    rating = item.get("rating")
    if rating not in _RATING_META:
        return {
            "key": "unrated",
            "label_th": "ไม่ระบุ",
            "grade": "—",
            "score": None,
            "is_auspicious": None,
        }
    label, grade, score, auspicious = _RATING_META[rating]
    return {
        "key": rating,
        "label_th": label,
        "grade": grade,
        "score": score,
        "is_auspicious": auspicious,
    }


def _total_meaning(total: int) -> dict[str, Any] | None:
    item = get_numerology_meanings().get(str(total))
    if not item:
        return None
    return {
        "number": item.get("number", total),
        "stars_th": item.get("stars_th", []),
        "rating": item.get("rating"),
        "rating_score": item.get("rating_score"),
        "advise_change": item.get("advise_change", False),
        "meaning_th": item.get("meaning_th", ""),
    }


def _short_number_meaning(number: int) -> dict[str, Any]:
    item = get_numerology_meanings().get(str(number), {})
    return {
        "number": number,
        "title": (item.get("stars_th") or [""])[0],
        "keywords": [],
        "description": item.get("meaning_th", ""),
    }


def analyse_numerology(
    name: str,
    *,
    surname: str | None = None,
    weekday_id: str | None = None,
    galkini: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata = get_numerology_data().get("metadata", {})
    cleaned_name = normalise_name(name)
    name_breakdown, name_unknown = _map_text(cleaned_name)
    name_total = sum(item["value"] for item in name_breakdown)
    name_effective = _effective_total(name_total)

    surname_clean = surname.strip() if surname and surname.strip() else None
    surname_total = None
    surname_effective = None
    surname_digital_root = None
    surname_classification = None
    surname_total_meaning = None
    surname_breakdown: list[dict[str, Any]] = []
    surname_unknown: list[str] = []
    full_total = None
    full_effective = None
    full_digital_root = None
    full_breakdown: list[dict[str, Any]] = []
    full_total_meaning = None
    full_classification = None

    if surname_clean:
        cleaned_surname = normalise_name(surname_clean)
        surname_breakdown, surname_unknown = _map_text(cleaned_surname)
        surname_total = sum(item["value"] for item in surname_breakdown)
        surname_effective = _effective_total(surname_total)
        surname_digital_root = _digital_root(surname_effective)
        surname_classification = _classify(surname_effective)
        surname_total_meaning = _total_meaning(surname_effective)
        full_total = name_total + surname_total
        full_effective = _effective_total(full_total)
        full_digital_root = _digital_root(full_effective)
        full_breakdown = [*name_breakdown, *surname_breakdown]
        full_total_meaning = _total_meaning(full_effective)
        full_classification = _classify(full_effective)

    classification = _classify(name_effective)
    reduced = _digital_root(name_effective)
    total_meaning = _total_meaning(name_effective)
    result: dict[str, Any] = {
        "name": cleaned_name,
        "first_name": cleaned_name,
        "surname": surname_clean,
        "last_name": surname_clean,
        "breakdown": name_breakdown,
        "unknown_chars": name_unknown,
        "name_total": name_total,
        "name_effective_total": name_effective,
        "total_meaning": total_meaning,
        "digital_root": reduced,
        "classification": classification,
        "is_auspicious": classification["is_auspicious"],
        "number_meaning": _short_number_meaning(reduced),
        # Separate surname-only analysis (None/[] when no surname is supplied)
        "surname_total": surname_total,
        "surname_effective_total": surname_effective,
        "surname_digital_root": surname_digital_root,
        "surname_breakdown": surname_breakdown,
        "surname_unknown_chars": surname_unknown,
        "surname_total_meaning": surname_total_meaning,
        "surname_classification": surname_classification,
        "surname_is_auspicious": (
            surname_classification["is_auspicious"] if surname_classification else None
        ),
        # Combined first name + surname analysis
        "full_total": full_total,
        "full_effective_total": full_effective,
        "full_digital_root": full_digital_root,
        "full_breakdown": full_breakdown,
        "full_total_meaning": full_total_meaning,
        "full_classification": full_classification,
        "full_is_auspicious": (
            full_classification["is_auspicious"] if full_classification else None
        ),
        "formula": "ผลรวมค่าอักษรทุกตัว; หากเกิน 100 ใช้กฎลดเลขตามเอกสารเลขศาสตร์ที่แนบ",
        "notes": [metadata.get("disclaimer_th", "")] + metadata.get("assumptions", []),
    }

    if galkini is not None:
        result["galkini"] = galkini
        result["galkini_passed"] = galkini.get("passed")
    elif weekday_id:
        from app.services.galkini import check_name

        result["galkini"] = check_name(cleaned_name, weekday_id)
        result["galkini_passed"] = result["galkini"]["passed"]

    return result


def number_lookup(number: int) -> dict[str, Any]:
    if number <= 0:
        raise ValueError("หมายเลขต้องมากกว่า 0")
    effective = _effective_total(number)
    reduced = _digital_root(effective)
    return {
        "number": number,
        "effective_total": effective,
        "digital_root": reduced,
        "classification": _classify(effective),
        "total_meaning": _total_meaning(effective),
        "number_meaning": _short_number_meaning(reduced),
    }

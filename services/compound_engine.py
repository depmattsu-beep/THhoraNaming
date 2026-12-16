"""Deterministic Pali–Sanskrit compound-name generator.

All spelling forms come from app/data/compound_words.json. The engine never
invents a missing stem or sandhi form: if the data needed for a rule is absent,
the request is rejected.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.data_loader import get_compound_words, get_weekday_map
from app.services.galkini import THAI_CONSONANTS, THAI_LEADING_VOWELS, analyse_name
from app.services.numerology import analyse_numerology
from app.services.weekday import normalise_weekday_id

NASAL_GROUPS = [
    ("กขคฆง", "สัง", "N2"),
    ("จฉชซฌญ", "สัญ", "N3"),
    ("ฏฐฑฒณ", "สัณ", "N4"),
    ("ตถทธน", "สัน", "N5"),
    ("ปผพภม", "สัม", "N6"),
    ("ยรลวศษสหฬ", "สัง", "N7"),
]

RULE_TEXT = {
    "E": ("E", "ข้อยกเว้น", "คู่นี้มีรูปคำที่บันทึกไว้ล่วงหน้าในตารางยกเว้น"),
    "M1": ("M1", "สมาสแบบต่อตรง", "นำรูปสมาสของคำหน้าต่อกับคำหลัง"),
    "M2": ("M2", "สมาสตัด ะ", "ตัดสระ ะ ท้ายคำหน้าแล้วต่อกับคำหลัง"),
    "M3": ("M3", "สมาสตัด ์", "ตัดเครื่องหมาย ์ ท้ายคำหน้าโดยคงพยัญชนะ"),
    "M4": ("M4", "สมาสไม่เปลี่ยนรูปคำหลัง", "ไม่เปลี่ยนรูปคำหลังเมื่อต่อสมาส"),
    "V1": ("V1", "สระสนธิ อะ/อา", "ใช้รูปฐานของคำหน้า + สระสนธิของคำหลัง + ส่วนท้าย"),
    "V2": ("V2", "สระสนธิ อิ/อี", "คำหลังขึ้นต้นด้วย อิ/อี ใช้รูปฐาน + สระสนธิ + ส่วนท้าย"),
    "V3": ("V3", "สระสนธิ อิ/อี กับสระอื่น", "ใช้รูปฐานแปลง (ย หรือตัด) + สระสนธิ + ส่วนท้าย"),
    "V4": ("V4", "สระสนธิ อุ/อู", "คำหลังขึ้นต้นด้วย อุ/อู ใช้รูปฐาน + สระสนธิ + ส่วนท้าย"),
    "V5": ("V5", "สระสนธิ อุ/อู กับสระอื่น", "ใช้รูปฐานแปลง (ว) + สระสนธิ + ส่วนท้าย"),
    "P1": ("P1", "พยัญชนะสนธิ โลโป", "ลบท้ายคำหน้าตามรูปที่บันทึกไว้ แล้วต่อกับคำหลัง"),
    "P2": ("P2", "พยัญชนะสนธิ อาเทโส", "แปลงรูปคำหน้าเป็น โอ ตามรูปที่บันทึกไว้ แล้วต่อกับคำหลัง"),
    "N1": ("N1", "นฤคหิตสนธิกับสระ", "ใช้ สม + สระต้นเดิมของคำหลังโดยไม่แปลงสระสนธิ"),
    "N2": ("N2", "นฤคหิตสนธิ วรรคกะ", "สํ เปลี่ยนเป็น สัง เมื่อคำหลังขึ้นต้นด้วยวรรคกะ"),
    "N3": ("N3", "นฤคหิตสนธิ วรรคจะ", "สํ เปลี่ยนเป็น สัญ เมื่อคำหลังขึ้นต้นด้วยวรรคจะ"),
    "N4": ("N4", "นฤคหิตสนธิ วรรคฏะ", "สํ เปลี่ยนเป็น สัณ เมื่อคำหลังขึ้นต้นด้วยวรรคฏะ"),
    "N5": ("N5", "นฤคหิตสนธิ วรรคตะ", "สํ เปลี่ยนเป็น สัน เมื่อคำหลังขึ้นต้นด้วยวรรคตะ"),
    "N6": ("N6", "นฤคหิตสนธิ วรรคปะ", "สํ เปลี่ยนเป็น สัม เมื่อคำหลังขึ้นต้นด้วยวรรคปะ"),
    "N7": ("N7", "นฤคหิตสนธิ เศษวรรค", "สํ เปลี่ยนเป็น สัง เมื่อคำหลังขึ้นต้นด้วยเศษวรรค"),
}


def _norm(value: str | None) -> str:
    return unicodedata.normalize("NFC", (value or "").strip())


def _index(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["word"]: item for item in items}


def _legal() -> str:
    return get_compound_words()["metadata"]["disclaimer_th"]


def _reject(code: str, reason: str, front: dict[str, Any] | None = None, back: dict[str, Any] | None = None) -> dict[str, Any]:
    entry = RULE_TEXT.get(code)
    return {
        "ok": False,
        "rule_code": code,
        "rule_name_th": entry[1] if entry else "ปฏิเสธ",
        "rule_description_th": entry[2] if entry else reason,
        "reason_th": reason,
        "front": front,
        "back": back,
        "legal_disclaimer": _legal(),
    }


def _orig_mark(orig: str | None) -> str:
    """Normalise a human-readable original vowel (อุ, อา, อิ ...) to its mark."""
    value = (orig or "").strip()
    if not value:
        return ""
    if value.startswith("อ") and len(value) > 1:
        return value[1:]
    if value.startswith("โ") and len(value) > 1:
        return "โ" + value[1:] if value[1:] else "โ"
    return value


def _put(stem: str, vowel: str, tail: str) -> str:
    """Place เ/โ (and โอ) before the last consonant of the stem, as required."""
    if not stem:
        return ""
    if vowel in {"เ", "โ", "โอ"}:
        prefix = "โ" if vowel == "โอ" else vowel
        return stem[:-1] + prefix + stem[-1] + tail
    return stem + vowel + tail


def _syllable(onset: str, vowel: str) -> str:
    if vowel in {"เ", "โ", "โอ"}:
        return ("โ" if vowel == "โอ" else vowel) + onset
    return onset + (vowel or "ะ")


def _join_reading(parts: list[str]) -> str:
    return "-".join(part for part in (p.strip("-") for p in parts) if part)


def _read_v(front: dict[str, Any], back: dict[str, Any], rule: str) -> str:
    alt = rule in {"V3", "V5"}
    pre = front.get("alt_pre_syllable") if alt else front.get("pre_syllable")
    onset = front.get("alt_onset") if alt else front.get("onset")
    syl = _syllable(onset or "", back.get("sandhi_vowel") or "")
    parts = [pre or front.get("reading") or "", syl]
    if back.get("first_coda"):
        parts.append(back["first_coda"])
    if back.get("tail_reading"):
        parts.append(back["tail_reading"])
    return _join_reading(parts)


def _read_n(front: dict[str, Any], back: dict[str, Any], rule: str) -> str:
    if rule == "N1":
        return _join_reading([
            front.get("pre_syllable") or "สะ",
            _syllable(front.get("onset") or "ม", _orig_mark(back.get("orig_vowel"))),
            back.get("tail_reading") or "",
        ])
    # N2–N7 reading uses the nasal prefix + the back-word reading.
    nasal = next(item[1] for item in NASAL_GROUPS if item[2] == rule)
    return _join_reading([nasal, back.get("reading") or ""])


def _read_m(front: dict[str, Any], back: dict[str, Any]) -> str:
    return _join_reading([front.get("reading") or "", back.get("reading") or ""])


def _read_p(front: dict[str, Any], back: dict[str, Any]) -> str:
    return _join_reading([front.get("pre_syllable") or "", back.get("reading") or ""])


def _find_nasal(word: str) -> tuple[str, str] | None:
    if not word:
        return None
    first = word[0]
    for chars, prefix, code in NASAL_GROUPS:
        if first in chars:
            return prefix, code
    return None


def _g4_blocked(front_word: str, back_word: str) -> dict[str, Any] | None:
    for pair in get_compound_words().get("blocked_pairs", []):
        if pair["front"] == front_word and pair["back"] == back_word:
            return pair
    return None


def _filters(name: str, name_type: str) -> dict[str, Any] | None:
    data = get_compound_words()
    if any(name == blocked for blocked in data.get("blocked_names", [])):
        return _reject("G8", f"“{name}” อยู่ในรายชื่อที่ห้ามใช้ตั้งชื่อ (พระปรมาภิไธย พระนามพระราชินี หรือราชทินนาม)",)
    if any(name.startswith(prefix) for prefix in data.get("blocked_prefixes", [])):
        return _reject("G8", f"“{name}” ขึ้นต้นด้วยคำสงวน “{name[0:len(data['blocked_prefixes'][0])]}” ที่ห้ามใช้ตั้งชื่อ",)
    if name_type == "surname":
        consonants = len([ch for ch in name if "\u0E01" <= ch <= "\u0E2E"])
        if consonants > 10:
            return _reject("มาตรา 8", f"นามสกุลมีพยัญชนะไทย {consonants} ตัว เกิน 10 ตัวตามมาตรา 8 แห่งพระราชบัญญัติชื่อบุคคล พ.ศ. 2505",)
    return None


THAI_WORD_RE = re.compile(r"^[\u0E01-\u0E2E\u0E30-\u0E3A\u0E40-\u0E4E]+$")
FORBIDDEN_ROOT_TERMS = ("ภัย", "ทุร", "มัจจุ", "อุบัติเหตุ", "อัคคี")
SANDHI_TYPES = {"normal", "consonant_p1", "consonant_p2", "niggahita"}
# Obvious Thai/foreign roots that must never be accepted as Pali–Sanskrit even
# if the model mislabels their origin.  The curated bank is exempt.
NON_PALI_ROOTS = {
    "เจ้า", "ไม้", "ใจ", "น้ำ", "ทอง", "แก้ว", "บ้าน", "เมือง", "คน",
    "พ่อ", "แม่", "ลูก", "ดอก", "บัว", "ฟ้า", "ดิน", "ไฟ", "ดี", "ชั่ว",
    "ใหญ่", "เล็ก", "เวลา", "ดำ", "แดง", "ขาว", "ดอกบัว", "ทะเล",
    "มหาสมุทร", "ความสุข", "การให้", "ที่รัก", "ความดีงาม", "ผู้เป็นใหญ่",
    "เครื่องประดับ",
}


def _is_thai_word(value: str) -> bool:
    if not value or not THAI_WORD_RE.fullmatch(value):
        return False
    return not any(char in "ๆฯ" for char in value)


def _orthography_error(name: str) -> str | None:
    """Reject names with Thai orthography that cannot be read as written."""
    if not name or not _is_thai_word(name):
        return "ชื่อที่ประสมได้มีอักขระที่ไม่ใช่ภาษาไทยหรือมีช่องว่าง"
    if len(name) < 2:
        return "ชื่อที่ประสมได้สั้นเกินไป"
    if name[0] in "ะาำิีึืุู่้๊๋์็":
        return "ชื่อขึ้นต้นด้วยเครื่องหมายหรือสระที่ไม่ใช่สระนำหน้า"
    for index in range(len(name) - 1):
        if name[index] in THAI_LEADING_VOWELS and name[index + 1] in THAI_LEADING_VOWELS:
            return "สระนำหน้าซ้อนกัน เช่น เเ โเ ซึ่งผิดอักขรวิธีไทย"
        if name[index] == name[index + 1] and name[index] in "าำิีึืุู":
            return "สระเดียวกันซ้ำติดกัน ซึ่งผิดอักขรวิธีไทย"
        if name[index] in "่้๊๋" and name[index + 1] in "่้๊๋":
            return "วรรณยุกต์ซ้ำติดกัน ซึ่งผิดอักขรวิธีไทย"
    for index, char in enumerate(name):
        if char == "์" and index != len(name) - 1:
            return "เครื่องหมายการันต์ (์) ค้างอยู่กลางคำ"
        if char == "ะ" and index != len(name) - 1:
            return "สระ ะ ค้างอยู่กลางคำ"
        if char == "ํ":
            return "มีนิคหิต (ํ) ค้างอยู่ในชื่อ"
    for index in range(len(name) - 2):
        if (
            name[index] == name[index + 1] == name[index + 2]
            and name[index] in THAI_CONSONANTS
        ):
            return "พยัญชนะซ้อนกันสามตัวจนอ่านไม่ได้"
    return None


def _normalise_origin(value: Any) -> str | None:
    text = _norm(str(value or "")).lower()
    pali = "บาลี" in text or "pali" in text or "pāli" in text
    sanskrit = "สันสกฤต" in text or "sanskrit" in text or "saṃskṛt" in text
    if pali and not sanskrit:
        return "บาลี"
    if sanskrit and not pali:
        return "สันสกฤต"
    return None


def _normalise_final_vowel(value: Any) -> str | None:
    text = _norm(str(value or "")).lower()
    mapping = {
        "a": "a",
        "ā": "a",
        "อะ": "a",
        "อา": "a",
        "า": "a",
        "i": "i",
        "ī": "i",
        "อิ": "i",
        "อี": "i",
        "ิ": "i",
        "ี": "i",
        "u": "u",
        "ū": "u",
        "อุ": "u",
        "อู": "u",
        "ุ": "u",
        "ู": "u",
    }
    return mapping.get(text)


def _normalise_sandhi_type(value: Any) -> str:
    text = _norm(str(value or "")).lower()
    return text if text in SANDHI_TYPES else "normal"


def _clean_word(value: Any, limit: int = 80) -> str:
    text = _norm(str(value or ""))
    text = re.sub(r"\s+", "", text)
    return text[:limit]


def _clean_meaning(value: Any, limit: int = 160) -> str:
    text = _norm(str(value or ""))
    text = re.sub(r"\s+", " ", text)
    return text[:limit]


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y", "ใช่"}
    return bool(value)


def _normalise_candidate_front(
    raw: Any, bank_index: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    word = _clean_word(raw.get("word"))
    if word == "สำ":
        word = "สํ"
    if not word:
        return None
    bank_item = bank_index.get(word)
    if bank_item is not None:
        item = dict(bank_item)
        item["_source"] = "bank"
        return item

    if not _is_thai_word(word) or word in NON_PALI_ROOTS:
        return None
    origin = _normalise_origin(raw.get("origin"))
    meaning = _clean_meaning(raw.get("meaning"))
    if origin is None or not meaning:
        return None

    stem = _clean_word(raw.get("stem")) or word
    samasa_form = _clean_word(raw.get("samasa_form")) or stem
    reading = _clean_meaning(raw.get("reading")) or word
    onset = _clean_word(raw.get("onset"))
    pre_syllable = _clean_meaning(raw.get("pre_syllable")) or reading
    final_vowel = _normalise_final_vowel(raw.get("final_vowel"))
    if final_vowel is None:
        if word.endswith(("า", "ะ")):
            final_vowel = "a"
        elif word.endswith(("ิ", "ี")):
            final_vowel = "i"
        elif word.endswith(("ุ", "ู")):
            final_vowel = "u"
        else:
            final_vowel = "a"
    sandhi_type = _normalise_sandhi_type(raw.get("sandhi_type"))
    alt_stem = _clean_word(raw.get("alt_stem")) or None
    alt_onset = _clean_word(raw.get("alt_onset")) or None
    alt_pre_syllable = _clean_meaning(raw.get("alt_pre_syllable")) or None
    p_form = _clean_word(raw.get("p_form")) or None

    if not stem or not samasa_form or not reading:
        return None
    if not _is_thai_word(stem) or not _is_thai_word(samasa_form):
        return None
    if alt_stem and not _is_thai_word(alt_stem):
        return None
    if p_form and not _is_thai_word(p_form):
        return None
    if sandhi_type in {"consonant_p1", "consonant_p2"} and not p_form:
        return None
    if sandhi_type == "niggahita" and word not in {"สํ", "สำ"}:
        return None

    # The deterministic M rules expect the consonant-initial form without the
    # final ะ/์; strip it when the model supplied the citation form unchanged.
    if word.endswith("ะ") and samasa_form.endswith("ะ") and len(samasa_form) > 1:
        samasa_form = samasa_form[:-1]
    if word.endswith("์") and samasa_form.endswith("์") and len(samasa_form) > 1:
        samasa_form = samasa_form[:-1]

    if not onset:
        onset = stem[-1] if stem and stem[-1] in THAI_CONSONANTS else ""
    if alt_stem and not alt_onset:
        alt_onset = alt_stem[-1] if alt_stem[-1] in THAI_CONSONANTS else onset
    if alt_stem and not alt_pre_syllable:
        alt_pre_syllable = pre_syllable

    return {
        "word": word,
        "origin": origin,
        "meaning": meaning,
        "position": "front",
        "stem": stem,
        "onset": onset,
        "pre_syllable": pre_syllable,
        "samasa_form": samasa_form,
        "reading": reading,
        "final_vowel": final_vowel,
        "alt_stem": alt_stem,
        "alt_onset": alt_onset,
        "alt_pre_syllable": alt_pre_syllable,
        "sandhi_type": sandhi_type,
        "p_form": p_form,
        "is_inauspicious": False,
        "_source": "llm",
    }


def _normalise_candidate_back(
    raw: Any, bank_index: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    word = _clean_word(raw.get("word"))
    if not word:
        return None
    bank_item = bank_index.get(word)
    if bank_item is not None:
        item = dict(bank_item)
        item["_source"] = "bank"
        return item

    if not _is_thai_word(word) or word in NON_PALI_ROOTS:
        return None
    origin = _normalise_origin(raw.get("origin"))
    meaning = _clean_meaning(raw.get("meaning"))
    reading = _clean_meaning(raw.get("reading"))
    if origin is None or not meaning or not reading:
        return None

    starts_with_vowel = _as_bool(raw.get("starts_with_vowel"))
    if starts_with_vowel:
        orig_vowel = _clean_meaning(raw.get("orig_vowel"))
        sandhi_vowel = _clean_word(raw.get("sandhi_vowel"))
        tail = _clean_word(raw.get("tail"))
        tail_reading = _clean_meaning(raw.get("tail_reading"))
        if not orig_vowel or not sandhi_vowel:
            return None
    else:
        orig_vowel = None
        sandhi_vowel = None
        tail = ""
        tail_reading = ""

    first_coda = _clean_word(raw.get("first_coda"))

    return {
        "word": word,
        "origin": origin,
        "meaning": meaning,
        "position": "back",
        "reading": reading,
        "starts_with_vowel": starts_with_vowel,
        "orig_vowel": orig_vowel,
        "sandhi_vowel": sandhi_vowel,
        "first_coda": first_coda,
        "tail": tail,
        "tail_reading": tail_reading,
        "is_inauspicious": False,
        "_source": "llm",
    }


def _forbidden_root_reason(
    front: dict[str, Any], back: dict[str, Any]
) -> str | None:
    if str(front.get("word") or "").startswith("พระ") or str(
        back.get("word") or ""
    ).startswith("พระ"):
        return "คำนำหน้า “พระ” ถูกปิดไม่ให้ใช้ตั้งชื่อ"
    blob = " ".join(
        str(part or "")
        for part in (
            front.get("word"),
            front.get("meaning"),
            back.get("word"),
            back.get("meaning"),
        )
    )
    for term in FORBIDDEN_ROOT_TERMS:
        if term in blob:
            return f"รากศัพท์หรือความหมายมีคำต้องห้าม “{term}”"
    return None


def list_words() -> dict[str, Any]:
    data = get_compound_words()
    return {
        "front_words": data.get("front_words", []),
        "back_words": data.get("back_words", []),
        "blocked_pairs": data.get("blocked_pairs", []),
        "metadata": data.get("metadata", {}),
    }


def _finalise_compound(
    front: dict[str, Any],
    back: dict[str, Any],
    *,
    name_type: str,
    weekday_id: str | None,
    strict_galkini: bool,
    orthography_check: bool = False,
) -> dict[str, Any]:
    """Compose one verified pair and attach galkini/numerology/legal checks."""
    data = get_compound_words()
    blocked = _g4_blocked(front["word"], back["word"])
    if blocked:
        return _reject(
            "G4",
            blocked.get("reason_th")
            or "คู่นี้มีความหมายเรียงกันแบบ “และ” แปลจากหลังมาหน้าไม่ได้",
            front,
            back,
        )

    key = f"{front['word']}+{back['word']}"
    exception = data.get("exceptions", {}).get(key)
    if exception:
        name = exception["name"]
        reading = exception.get("reading", "")
        rule = "E"
        rule_name = exception.get("rule_name_th") or RULE_TEXT["E"][1]
        rule_desc = exception.get("reason_th") or RULE_TEXT["E"][2]
    else:
        result = _compose(front, back)
        if not result.get("ok"):
            return _reject(result["rule_code"], result["reason_th"], front, back)
        name = result["name"]
        reading = result["reading"]
        rule = result["rule_code"]
        rule_name = result.get("rule_name_th") or RULE_TEXT[rule][1]
        rule_desc = result.get("rule_description_th") or RULE_TEXT[rule][2]

    if orthography_check:
        orthography_error = _orthography_error(name)
        if orthography_error:
            return _reject("G9", orthography_error, front, back)

    filter_result = _filters(name, name_type)
    if filter_result:
        filter_result["front"] = front
        filter_result["back"] = back
        return filter_result

    galkini = None
    if weekday_id:
        galkini = analyse_name(name, weekday_id, mode="all" if strict_galkini else "initial")
    numerology = analyse_numerology(name)

    return {
        "ok": True,
        "name": name,
        "front": front,
        "back": back,
        "rule_code": rule,
        "rule_name_th": rule_name,
        "rule_description_th": rule_desc,
        "reading": reading,
        "meaning_th": f"{back['meaning']} ({front['meaning']})",
        "galkini": galkini,
        "numerology": numerology,
        "legal_disclaimer": _legal(),
    }


def create_compound(
    front_word: str,
    back_word: str,
    *,
    name_type: str = "first",
    weekday_id: str | None = None,
    strict_galkini: bool = False,
) -> dict[str, Any]:
    data = get_compound_words()
    front = _index(data.get("front_words", [])).get(_norm(front_word))
    back = _index(data.get("back_words", [])).get(_norm(back_word))
    if _norm(front_word).startswith("พระ"):
        return _reject("G8", "คำนำหน้า “พระ” ถูกปิดไม่ให้ใช้ตั้งชื่อ", front, back)
    if front is None or back is None:
        return _reject(
            "G1",
            "คำที่เลือกต้องมีอยู่ในคลังคำบาลี–สันสกฤตที่ตรวจสอบแล้วเท่านั้น (ห้ามพิมพ์คำเองหรือใช้คำไทย/เขมร/อังกฤษ)",
            front,
            back,
        )

    if front.get("is_inauspicious") or back.get("is_inauspicious"):
        return _reject("G8", "คำที่เลือกมีความหมายไม่เป็นมงคลและถูกปิดไม่ให้ใช้ตั้งชื่อ", front, back)

    return _finalise_compound(
        front,
        back,
        name_type=name_type,
        weekday_id=weekday_id,
        strict_galkini=strict_galkini,
    )


def _compose(front: dict[str, Any], back: dict[str, Any]) -> dict[str, Any]:
    """Apply N → P → V → M after E has already been checked."""
    if front.get("sandhi_type") == "niggahita":
        if back.get("starts_with_vowel"):
            stem = front.get("stem") or "สม"
            vowel = _orig_mark(back.get("orig_vowel"))
            tail = back.get("tail") or ""
            if not vowel or not tail:
                return {"ok": False, "rule_code": "N", "reason_th": "ข้อมูลสระหรือส่วนท้ายของคำหลังไม่ครบสำหรับนฤคหิตสนธิ"}
            return {
                "ok": True,
                "name": _put(stem, vowel, tail),
                "reading": _read_n(front, back, "N1"),
                "rule_code": "N1",
            }
        nasal = _find_nasal(back["word"])
        if nasal is None:
            return {"ok": False, "rule_code": "N", "reason_th": "ไม่มีกฎนฤคหิตสนธิสำหรับพยัญชนะต้นของคำหลังนี้"}
        prefix, rule = nasal
        return {
            "ok": True,
            "name": prefix + back["word"],
            "reading": _read_n(front, back, rule),
            "rule_code": rule,
        }

    if front.get("sandhi_type") in {"consonant_p1", "consonant_p2"}:
        if back.get("starts_with_vowel"):
            return {"ok": False, "rule_code": "P", "reason_th": "พยัญชนะสนธิ (P) ใช้ได้เฉพาะเมื่อคำหลังขึ้นต้นด้วยพยัญชนะ หากขึ้นต้นด้วยสระและไม่มีในตารางยกเว้นต้องปฏิเสธ"}
        p_form = front.get("p_form")
        if not p_form:
            return {"ok": False, "rule_code": "P", "reason_th": "คำหน้านี้ไม่มีรูปพยัญชนะสนธิที่บันทึกไว้"}
        rule = "P1" if front["sandhi_type"] == "consonant_p1" else "P2"
        return {
            "ok": True,
            "name": p_form + back["word"],
            "reading": _read_p(front, back),
            "rule_code": rule,
        }

    if back.get("starts_with_vowel"):
        final = front.get("final_vowel", "a")
        sandhi = back.get("sandhi_vowel")
        tail = back.get("tail") or ""
        if final == "a":
            rule = "V1"
            stem = front.get("stem") or ""
            if not stem:
                return {"ok": False, "rule_code": "V1", "reason_th": "คำหน้านี้ไม่มีรูปฐานสำหรับสระสนธิ"}
            name = _put(stem, sandhi or "", tail)
            return {"ok": True, "name": name, "reading": _read_v(front, back, rule), "rule_code": rule}
        if final == "i":
            if sandhi in {"ิ", "ี"}:
                rule = "V2"
                stem = front.get("stem") or ""
                if not stem:
                    return {"ok": False, "rule_code": "V2", "reason_th": "คำหน้านี้ไม่มีรูปฐานสำหรับสระสนธิ"}
                return {"ok": True, "name": _put(stem, sandhi, tail), "reading": _read_v(front, back, rule), "rule_code": rule}
            rule = "V3"
            alt = front.get("alt_stem")
            if not alt:
                return {"ok": False, "rule_code": "V3", "reason_th": "คำหน้านี้ไม่มีรูปฐานแปลง (ย หรือตัด) สำหรับสระสนธิแบบ V3"}
            return {"ok": True, "name": _put(alt, sandhi or "", tail), "reading": _read_v(front, back, rule), "rule_code": rule}
        rule4 = "V4" if sandhi in {"ุ", "ู"} else "V5"
        alt = front.get("stem") if rule4 == "V4" else front.get("alt_stem")
        if not alt:
            return {"ok": False, "rule_code": rule4, "reason_th": "คำหน้านี้ไม่มีรูปฐานหรือรูปฐานแปลงที่จำเป็นสำหรับสระสนธิ"}
        return {"ok": True, "name": _put(alt, sandhi or "", tail), "reading": _read_v(front, back, rule4), "rule_code": rule4}

    # Consonant-initial back word → M rules.
    samasa = front.get("samasa_form") or front["word"]
    if front["word"].endswith("์"):
        rule = "M3"
    elif front["word"].endswith("ะ") and not samasa.endswith("ะ"):
        rule = "M2"
    else:
        rule = "M1"
    return {
        "ok": True,
        "name": samasa + back["word"],
        "reading": _read_m(front, back),
        "rule_code": rule,
    }


# ---------------------------------------------------------------------------
# AI-assisted generation: free-form prompt -> Gemini root bank -> rules
# ---------------------------------------------------------------------------

COMPOUND_AI_DISCLAIMER = (
    "ชื่อที่สร้างขึ้นประสมตามหลักไวยากรณ์บาลี–สันสกฤตในคลังคำ "
    "นายทะเบียนท้องที่เป็นผู้มีอำนาจพิจารณาอนุมัติชื่อขั้นสุดท้าย "
    "และการตรวจนามสกุลซ้ำต้องดำเนินการกับสำนักทะเบียน"
)

COMPOUND_NAME_TYPE_LABELS = {
    "first": "ชื่อจริง",
    "surname": "นามสกุล",
}

COMPOUND_GENDER_LABELS = {
    "male": "ชาย",
    "female": "หญิง",
    "unisex": "ใช้ได้ทั้งสองเพศ",
    "any": "ไม่จำกัดเพศ",
}

# Lightweight Thai concept map used only by the deterministic fallback and for
# ordering cross-pairs.  It never changes spelling: every candidate still goes
# through the deterministic composition rules and the curated word bank.
CONCEPT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "ปัญญา": ("ปัญญา", "วิชา", "ครู", "คำสอน", "แพทย์", "อายุ"),
    "สติปัญญา": ("ปัญญา", "วิชา", "ครู", "คำสอน"),
    "ฉลาด": ("ปัญญา", "วิชา"),
    "ความรู้": ("ปัญญา", "วิชา", "ครู", "คำสอน"),
    "ทรัพย์": ("ทรัพย์", "แก้ว", "บ่อเกิด"),
    "ทรัพย์สมบัติ": ("ทรัพย์", "แก้ว", "บ่อเกิด"),
    "ร่ำรวย": ("ทรัพย์", "แก้ว", "บ่อเกิด"),
    "มั่งคั่ง": ("ทรัพย์", "แก้ว", "บ่อเกิด"),
    "มั่นคง": ("ฐานที่", "ผู้ทรงไว้", "แผ่นดิน", "ความเจริญ", "หนัก"),
    "ความมั่นคง": ("ฐานที่", "ผู้ทรงไว้", "แผ่นดิน", "ความเจริญ"),
    "ผู้นำ": ("ผู้เป็นใหญ่", "อำนาจ", "พระราชา", "ยศ", "เกียรติอำนาจ"),
    "ความเป็นผู้นำ": ("ผู้เป็นใหญ่", "อำนาจ", "พระราชา", "ยศ"),
    "บารมี": ("ผู้เป็นใหญ่", "อำนาจ", "ยศ", "เกียรติอำนาจ"),
    "อำนาจ": ("อำนาจ", "ผู้เป็นใหญ่", "เกียรติอำนาจ"),
    "เจริญ": ("ความเจริญ", "การรุ่งขึ้น"),
    "รุ่งเรือง": ("ความเจริญ", "การรุ่งขึ้น", "พระอาทิตย์"),
    "ก้าวหน้า": ("ความเจริญ", "การรุ่งขึ้น"),
    "ดีงาม": ("ความดีงาม", "ผู้เป็นที่รัก", "ที่รัก"),
    "งดงาม": ("ความดีงาม", "เครื่องประดับ", "ดอกบัว"),
    "อ่อนโยน": ("ความดีงาม", "ผู้เป็นที่รัก", "ที่รัก", "การให้"),
    "เมตตา": ("ความดีงาม", "ที่รัก", "การให้", "ผู้เป็นที่รัก"),
    "เกียรติ": ("เกียรติ", "เกียรติอำนาจ", "ยศ"),
    "เกียรติยศ": ("เกียรติ", "เกียรติอำนาจ", "ยศ"),
    "ชื่อเสียง": ("เกียรติ", "ยศ", "ความนิยม"),
    "วงศ์": ("วงศ์ตระกูล", "ผู้ทรงไว้"),
    "ตระกูล": ("วงศ์ตระกูล", "ผู้ทรงไว้"),
    "วงศ์ตระกูล": ("วงศ์ตระกูล", "ผู้ทรงไว้"),
    "สุข": ("ความสุข",),
    "ความสุข": ("ความสุข",),
    "ประเสริฐ": ("ประเสริฐ", "ความดีงาม", "แก้ว"),
    "แก้ว": ("แก้ว",),
    "พระอาทิตย์": ("พระอาทิตย์", "การรุ่งขึ้น"),
    "แสง": ("พระอาทิตย์", "การรุ่งขึ้น"),
    "รุ่งอรุณ": ("การรุ่งขึ้น", "พระอาทิตย์"),
    "ชัยชนะ": ("ชัยชนะ",),
    "ชนะ": ("ชัยชนะ",),
    "ศิลปะ": ("ศิลปะ", "การกระทำ"),
    "สร้างสรรค์": ("ศิลปะ", "การกระทำ"),
    "แพทย์": ("แพทย์", "อายุ"),
    "หมอ": ("แพทย์", "อายุ"),
    "สุขภาพ": ("แพทย์", "อายุ"),
    "ครู": ("ครู", "คำสอน", "วิชา"),
    "อาจารย์": ("ครู", "คำสอน", "วิชา"),
    "สอน": ("ครู", "คำสอน", "วิชา"),
    "ราชา": ("พระราชา", "ผู้เป็นใหญ่"),
    "กษัตริย์": ("พระราชา", "ผู้เป็นใหญ่"),
    "ราชินี": ("พระราชินี", "ผู้เป็นใหญ่"),
    "บุตร": ("ลูก", "น้อง"),
    "ลูก": ("ลูก", "น้อง"),
    "ทายาท": ("ลูก", "น้อง", "วงศ์ตระกูล"),
    "ใจ": ("ใจ",),
    "จิตใจ": ("ใจ",),
    "สามัคคี": ("ความพร้อมเพรียง", "พร้อม"),
    "พร้อมเพรียง": ("ความพร้อมเพรียง", "พร้อม"),
    "รวมพลัง": ("ความพร้อมเพรียง", "พร้อม"),
    "ใหญ่": ("ใหญ่", "ผู้เป็นใหญ่"),
    "ยิ่งใหญ่": ("ใหญ่", "ผู้เป็นใหญ่", "อำนาจ"),
    "ลับ": ("ลับ", "เร้น"),
    "เร้น": ("ลับ", "เร้น"),
    "เวลา": ("เวลา",),
    "ดอกบัว": ("ดอกบัว",),
    "บัว": ("ดอกบัว",),
    "ทะเล": ("ทะเล",),
    "มหาสมุทร": ("ทะเล",),
    "การให้": ("การให้",),
    "ให้": ("การให้",),
    "เครื่องประดับ": ("เครื่องประดับ",),
    "เครื่องมือ": ("เครื่องมือ",),
    "ค้ำจุน": ("การค้ำจุน",),
    "สนับสนุน": ("การค้ำจุน",),
    "อัศจรรย์": ("ความอัศจรรย์",),
    "มหัศจรรย์": ("ความอัศจรรย์",),
    "คำสอน": ("คำสอน", "ครู", "วิชา"),
    "การมา": ("การมา",),
    "เดินทาง": ("ผู้เที่ยวไป",),
    "ผู้กล้า": ("ผู้กล้า", "กล้า"),
    "ความเพียร": ("ความเพียร",),
    "ยั่งยืน": ("ยั่งยืน",),
    "บริสุทธิ์": ("บริสุทธิ์",),
    "ฟ้า": ("ฟ้า",),
    "ผู้รู้แจ้ง": ("ผู้รู้แจ้ง", "ความรู้"),
    "กรุณา": ("กรุณา", "ความดีงาม", "การให้"),
    "สิริ": ("สิริ", "ความรุ่งเรือง"),
}


def _prompt_requests_strict_galkini(text: str) -> bool:
    return bool(
        re.search(
            r"ปลอด(?:อักษร)?กาลกิณี|ไม่(?:เอา|ให้มี|ต้องการ)?(?:อักษร)?กาลกิณี|"
            r"ไม่มี(?:อักษร)?กาลกิณี|เลี่ยง(?:อักษร)?กาลกิณี",
            text or "",
        )
    )


def _weekday_or_none(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return normalise_weekday_id(value)
    except Exception:
        return None


def _meaning_terms(item: dict[str, Any]) -> list[str]:
    meaning = _norm(item.get("meaning"))
    return [
        term
        for term in re.split(r"[\s/·,;:()\[\]{}]+", meaning)
        if len(term) >= 2
    ]


def _word_score(item: dict[str, Any], text: str) -> float:
    meaning = _norm(item.get("meaning"))
    score = 0.0
    if meaning and meaning in text:
        score += 8.0
    for term in _meaning_terms(item):
        if term in text:
            score += 3.0
    for concept, synonyms in CONCEPT_SYNONYMS.items():
        if concept not in text:
            continue
        if any(syn in meaning or meaning in syn for syn in synonyms):
            score += 4.0
    return score


def _ranked_words(
    items: list[dict[str, Any]], text: str
) -> list[dict[str, Any]]:
    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: (-_word_score(pair[1], text), pair[0]))
    return [item for _, item in indexed]


def _name_blocked_by_initial(name: str, initials: set[str]) -> bool:
    if not name or not initials:
        return False
    if name[0] in initials:
        return True
    first_consonant = next((char for char in name if char in THAI_CONSONANTS), "")
    return bool(first_consonant and first_consonant in initials)


def _merge_unique_words(*groups: Any) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for value in group or []:
            key = _norm(str(value or ""))
            if not key or key in seen:
                continue
            seen.add(key)
            merged.append(key)
    return merged


def ai_generate_compound_names(
    prompt: str,
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
    strict_galkini: bool = False,
    limit: int = 6,
    exclude_names: list[str] | None = None,
    exclude_fronts: list[str] | None = None,
) -> dict[str, Any]:
    """Turn a free-form Thai prompt into rule-checked compound names.

    Gemini acts as a large Pali–Sanskrit root bank and returns 20–25 fully
    structured root pairs.  The engine then:

    * prefers the curated form whenever a root exists in ``compound_words.json``;
    * composes every pair through the deterministic E → N → P → V → M rules;
    * applies orthography, inauspicious-word, legal-name, galkini, leading-vowel
      and initial filters;
    * enforces uniqueness of name, front word and back word within one batch;
    * calls Gemini once more with the accumulated exclusions when it needs more
      names, and falls back to the curated word bank without an API key.
    """
    text = _norm(prompt)[:1000]
    if not text:
        raise ValueError("กรุณาพิมพ์ความต้องการของชื่อที่อยากสร้าง")

    limit = max(1, min(int(limit or 6), 12))
    data = get_compound_words()
    fronts = [
        item
        for item in data.get("front_words", [])
        if not item.get("is_inauspicious")
    ]
    backs = [
        item
        for item in data.get("back_words", [])
        if not item.get("is_inauspicious")
    ]
    all_fronts = _index(data.get("front_words", []))
    all_backs = _index(data.get("back_words", []))

    exclude_name_list = _merge_unique_words(exclude_names)[:60]
    exclude_front_list = _merge_unique_words(exclude_fronts)[:25]
    exclude_name_set = set(exclude_name_list)
    exclude_front_set = set(exclude_front_list)

    # Lazy import keeps the deterministic engine usable without the AI stack.
    from app.services.llm_advisor import extract_compound_intent

    intent, meta = extract_compound_intent(
        text,
        fronts,
        backs,
        name_type=name_type,
        weekday_id=weekday_id,
        exclude_names=exclude_name_list,
        exclude_fronts=exclude_front_list,
        timeout=30,
    )

    resolved_name_type = (
        name_type
        if name_type in {"first", "surname"}
        else (intent.get("name_type") if intent.get("name_type") in {"first", "surname"} else "first")
    )
    resolved_weekday = _weekday_or_none(weekday_id) or _weekday_or_none(intent.get("weekday"))
    strict = bool(strict_galkini) or _prompt_requests_strict_galkini(text)
    exclude_vowel = bool(intent.get("exclude_leading_vowel"))
    initials = {str(item).strip() for item in (intent.get("excluded_initials") or []) if str(item).strip()}

    seen_names: set[str] = set(exclude_name_set)
    seen_fronts: set[str] = set(exclude_front_set)
    seen_backs: set[str] = set()
    items: list[dict[str, Any]] = []
    checked = 0
    rejected = 0
    galkini_filtered = 0
    leading_vowel_filtered = 0
    initial_filtered = 0
    duplicates_removed = 0
    front_duplicates_removed = 0
    back_duplicates_removed = 0
    excluded_names_removed = 0
    excluded_fronts_removed = 0
    orthography_filtered = 0
    forbidden_filtered = 0
    invalid_roots = 0
    bank_fronts_used = 0
    bank_backs_used = 0
    llm_fronts_used = 0
    llm_backs_used = 0

    def consider(front_raw: Any, back_raw: Any) -> bool:
        nonlocal checked, rejected, galkini_filtered
        nonlocal leading_vowel_filtered, initial_filtered, duplicates_removed
        nonlocal front_duplicates_removed, back_duplicates_removed
        nonlocal excluded_names_removed, excluded_fronts_removed
        nonlocal orthography_filtered, forbidden_filtered, invalid_roots
        nonlocal bank_fronts_used, bank_backs_used, llm_fronts_used, llm_backs_used
        checked += 1
        front = _normalise_candidate_front(front_raw, all_fronts)
        back = _normalise_candidate_back(back_raw, all_backs)
        if front is None or back is None:
            invalid_roots += 1
            rejected += 1
            return False

        front_word = front["word"]
        back_word = back["word"]
        # A model-supplied root must not be reused in the opposite position.
        # For example "ยสส" is a curated front-only word; using it as a back
        # root would produce a name the deterministic bank API cannot verify.
        if front.get("_source") != "bank" and front_word in all_backs:
            invalid_roots += 1
            rejected += 1
            return False
        if back.get("_source") != "bank" and back_word in all_fronts:
            invalid_roots += 1
            rejected += 1
            return False
        if front_word in exclude_front_set:
            excluded_fronts_removed += 1
            rejected += 1
            return False
        if front_word in seen_fronts:
            front_duplicates_removed += 1
            rejected += 1
            return False
        if back_word in seen_backs:
            back_duplicates_removed += 1
            rejected += 1
            return False
        if front.get("is_inauspicious") or back.get("is_inauspicious"):
            forbidden_filtered += 1
            rejected += 1
            return False
        forbidden = _forbidden_root_reason(front, back)
        if forbidden:
            forbidden_filtered += 1
            rejected += 1
            return False

        result = _finalise_compound(
            front,
            back,
            name_type=resolved_name_type,
            weekday_id=resolved_weekday,
            strict_galkini=strict,
            orthography_check=True,
        )
        if not result.get("ok"):
            rejected += 1
            if result.get("rule_code") == "G9":
                orthography_filtered += 1
            return False

        name = result.get("name") or ""
        if name in exclude_name_set:
            excluded_names_removed += 1
            rejected += 1
            return False
        if name in seen_names:
            duplicates_removed += 1
            rejected += 1
            return False
        if resolved_weekday and strict:
            galkini = result.get("galkini") or {}
            if not galkini.get("passed", True):
                galkini_filtered += 1
                rejected += 1
                return False
        if exclude_vowel and name and name[0] in THAI_LEADING_VOWELS:
            leading_vowel_filtered += 1
            rejected += 1
            return False
        if _name_blocked_by_initial(name, initials):
            initial_filtered += 1
            rejected += 1
            return False

        seen_names.add(name)
        seen_fronts.add(front_word)
        seen_backs.add(back_word)
        if front.get("_source") == "bank":
            bank_fronts_used += 1
        else:
            llm_fronts_used += 1
        if back.get("_source") == "bank":
            bank_backs_used += 1
        else:
            llm_backs_used += 1

        result["front"].pop("_source", None)
        result["back"].pop("_source", None)
        # The AI result deliberately hides internal rule codes; the
        # deterministic create_compound() still returns them for tests/API.
        result.pop("rule_code", None)
        result.pop("rule_name_th", None)
        result.pop("rule_description_th", None)
        items.append(result)
        return True

    # 1) Structured root pairs from Gemini (or bank-only pairs in fallback).
    initial_candidates = list(intent.get("candidates") or [])
    ai_candidates_total = len(initial_candidates)
    for candidate in initial_candidates:
        if len(items) >= limit:
            break
        if isinstance(candidate, dict):
            consider(candidate.get("front"), candidate.get("back"))

    # 2) Supplemental Gemini round with all accumulated exclusions.
    llm_rounds = 1 if meta.get("mode") == "llm" else 0
    topup_fallback_reason: str | None = None
    while meta.get("mode") == "llm" and len(items) < limit and llm_rounds < 3:
        topup_names = _merge_unique_words(exclude_name_list, seen_names)
        topup_fronts = _merge_unique_words(exclude_front_list, seen_fronts)
        topup_backs = _merge_unique_words(seen_backs)
        topup_intent, topup_meta = extract_compound_intent(
            text,
            fronts,
            backs,
            name_type=name_type,
            weekday_id=weekday_id,
            exclude_names=topup_names,
            exclude_fronts=topup_fronts,
            exclude_backs=topup_backs,
            timeout=30,
        )
        llm_rounds += 1
        if topup_meta.get("mode") != "llm":
            topup_fallback_reason = topup_meta.get("fallback_reason")
            break
        topup_candidates = list(topup_intent.get("candidates") or [])
        ai_candidates_total += len(topup_candidates)
        if not topup_candidates:
            break
        for candidate in topup_candidates:
            if len(items) >= limit:
                break
            if isinstance(candidate, dict):
                consider(candidate.get("front"), candidate.get("back"))

    # 3) Offline/remaining top-up from the curated word bank.  One name per
    # front and one per back keeps the whole batch strictly unique.
    if len(items) < limit:
        ranking_text = re.sub(r"ลูกชาย|ลูกสาว|บุตรชาย|บุตรสาว", " ", text)
        ranked_fronts = _ranked_words(fronts, ranking_text)
        ranked_backs = _ranked_words(backs, ranking_text)
        for front in ranked_fronts:
            if len(items) >= limit or checked >= 2000:
                break
            if front["word"] in seen_fronts or front["word"] in exclude_front_set:
                continue
            for back in ranked_backs:
                if len(items) >= limit or checked >= 2000:
                    break
                if back["word"] in seen_backs:
                    continue
                if consider(front, back):
                    break

    weekday_map = get_weekday_map()
    weekday_label = (
        weekday_map[resolved_weekday]["name_th"]
        if resolved_weekday in weekday_map
        else None
    )
    gender_hint = intent.get("gender_hint") or "any"

    return {
        "ok": True,
        "mode": meta.get("mode", "fallback"),
        "model": meta.get("model"),
        "fallback_reason": meta.get("fallback_reason"),
        "prompt": text,
        "interpretation_th": intent.get("interpretation_th") or "",
        "applied_filters": {
            "name_type": resolved_name_type,
            "name_type_label_th": COMPOUND_NAME_TYPE_LABELS[resolved_name_type],
            "weekday_id": resolved_weekday,
            "weekday_label_th": weekday_label,
            "strict_galkini": strict,
            "gender_hint": gender_hint,
            "gender_label_th": COMPOUND_GENDER_LABELS.get(gender_hint, gender_hint),
            "exclude_leading_vowel": exclude_vowel,
            "excluded_initials": sorted(initials),
            "limit": limit,
            "exclude_names": exclude_name_list,
            "exclude_fronts": exclude_front_list,
            "candidate_pairs_from_ai": ai_candidates_total,
            "candidate_roots_from_ai": ai_candidates_total,
            "llm_rounds": llm_rounds,
            "topup_fallback_reason": topup_fallback_reason,
            "pairs_checked": checked,
            "pairs_rejected": rejected,
            "galkini_filtered": galkini_filtered,
            "leading_vowel_filtered": leading_vowel_filtered,
            "initial_filtered": initial_filtered,
            "duplicates_removed": duplicates_removed,
            "front_duplicates_removed": front_duplicates_removed,
            "back_duplicates_removed": back_duplicates_removed,
            "excluded_names_removed": excluded_names_removed,
            "excluded_fronts_removed": excluded_fronts_removed,
            "orthography_filtered": orthography_filtered,
            "forbidden_filtered": forbidden_filtered,
            "invalid_roots": invalid_roots,
            "bank_fronts_used": bank_fronts_used,
            "bank_backs_used": bank_backs_used,
            "llm_fronts_used": llm_fronts_used,
            "llm_backs_used": llm_backs_used,
        },
        "items": items,
        "total": len(items),
        "legal_disclaimer": COMPOUND_AI_DISCLAIMER,
    }

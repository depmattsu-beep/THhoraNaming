"""Gemini-powered Mini RAG advisors for the Thai name website.

Feature 1 (Smart Search): Gemini only *understands* a natural-language Thai
sentence and turns it into structured search conditions.  Every name shown to
the user is retrieved and ranked from the real name banks through the existing
``recommender`` / ``galkini`` engines — the LLM never invents names.

Feature 2 (Name Advisor): the rule engine collects grounded facts (name bank,
numerology, taksa/galkini, zodiac, gender) before Gemini writes a 3–4 sentence
Thai analysis strictly from that JSON context.

Both features share the same .env / ``GEMINI_API_KEY`` / ``GEMINI_MODEL`` /
15-second REST client.  If the key is missing, the request times out, or the
API returns an error, deterministic Thai templates/extractors are used so the
website never breaks.
"""

from __future__ import annotations

import json
import logging
import re
import socket
import unicodedata
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote

from app.config import settings
from app.data_loader import (
    get_nicknames,
    get_real_names,
    get_trait_map,
    get_traits,
    get_weekday_map,
    get_zodiac_map,
)
from app.services.galkini import THAI_CONSONANTS, THAI_LEADING_VOWELS, analyse_name
from app.services.name_index import get_name_index
from app.services.numerology import analyse_numerology
from app.services.query_expansion import analyse_query
from app.services.recommender import recommend
from app.services.weekday import normalise_weekday_id, weekday_for_date, weekday_for_id
from app.services.zodiac import parse_birth_date, zodiac_for_date, zodiac_for_id

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
DEFAULT_TIMEOUT = 15.0

GENDERS = ("male", "female", "unisex", "any")
NAME_TYPES = ("all", "real", "nickname")
WEEKDAY_IDS = (
    "sunday",
    "monday",
    "tuesday",
    "wednesday",
    "wednesday_night",
    "thursday",
    "friday",
    "saturday",
)

GENDER_LABELS = {
    "male": "ชาย",
    "female": "หญิง",
    "unisex": "ใช้ได้ทั้งสองเพศ",
    "any": "ไม่จำกัดเพศ",
}
NAME_TYPE_LABELS = {
    "all": "ชื่อจริงและชื่อเล่น",
    "real": "ชื่อจริง",
    "nickname": "ชื่อเล่น",
}

DISCLAIMER = (
    "AI ใช้เพื่อตีความเงื่อนไขการค้นหาเท่านั้น รายชื่อทั้งหมดถูกค้นคืนจากคลังข้อมูลจริงของระบบ "
    "ไม่ได้สร้างขึ้นใหม่ และราศี/หลักทักษาเป็นความเชื่อทางวัฒนธรรม ไม่ใช่การพยากรณ์"
)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class GeminiTimeoutError(RuntimeError):
    """Raised when the Gemini request exceeds the allowed timeout."""


class GeminiRequestError(RuntimeError):
    """Raised for HTTP/network failures while calling Gemini."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GeminiResponseError(RuntimeError):
    """Raised when Gemini replies but the payload cannot be used."""


# ---------------------------------------------------------------------------
# Small normalisation helpers
# ---------------------------------------------------------------------------


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y", "ใช่", "ถูก"}
    return False


def _normalise_gender(value: Any, default: str = "any") -> str:
    if isinstance(value, str):
        key = value.strip().lower()
        mapping = {
            "male": "male",
            "m": "male",
            "man": "male",
            "ชาย": "male",
            "ผู้ชาย": "male",
            "ลูกชาย": "male",
            "female": "female",
            "f": "female",
            "woman": "female",
            "หญิง": "female",
            "ผู้หญิง": "female",
            "ลูกสาว": "female",
            "unisex": "unisex",
            "ทั้งสองเพศ": "unisex",
            "ได้ทั้งสองเพศ": "unisex",
            "ใช้ได้ทั้งสองเพศ": "unisex",
            "any": "any",
            "all": "any",
            "ไม่จำกัด": "any",
            "ไม่จำกัดเพศ": "any",
            "ไม่ระบุ": "any",
            "unknown": "any",
        }
        if key in mapping:
            return mapping[key]
        if key in GENDERS:
            return key
    return default


def _normalise_name_type(value: Any, default: str = "all") -> str:
    if isinstance(value, str):
        key = value.strip().lower()
        mapping = {
            "all": "all",
            "both": "all",
            "any": "all",
            "real": "real",
            "real_name": "real",
            "realname": "real",
            "real name": "real",
            "ชื่อจริง": "real",
            "nickname": "nickname",
            "nicknames": "nickname",
            "nick": "nickname",
            "nick name": "nickname",
            "ชื่อเล่น": "nickname",
        }
        if key in mapping:
            return mapping[key]
        if key in NAME_TYPES:
            return key
    return default


def _normalise_traits(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [part for part in re.split(r"[,/|\s]+", values) if part]
    if not isinstance(values, (list, tuple, set)):
        return []
    trait_map = get_trait_map()
    label_to_id = {meta["label_th"]: trait_id for trait_id, meta in trait_map.items()}
    synonym_to_id: dict[str, str] = {}
    for trait_id, meta in trait_map.items():
        for synonym in meta.get("synonyms", []):
            synonym_to_id.setdefault(synonym, trait_id)
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        key = raw.strip()
        if not key:
            continue
        lowered = key.lower()
        if lowered in trait_map:
            result.append(lowered)
        elif key in label_to_id:
            result.append(label_to_id[key])
        elif key in synonym_to_id:
            result.append(synonym_to_id[key])
        else:
            for label, trait_id in label_to_id.items():
                if label in key:
                    result.append(trait_id)
                    break
    return _unique(result)


def _normalise_initials(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        return []
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        for token in re.split(r"[\s,/&+]+|และ|หรือ|กับ", cleaned):
            if token and all(char in THAI_CONSONANTS for char in token):
                result.extend(token)
    return _unique(result)


def _normalise_weekday(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    key = value.strip()
    if not key or key.lower() in {"null", "none", "n/a", "-", "ไม่ระบุ"}:
        return None
    candidates = [key]
    if key.startswith("วัน"):
        candidates.append(key[3:].strip())
    for candidate in candidates:
        if not candidate:
            continue
        try:
            normalised = normalise_weekday_id(candidate)
        except ValueError:
            normalised = None
        if normalised:
            return normalised
    detected = _detect_weekday(key)
    return detected


# ---------------------------------------------------------------------------
# Pure-Python Gemini REST client (httpx if installed, urllib otherwise)
# ---------------------------------------------------------------------------


def _model_name(model: str | None = None) -> str:
    name = (model or settings.gemini_model or DEFAULT_GEMINI_MODEL).strip()
    if name.startswith("models/"):
        name = name[len("models/") :]
    return name or DEFAULT_GEMINI_MODEL


def _timeout_seconds(timeout: float | None = None) -> float:
    try:
        value = float(timeout if timeout is not None else settings.gemini_timeout)
    except (TypeError, ValueError):
        value = DEFAULT_TIMEOUT
    return value if value > 0 else DEFAULT_TIMEOUT


def _generation_config(
    model: str,
    *,
    schema: dict[str, Any] | None = None,
    temperature: float = 0.1,
    max_output_tokens: int = 1024,
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "temperature": temperature,
        "topP": 0.8,
        "maxOutputTokens": max_output_tokens,
        "responseMimeType": "application/json",
        "responseSchema": schema or _response_schema(),
    }
    if "2.5-flash" in model.lower():
        # Keep latency low so the 15-second timeout is comfortable.
        config["thinkingConfig"] = {"thinkingBudget": 0}
    return config


def _response_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "semantic_query": {
                "type": "STRING",
                "description": "คำหรือวลีความหมายหลักสำหรับใช้ค้นหาชื่อ",
            },
            "traits": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "รายการ id ของ traits ที่ตรงกับสิ่งที่ผู้ใช้ต้องการ",
            },
            "gender": {
                "type": "STRING",
                "enum": list(GENDERS),
                "description": "เพศที่ต้องการ",
            },
            "weekday": {
                "type": "STRING",
                "nullable": True,
                "description": "รหัสวันเกิด หรือ null หากไม่ได้ระบุ",
            },
            "name_type": {
                "type": "STRING",
                "enum": list(NAME_TYPES),
                "description": "ประเภทชื่อที่ต้องการ",
            },
            "exclude_leading_vowel": {
                "type": "BOOLEAN",
                "description": "true เมื่อไม่ต้องการชื่อที่ขึ้นต้นด้วยสระนำหน้า เ แ โ ใ ไ",
            },
            "excluded_initials": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "พยัญชนะต้นที่ไม่อยากให้ชื่อขึ้นต้นด้วย",
            },
            "interpretation_th": {
                "type": "STRING",
                "description": "ประโยคสรุปสั้น ๆ ว่าเข้าใจเงื่อนไขอย่างไร",
            },
        },
        "required": [
            "semantic_query",
            "traits",
            "gender",
            "weekday",
            "name_type",
            "exclude_leading_vowel",
            "excluded_initials",
            "interpretation_th",
        ],
    }


def _system_prompt() -> str:
    trait_lines = "\n".join(
        f'- {item["id"]}: {item["label_th"]} (คำใกล้เคียง: {", ".join(item.get("synonyms", []))})'
        for item in get_traits()
    )
    return f"""คุณเป็นผู้ช่วยตีความเงื่อนไขการค้นหาชื่อไทยสำหรับเว็บไซต์ตั้งชื่อตามโหราศาสตร์ไทย
หน้าที่ของคุณคือแปลงประโยคของผู้ใช้เป็น JSON ตามฟิลด์ที่กำหนดเท่านั้น ห้ามสร้างหรือแนะนำชื่อเอง

ฟิลด์ที่ต้องคืน:
- semantic_query: คำหรือวลีความหมายหลักที่ใช้ค้นชื่อ (ภาษาไทย สั้น กระชับ)
- traits: รายการ id คุณลักษณะจาก 13 traits ด้านล่างที่ตรงกับสิ่งที่ผู้ใช้ต้องการ (ถ้าไม่ระบุให้เป็น [])
- gender: "male" (ชาย) | "female" (หญิง) | "unisex" (ใช้ได้ทั้งสองเพศ) | "any" (ไม่จำกัด/ไม่ระบุ)
- weekday: รหัสวันเกิดหนึ่งใน {", ".join(WEEKDAY_IDS)} หรือ null หากไม่ได้ระบุ ("วันพุธกลางคืน" หรือ "ราหู" = "wednesday_night")
- name_type: "all" | "real" (ชื่อจริง) | "nickname" (ชื่อเล่น)
- exclude_leading_vowel: true เมื่อผู้ใช้ไม่ต้องการชื่อที่ขึ้นต้นด้วยสระนำหน้า (เ แ โ ใ ไ) เช่น "ไม่เอาชื่อขึ้นต้นด้วยสระ", "ไม่เอาสระนำหน้า" มิฉะนั้น false
- excluded_initials: รายการพยัญชนะไทยเดี่ยว ๆ ที่ผู้ใช้ไม่อยากให้ชื่อขึ้นต้นด้วย เช่น ["ก"] (ถ้าไม่มีให้ [])
- interpretation_th: ประโยคสรุปสั้น ๆ 1 ประโยคว่าคุณเข้าใจเงื่อนไขของผู้ใช้อย่างไร

13 traits (ใช้ id เท่านั้น):
{trait_lines}

กฎเพิ่มเติม:
- ตีความประโยคและคำพ้องความหมายอย่างใจกว้าง แต่ห้ามเดาสิ่งที่ผู้ใช้ไม่ได้กล่าวถึง
- ถ้าผู้ใช้พูดถึง "สระนำหน้า" หรือ "ขึ้นต้นด้วยสระ" ให้ตั้ง exclude_leading_vowel = true และไม่ต้องใส่ตัวอักษรใด ๆ ของคำว่า "สระ" ใน excluded_initials
- ถ้าไม่ระบุเพศให้ gender = "any"; ถ้าไม่ระบุประเภทชื่อให้ name_type = "all"
- ตอบเป็น JSON object ตาม schema เท่านั้น"""


def _user_prompt(query: str, hints: dict[str, Any] | None = None) -> str:
    lines = [f"ประโยคของผู้ใช้: {query}"]
    if hints:
        hint_bits = []
        if hints.get("gender"):
            hint_bits.append(f"gender={hints['gender']}")
        if hints.get("weekday_id"):
            hint_bits.append(f"weekday={hints['weekday_id']}")
        if hints.get("name_type"):
            hint_bits.append(f"name_type={hints['name_type']}")
        if hint_bits:
            lines.append("ตัวกรองที่ผู้ใช้เลือกจากหน้าเว็บ (ให้ใช้ค่านี้เมื่อไม่ได้ระบุในประโยค): " + ", ".join(hint_bits))
    lines.append("คืนค่าเป็น JSON ตาม schema เท่านั้น")
    return "\n".join(lines)


def _build_request_body(query: str, model: str, hints: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "systemInstruction": {"parts": [{"text": _system_prompt()}]},
        "contents": [{"role": "user", "parts": [{"text": _user_prompt(query, hints)}]}],
        "generationConfig": _generation_config(model),
    }


def _post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    """POST JSON with httpx when available; otherwise use urllib.request."""
    try:
        import httpx  # type: ignore

        try:
            with httpx.Client(timeout=httpx.Timeout(timeout)) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise GeminiTimeoutError("Gemini request timed out") from exc
        except httpx.RequestError as exc:
            raise GeminiRequestError(f"Gemini network error: {exc}") from exc
        if response.status_code >= 400:
            raise GeminiRequestError(
                f"Gemini HTTP {response.status_code}: {response.text[:400]}",
                status=response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise GeminiResponseError("Gemini returned a non-JSON HTTP body") from exc
    except ImportError:
        pass

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:  # pragma: no cover - best effort
            pass
        raise GeminiRequestError(f"Gemini HTTP {exc.code}: {detail}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise GeminiTimeoutError("Gemini request timed out") from exc
        raise GeminiRequestError(f"Gemini network error: {exc.reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise GeminiTimeoutError("Gemini request timed out") from exc
    except OSError as exc:
        raise GeminiRequestError(f"Gemini network error: {exc}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise GeminiResponseError("Gemini returned a non-JSON HTTP body") from exc


def _extract_gemini_text(data: dict[str, Any]) -> str:
    if isinstance(data, dict) and data.get("error"):
        error = data["error"]
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise GeminiRequestError(f"Gemini error payload: {message}")
    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        raise GeminiResponseError(f"Gemini returned no candidates: {feedback}")
    candidate = candidates[0] or {}
    content = candidate.get("content") or {}
    parts = content.get("parts") or []
    texts = [part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text")]
    text = "".join(texts).strip()
    if not text:
        raise GeminiResponseError("Gemini returned an empty candidate")
    return text


def _parse_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise GeminiResponseError("Gemini output is not a JSON object")
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except ValueError as exc:
            raise GeminiResponseError("Gemini output is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise GeminiResponseError("Gemini output must be a JSON object")
    return parsed


def _generate_json(
    system_prompt: str,
    user_text: str,
    schema: dict[str, Any],
    *,
    api_key: str,
    model: str,
    timeout: float | None = None,
    temperature: float = 0.1,
    max_output_tokens: int = 1024,
) -> dict[str, Any]:
    """Shared Gemini ``generateContent`` helper returning parsed JSON.

    Used by both Smart Search (feature 1) and Name Advisor (feature 2) so that
    the .env / API key / model / timeout / REST handling stays in one place.
    """
    key = (api_key or "").strip()
    if not key:
        raise GeminiRequestError("missing GEMINI_API_KEY")
    model_name = _model_name(model)
    base = (settings.gemini_api_base or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{quote(model_name, safe='')}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "x-goog-api-key": key,
    }
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": _generation_config(
            model_name,
            schema=schema,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        ),
    }
    data = _post_json(url, headers, payload, _timeout_seconds(timeout))
    text = _extract_gemini_text(data)
    return _parse_json_object(text)


def call_gemini(
    query: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call Gemini ``generateContent`` and return the parsed JSON object."""
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    if not key:
        raise GeminiRequestError("missing GEMINI_API_KEY")
    model_name = _model_name(model)
    return _generate_json(
        _system_prompt(),
        _user_prompt(query, hints),
        _response_schema(),
        api_key=key,
        model=model_name,
        timeout=timeout,
        temperature=0.1,
        max_output_tokens=1024,
    )


# ---------------------------------------------------------------------------
# Rule-based Thai fallback extractor
# ---------------------------------------------------------------------------

_WEEKDAY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "wednesday_night",
        re.compile(r"พุธ\s*กลางคืน|ราหู|wednesday[\s_-]*night", re.IGNORECASE),
    ),
    ("sunday", re.compile(r"วันอาทิตย์|อาทิตย์|\bsunday\b", re.IGNORECASE)),
    ("monday", re.compile(r"วันจันทร์|จันทร์|\bmonday\b", re.IGNORECASE)),
    ("tuesday", re.compile(r"วันอังคาร|อังคาร|\btuesday\b", re.IGNORECASE)),
    ("wednesday", re.compile(r"วันพุธ|พุธ(?!\s*กลางคืน)|\bwednesday\b", re.IGNORECASE)),
    ("thursday", re.compile(r"วันพฤหัสบดี|วันพฤหัส(?!บดี)|พฤหัสบดี|พฤหัส|\bthursday\b", re.IGNORECASE)),
    ("friday", re.compile(r"วันศุกร์|ศุกร์|\bfriday\b", re.IGNORECASE)),
    ("saturday", re.compile(r"วันเสาร์|เสาร์|\bsaturday\b", re.IGNORECASE)),
]
_WEEKDAY_TEXT_RE = re.compile(
    r"วันพุธ\s*กลางคืน|พุธ\s*กลางคืน|ราหู|วันอาทิตย์|วันจันทร์|วันอังคาร|วันพุธ|วันพฤหัสบดี|วันพฤหัส(?!บดี)|วันศุกร์|วันเสาร์|"
    r"อาทิตย์|จันทร์|อังคาร|พฤหัสบดี|พฤหัส|พุธ|ศุกร์|เสาร์",
    re.IGNORECASE,
)

_UNISEX_RE = re.compile(r"ทั้ง\s*สอง\s*เพศ|ได้\s*ทั้ง\s*สอง\s*เพศ|ใช้ได้\s*ทั้ง\s*สอง\s*เพศ|\bunisex\b", re.IGNORECASE)
_ANY_GENDER_RE = re.compile(r"ไม่\s*จำกัด\s*เพศ|ไม่ระบุเพศ|\bany\s*gender\b|\bany\b", re.IGNORECASE)
_FEMALE_RE = re.compile(r"ผู้หญิง|ลูกสาว|เพศหญิง|หญิง|\bfemale\b|\bgirl\b", re.IGNORECASE)
_MALE_RE = re.compile(r"ผู้ชาย|ลูกชาย|เพศชาย|หนุ่ม|ชาย|\bmale\b|\bboy\b", re.IGNORECASE)
_GENDER_TEXT_RE = re.compile(
    r"ไม่\s*จำกัด\s*เพศ|ทั้ง\s*สอง\s*เพศ|ได้\s*ทั้ง\s*สอง\s*เพศ|ใช้ได้\s*ทั้ง\s*สอง\s*เพศ|ผู้หญิง|ผู้ชาย|ลูกสาว|ลูกชาย|"
    r"เพศหญิง|เพศชาย|หนุ่ม|สาว|หญิง|ชาย|\bunisex\b|\bfemale\b|\bmale\b",
    re.IGNORECASE,
)

_REAL_TYPE_RE = re.compile(r"ชื่อจริง|\breal[\s_-]*names?\b", re.IGNORECASE)
_NICK_TYPE_RE = re.compile(r"ชื่อเล่น|\bnick\s*names?\b|\bnicknames?\b", re.IGNORECASE)

_LEADING_VOWEL_RE = re.compile(
    r"(?:ไม่(?:เอา|ต้องการ|อยากได้|ใช้|ให้)?|ไม่อยาก(?:ได้)?|ห้าม(?:ใช้|เอา|ให้)?|เลี่ยง|ไม่ต้อง(?:การ)?|ปราศจาก)\s*"
    r"(?:(?:ชื่อ|คำ|ลูก|คน)(?:ที่)?\s*)?"
    r"(?:"
    r"(?:ขึ้นต้น|เริ่มต้น|เริ่ม|นำหน้า)(?:ด้วย)?\s*(?:เสียง\s*)?สระ(?:\s*นำหน้า)?"
    r"|สระ\s*นำหน้า(?:\s*(?:ด้วย|ขึ้นต้น|เริ่ม))?"
    r")"
)
_EXPLICIT_LEADING_VOWEL_RE = re.compile(
    r"(?:ไม่(?:เอา|ต้องการ|อยากได้|ใช้)?|ไม่อยาก(?:ได้)?|ห้าม(?:ใช้|เอา)?|เลี่ยง)\s*"
    r"(?:(?:ชื่อ|คำ|ลูก|คน)(?:ที่)?\s*)?"
    r"(?:ขึ้นต้น|เริ่มต้น|เริ่ม|นำหน้า)(?:ด้วย)?\s*[เแโใไ](?:\s*(?:และ|หรือ|,)?\s*[เแโใไ])*"
)
_LEADING_VOWEL_EN_RE = re.compile(
    r"(?:no|without|exclude|not|avoid)\s+(?:names?\s+)?(?:starting\s+with\s+|beginning\s+with\s+)?(?:a\s+)?leading\s+vowels?",
    re.IGNORECASE,
)

_INITIAL_TRIGGER_RE = re.compile(
    r"(?:ขึ้นต้น|เริ่มต้น|เริ่ม|นำหน้า)\s*(?:ด้วย\s*)?(?:ตัวอักษร|อักษร|พยัญชนะ|ตัว)?\s*",
    re.IGNORECASE,
)
_INITIAL_NEG_TRIGGER_RE = re.compile(
    r"(?:ไม่เอา|ไม่อยากได้|ไม่ต้องการ|ห้าม|เลี่ยง|ไม่ใช้)\s*(?:ชื่อ(?:ที่)?\s*)?(?:ตัวอักษร|อักษร|พยัญชนะ|ตัว)\s*",
    re.IGNORECASE,
)
_SKIP_AFTER_INITIAL = ("สระ", "เสียง", "อักษรนำ", "วรรณยุกต์", "ตัวสะกด", "vowel", "vowels")

_INITIAL_CONNECTORS = ("และ", "หรือ", "กับ", "ทั้ง")
_FILLER_LEADING_RE = re.compile(
    r"^(?:อยากได้|อยาก|ต้องการ|ขอ|ช่วย|หา|ค้นหา|แนะนำ|เอา|แบบ|ที่เป็น|ที่มี|ชื่อที่|ชื่อ|ลูก|คน|ที่|ดู)\s*"
)
_FILLER_TRAILING_RE = re.compile(r"\s*(?:คะ|ครับ|ค่ะ|นะ|หน่อย|ที|ให้|ด้วย|ไหม|มั้ย|จ้า|แต่|และ|หรือ|กับ|ที่)$")


def _detect_weekday(text: str) -> str | None:
    for weekday_id, pattern in _WEEKDAY_PATTERNS:
        if pattern.search(text):
            return weekday_id
    return None


def _detect_gender(text: str) -> str:
    if _UNISEX_RE.search(text):
        return "unisex"
    if _ANY_GENDER_RE.search(text):
        return "any"
    if _FEMALE_RE.search(text):
        return "female"
    if _MALE_RE.search(text):
        return "male"
    return "any"


def _detect_name_type(text: str) -> str:
    has_real = bool(_REAL_TYPE_RE.search(text))
    has_nick = bool(_NICK_TYPE_RE.search(text))
    if has_real and has_nick:
        return "all"
    if has_nick:
        return "nickname"
    if has_real:
        return "real"
    return "all"


def _detect_exclude_leading_vowel(text: str) -> bool:
    if _LEADING_VOWEL_RE.search(text):
        return True
    if _EXPLICIT_LEADING_VOWEL_RE.search(text):
        return True
    if _LEADING_VOWEL_EN_RE.search(text):
        return True
    return False


def _scan_initials(remainder: str) -> tuple[list[str], int]:
    """Read leading Thai consonants (with connectors) from ``remainder``.

    Returns ``(consonants, consumed_characters)``.  Scanning stops at the first
    non-consonant word so normal sentence text is never swallowed.
    """
    stripped = remainder.lstrip()
    offset = len(remainder) - len(stripped)
    lowered = stripped.lower()
    if lowered.startswith(_SKIP_AFTER_INITIAL):
        return [], 0
    initials: list[str] = []
    consumed = 0
    # Work token-by-token so a following clause such as
    # "ก ข ปลอดอักษรกาลกิณี" stops at "ปลอด" instead of swallowing its
    # leading consonants (ป ล อ ด) as additional initials.
    for match in re.finditer(r"[^\s,،/&+]+", stripped):
        core = match.group().strip(".,;:!?()[]{}'\"")
        if not core:
            consumed = match.end()
            continue
        if core in _INITIAL_CONNECTORS:
            consumed = match.end()
            continue
        if len(core) <= 3 and all(char in THAI_CONSONANTS for char in core):
            initials.extend(core)
            consumed = match.end()
            continue
        break
    if not initials:
        return [], 0
    return initials, offset + consumed


def _find_excluded_initials(text: str) -> tuple[list[str], list[tuple[int, int]]]:
    initials: list[str] = []
    spans: list[tuple[int, int]] = []
    for regex in (_INITIAL_TRIGGER_RE, _INITIAL_NEG_TRIGGER_RE):
        for match in regex.finditer(text):
            remainder = text[match.end() :]
            # "ขึ้นต้นด้วย..." may end right here; skip when it is about vowels.
            found, consumed = _scan_initials(remainder)
            if found:
                initials.extend(found)
                spans.append((match.start(), match.end() + consumed))
    # Remove overlapping spans, keeping the widest ones first.
    spans.sort(key=lambda span: (span[0], -(span[1] - span[0])))
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start < merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
            continue
        merged.append((start, end))
    return _unique(initials), merged


def _detect_traits(text: str) -> list[str]:
    trait_map = get_trait_map()
    matched: list[str] = []
    for trait_id, meta in trait_map.items():
        label = meta.get("label_th", "")
        synonyms = meta.get("synonyms", [])
        if (label and label in text) or any(syn and syn in text for syn in synonyms):
            matched.append(trait_id)
    if matched:
        return _unique(matched)
    expansion = analyse_query(text)
    return _unique([trait for trait in expansion.get("traits", []) if trait in trait_map])


def _strip_spans(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return text
    pieces: list[str] = []
    cursor = 0
    for start, end in sorted(spans):
        if start > cursor:
            pieces.append(text[cursor:start])
        cursor = max(cursor, end)
    if cursor < len(text):
        pieces.append(text[cursor:])
    return " ".join(pieces)


def _semantic_query_from_text(text: str, intent: dict[str, Any]) -> str:
    spans: list[tuple[int, int]] = []
    for regex in (_LEADING_VOWEL_RE, _EXPLICIT_LEADING_VOWEL_RE, _LEADING_VOWEL_EN_RE):
        spans.extend((match.start(), match.end()) for match in regex.finditer(text))
    _, initial_spans = _find_excluded_initials(text)
    spans.extend(initial_spans)
    cleaned = _strip_spans(text, spans)

    for regex in (_WEEKDAY_TEXT_RE, _GENDER_TEXT_RE, _REAL_TYPE_RE, _NICK_TYPE_RE):
        cleaned = regex.sub(" ", cleaned)
    cleaned = re.sub(
        r"(?:ไม่เอา|ไม่อยากได้|ไม่ต้องการ|ห้าม|เลี่ยง|ไม่ใช้)\s*(?:ชื่อ(?:ที่)?|คำ(?:ที่)?)?\s*(?:ขึ้นต้น|เริ่มต้น|เริ่ม|นำหน้า)?(?:ด้วย)?\s*",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"(?:^|\s)เกิด(?=\s|$)", " ", cleaned)
    cleaned = re.sub(
        r"(ลูกชาย|ลูกสาว|ผู้ชาย|ผู้หญิง|ชาย|หญิง|คน|ชื่อ)เกิด(?=\s|$)", r"\1 ", cleaned
    )
    cleaned = re.sub(r"[\-–—,;:!?()\[\]{}“”\"'|/]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    while True:
        updated = _FILLER_LEADING_RE.sub("", cleaned).strip()
        updated = _FILLER_TRAILING_RE.sub("", updated).strip()
        updated = re.sub(r"^(?:และ|หรือ|แต่|กับ)\s*|\s*(?:และ|หรือ|แต่|กับ)$", "", updated).strip()
        if updated == cleaned:
            break
        cleaned = updated
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned or len(cleaned) < 2:
        trait_map = get_trait_map()
        labels = [trait_map[trait]["label_th"] for trait in intent.get("traits", []) if trait in trait_map]
        cleaned = " ".join(labels)
    return cleaned[:200]


def build_interpretation_th(intent: dict[str, Any]) -> str:
    name_type = intent.get("name_type", "all")
    gender = intent.get("gender", "any")
    weekday_id = intent.get("weekday")
    trait_map = get_trait_map()
    weekday_map = get_weekday_map()

    parts: list[str] = [NAME_TYPE_LABELS.get(name_type, "ชื่อ")]
    if gender == "male":
        parts.append("สำหรับผู้ชาย")
    elif gender == "female":
        parts.append("สำหรับผู้หญิง")
    elif gender == "unisex":
        parts.append("สำหรับชื่อที่ใช้ได้ทั้งสองเพศ")

    if weekday_id and weekday_id in weekday_map:
        parts.append(f"เกิด{weekday_map[weekday_id]['name_th']}")

    labels = [trait_map[trait]["label_th"] for trait in intent.get("traits", []) if trait in trait_map]
    if labels:
        if len(labels) == 1:
            trait_text = labels[0]
        elif len(labels) == 2:
            trait_text = f"{labels[0]}และ{labels[1]}"
        else:
            trait_text = f"{', '.join(labels[:-1])} และ{labels[-1]}"
        parts.append(f"ที่มีลักษณะ{trait_text}")
    elif intent.get("semantic_query"):
        parts.append(f"ที่สื่อความหมายว่า “{intent['semantic_query']}”")

    exclusions: list[str] = []
    if intent.get("exclude_leading_vowel"):
        exclusions.append("ไม่ให้ชื่อขึ้นต้นด้วยสระ (เ แ โ ใ ไ)")
    initials = intent.get("excluded_initials") or []
    if initials:
        exclusions.append("ไม่ให้ชื่อขึ้นต้นด้วย " + " ".join(initials))

    sentence = "เข้าใจว่าต้องการ" + " ".join(parts)
    if exclusions:
        sentence += " และ" + " และ".join(exclusions)
    sentence = re.sub(r"\s+", " ", sentence).strip()
    if len(sentence) > 320:
        sentence = sentence[:317].rstrip() + "…"
    return sentence


def _empty_intent() -> dict[str, Any]:
    return {
        "semantic_query": "",
        "traits": [],
        "gender": "any",
        "weekday": None,
        "name_type": "all",
        "exclude_leading_vowel": False,
        "excluded_initials": [],
        "interpretation_th": "",
    }


def _strip_exclusion_phrases(text: str) -> str:
    """Remove exclusion clauses so words like "นำหน้า" do not look like traits."""
    spans: list[tuple[int, int]] = []
    for regex in (_LEADING_VOWEL_RE, _EXPLICIT_LEADING_VOWEL_RE, _LEADING_VOWEL_EN_RE):
        spans.extend((match.start(), match.end()) for match in regex.finditer(text))
    _, initial_spans = _find_excluded_initials(text)
    spans.extend(initial_spans)
    return _strip_spans(text, spans)


def rule_based_intent(query: str) -> dict[str, Any]:
    """Deterministic Thai extractor used whenever Gemini is unavailable."""
    text = (query or "").strip()
    intent = _empty_intent()
    trait_text = _strip_exclusion_phrases(text)
    intent["traits"] = _detect_traits(trait_text)
    intent["gender"] = _detect_gender(text)
    intent["weekday"] = _detect_weekday(text)
    intent["name_type"] = _detect_name_type(text)
    intent["exclude_leading_vowel"] = _detect_exclude_leading_vowel(text)
    initials, _ = _find_excluded_initials(text)
    intent["excluded_initials"] = initials
    intent["semantic_query"] = _semantic_query_from_text(text, intent)
    intent["interpretation_th"] = build_interpretation_th(intent)
    return intent


_LLM_FIELDS = {
    "semantic_query",
    "traits",
    "gender",
    "weekday",
    "name_type",
    "exclude_leading_vowel",
    "excluded_initials",
    "interpretation_th",
}


def _normalise_llm_intent(raw: dict[str, Any], query: str) -> dict[str, Any]:
    if not isinstance(raw, dict) or not (_LLM_FIELDS & set(raw.keys())):
        raise GeminiResponseError("Gemini response did not contain the expected fields")
    fallback = rule_based_intent(query)
    intent = _empty_intent()

    semantic = raw.get("semantic_query")
    raw_semantic = semantic.strip()[:200] if isinstance(semantic, str) and semantic.strip() else ""
    raw_traits = _normalise_traits(raw.get("traits"))
    if not raw_semantic and not raw_traits:
        raise GeminiResponseError("Gemini returned an empty semantic query and no traits")

    intent["semantic_query"] = raw_semantic or fallback["semantic_query"]
    intent["traits"] = raw_traits
    intent["gender"] = _normalise_gender(raw.get("gender"), default="any")
    intent["weekday"] = _normalise_weekday(raw.get("weekday"))
    intent["name_type"] = _normalise_name_type(raw.get("name_type"), default="all")
    intent["exclude_leading_vowel"] = _coerce_bool(raw.get("exclude_leading_vowel"))
    intent["excluded_initials"] = _normalise_initials(raw.get("excluded_initials"))

    interpretation = raw.get("interpretation_th")
    if isinstance(interpretation, str) and interpretation.strip():
        intent["interpretation_th"] = re.sub(r"\s+", " ", interpretation.strip())[:320]
    else:
        intent["interpretation_th"] = build_interpretation_th(intent)

    if not intent["semantic_query"] and not intent["traits"]:
        raise GeminiResponseError("Gemini returned an empty semantic query and no traits")
    return intent


# ---------------------------------------------------------------------------
# Public intent extraction
# ---------------------------------------------------------------------------


def extract_intent(
    query: str,
    *,
    hints: dict[str, Any] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Extract structured intent from ``query``.

    Returns ``(intent, meta)`` where ``meta["mode"]`` is ``"llm"`` when Gemini
    answered successfully and ``"fallback"`` when the rule-based extractor was
    used.  This function never raises for LLM/network problems.
    """
    text = (query or "").strip()
    model_name = _model_name(model)
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()

    if not key:
        intent = rule_based_intent(text)
        return intent, {
            "mode": "fallback",
            "model": "rule-based",
            "fallback_reason": "missing_api_key",
            "requested_model": model_name,
        }

    try:
        raw = call_gemini(text, api_key=key, model=model_name, timeout=timeout, hints=hints)
        intent = _normalise_llm_intent(raw, text)
        return intent, {
            "mode": "llm",
            "model": model_name,
            "fallback_reason": None,
            "requested_model": model_name,
        }
    except GeminiTimeoutError as exc:
        reason = "timeout"
        logger.warning("Gemini intent extraction timed out; using rule-based fallback: %s", exc)
    except GeminiRequestError as exc:
        reason = "api_error" if exc.status else "network_error"
        logger.warning("Gemini intent extraction failed (%s); using rule-based fallback", exc)
    except GeminiResponseError as exc:
        reason = "invalid_response"
        logger.warning("Gemini returned an unusable response; using rule-based fallback: %s", exc)
    except Exception as exc:  # pragma: no cover - defensive: never break the page
        reason = "unexpected_error"
        logger.exception("Unexpected Gemini error; using rule-based fallback: %s", exc)

    intent = rule_based_intent(text)
    return intent, {
        "mode": "fallback",
        "model": "rule-based",
        "fallback_reason": reason,
        "requested_model": model_name,
    }


# ---------------------------------------------------------------------------
# Grounded retrieval through the existing recommender / galkini engines
# ---------------------------------------------------------------------------


def _first_consonant(name: str) -> str:
    for char in name:
        if char in THAI_CONSONANTS:
            return char
    return name[0] if name else ""


def _name_filter_reason(
    name: str,
    *,
    exclude_leading_vowel: bool,
    excluded_initials: set[str],
) -> str | None:
    stripped = (name or "").strip()
    if not stripped:
        return "empty"
    if exclude_leading_vowel and stripped[0] in THAI_LEADING_VOWELS:
        return "leading_vowel"
    if excluded_initials:
        if stripped[0] in excluded_initials or _first_consonant(stripped) in excluded_initials:
            return "initial"
    return None


def _collect_bank(
    *,
    kind: str,
    gender: str,
    retrieval_query: str,
    weekday_id: str | None,
    birth_date: str | None,
    birth_time: str | None,
    zodiac_id: str | None,
    filter_galkini: bool,
    strict_galkini: bool,
    include_numerology: bool,
    limit: int,
    offset: int,
    exclude_leading_vowel: bool,
    excluded_initials: set[str],
) -> dict[str, Any]:
    index = get_name_index()
    page_size = max(1, min(int(settings.max_limit), 50))
    needed = offset + limit
    collected: list[dict[str, Any]] = []
    scanned = 0
    filtered = {"leading_vowel": 0, "initial": 0}
    total_available: int | None = None
    first_page: dict[str, Any] | None = None
    cursor = 0
    max_scan = 400

    while True:
        page = recommend(
            index,
            mode="meaning",
            gender=gender,
            query=retrieval_query,
            birth_date=birth_date,
            birth_time=birth_time,
            zodiac_id=zodiac_id,
            weekday_id=weekday_id,
            limit=page_size,
            offset=cursor,
            include_real_names=kind == "real",
            include_nicknames=kind == "nick",
            filter_galkini=filter_galkini,
            strict_galkini=strict_galkini,
            include_numerology=include_numerology,
        )
        if first_page is None:
            first_page = page
            total_available = int(page["counts"]["real_names" if kind == "real" else "nicknames"])
        items = page["real_names"] if kind == "real" else page["nicknames"]
        for item in items:
            scanned += 1
            reason = _name_filter_reason(
                item.get("name", ""),
                exclude_leading_vowel=exclude_leading_vowel,
                excluded_initials=excluded_initials,
            )
            if reason == "leading_vowel":
                filtered["leading_vowel"] += 1
            elif reason == "initial":
                filtered["initial"] += 1
            elif reason is None:
                collected.append(item)
        cursor += page_size
        if not items or cursor >= (total_available or 0) or len(collected) >= needed or scanned >= max_scan:
            break

    return {
        "items": collected[offset : offset + limit],
        "matched": len(collected),
        "scanned": scanned,
        "total_available": total_available or 0,
        "filtered": filtered,
        "first_page": first_page,
    }


def smart_search(
    query: str,
    *,
    gender: str | None = None,
    name_type: str | None = None,
    weekday_id: str | None = None,
    birth_date: str | None = None,
    birth_time: str | None = None,
    zodiac_id: str | None = None,
    limit: int = 24,
    offset: int = 0,
    filter_galkini: bool = True,
    strict_galkini: bool = False,
    include_numerology: bool = True,
    exclude_leading_vowel: bool | None = None,
    excluded_initials: list[str] | None = None,
    traits: list[str] | None = None,
    semantic_query: str | None = None,
) -> dict[str, Any]:
    """Run the full Smart Search pipeline: intent -> grounded retrieval."""
    raw_query = (query or "").strip()
    if not raw_query:
        raise ValueError("กรุณาพิมพ์ประโยคที่ต้องการค้นหา")
    if len(raw_query) > 1000:
        raw_query = raw_query[:1000]
    limit = max(1, min(int(limit), int(settings.max_limit)))
    offset = max(0, int(offset))

    explicit_weekday: str | None = None
    if weekday_id:
        explicit_weekday = normalise_weekday_id(weekday_id)
    if explicit_weekday is None and weekday_id:
        explicit_weekday = _normalise_weekday(weekday_id)
        if explicit_weekday is None:
            raise ValueError(f"ไม่รู้จักวันในสัปดาห์: {weekday_id}")

    hints: dict[str, Any] = {}
    if gender:
        hints["gender"] = _normalise_gender(gender)
    if name_type:
        hints["name_type"] = _normalise_name_type(name_type)
    if explicit_weekday:
        hints["weekday_id"] = explicit_weekday

    intent, extraction = extract_intent(raw_query, hints=hints or None)

    # Explicit parameters from the web filters override the LLM interpretation.
    if gender:
        intent["gender"] = _normalise_gender(gender, default=intent["gender"])
    if name_type:
        intent["name_type"] = _normalise_name_type(name_type, default=intent["name_type"])
    if traits is not None:
        intent["traits"] = _normalise_traits(traits)
    if semantic_query is not None and semantic_query.strip():
        intent["semantic_query"] = semantic_query.strip()[:200]
    if exclude_leading_vowel is not None:
        intent["exclude_leading_vowel"] = bool(exclude_leading_vowel)
    if excluded_initials is not None:
        intent["excluded_initials"] = _normalise_initials(excluded_initials)
    if explicit_weekday:
        intent["weekday"] = explicit_weekday
    if birth_date:
        # A concrete birth date determines the weekday (and possibly zodiac).
        try:
            derived = weekday_for_date(parse_birth_date(birth_date), birth_time)
            intent["weekday"] = derived["id"]
        except ValueError:
            raise

    intent["traits"] = _normalise_traits(intent.get("traits"))
    intent["excluded_initials"] = _normalise_initials(intent.get("excluded_initials"))
    # Rebuild the summary so it always reflects the final (merged) conditions.
    intent["interpretation_th"] = build_interpretation_th(intent)

    trait_map = get_trait_map()
    weekday_map = get_weekday_map()
    trait_labels = [trait_map[trait]["label_th"] for trait in intent["traits"] if trait in trait_map]
    semantic = (intent.get("semantic_query") or "").strip()
    extra_labels = [label for label in trait_labels if label not in semantic]
    retrieval_query = " ".join(part for part in [semantic, *extra_labels] if part).strip() or raw_query

    effective_name_type = intent["name_type"]
    want_real = effective_name_type in {"all", "real"}
    want_nick = effective_name_type in {"all", "nickname"}
    exclude_vowel = bool(intent.get("exclude_leading_vowel"))
    excluded_list = list(intent.get("excluded_initials") or [])
    excluded_set = set(excluded_list)

    # When a concrete birth date is supplied it should define the weekday in
    # the recommender instead of a weekday word parsed from the sentence.
    weekday_for_recommend = None if birth_date else intent.get("weekday")

    common = dict(
        retrieval_query=retrieval_query,
        weekday_id=weekday_for_recommend,
        birth_date=birth_date,
        birth_time=birth_time,
        zodiac_id=zodiac_id,
        filter_galkini=filter_galkini,
        strict_galkini=strict_galkini,
        include_numerology=include_numerology,
        limit=limit,
        offset=offset,
        exclude_leading_vowel=exclude_vowel,
        excluded_initials=excluded_set,
    )

    real_result: dict[str, Any] | None = None
    nick_result: dict[str, Any] | None = None
    if want_real:
        real_result = _collect_bank(kind="real", gender=intent["gender"], **common)
    if want_nick:
        nick_result = _collect_bank(kind="nick", gender=intent["gender"], **common)

    first_page = None
    for result in (real_result, nick_result):
        if result and result.get("first_page"):
            first_page = result["first_page"]
            break
    if first_page is None:  # pragma: no cover - one of the banks is always enabled
        first_page = recommend(
            get_name_index(),
            mode="meaning",
            gender=intent["gender"],
            query=retrieval_query,
            birth_date=birth_date,
            birth_time=birth_time,
            zodiac_id=zodiac_id,
            weekday_id=weekday_for_recommend,
            limit=limit,
            offset=offset,
            include_real_names=want_real,
            include_nicknames=want_nick,
            filter_galkini=filter_galkini,
            strict_galkini=strict_galkini,
            include_numerology=include_numerology,
        )

    profile = first_page.get("profile") or {}
    profile_weekday = profile.get("weekday")
    if profile_weekday and not intent.get("weekday"):
        intent["weekday"] = profile_weekday.get("id")
        intent["interpretation_th"] = build_interpretation_th(intent)

    real_names = real_result["items"] if real_result else []
    nicknames = nick_result["items"] if nick_result else []
    warnings: list[str] = []
    for warning in (first_page.get("meta") or {}).get("warnings", []):
        if warning not in warnings:
            warnings.append(warning)
    if exclude_vowel or excluded_set:
        warnings.append("กรองชื่อที่ขึ้นต้นด้วยสระนำหน้า/พยัญชนะที่ระบุออกแล้ว")

    intent_public = {
        **intent,
        "traits_th": [
            {"id": trait, "label_th": trait_map[trait]["label_th"]}
            for trait in intent["traits"]
            if trait in trait_map
        ],
        "gender_label_th": GENDER_LABELS.get(intent["gender"], intent["gender"]),
        "name_type_label_th": NAME_TYPE_LABELS.get(intent["name_type"], intent["name_type"]),
        "weekday_label_th": (
            weekday_map[intent["weekday"]]["name_th"]
            if intent.get("weekday") in weekday_map
            else None
        ),
    }

    real_stats = real_result or {"matched": 0, "scanned": 0, "total_available": 0, "filtered": {"leading_vowel": 0, "initial": 0}}
    nick_stats = nick_result or {"matched": 0, "scanned": 0, "total_available": 0, "filtered": {"leading_vowel": 0, "initial": 0}}

    return {
        "engine": "ai",
        "mode": extraction["mode"],
        "model": extraction["model"],
        "fallback_reason": extraction.get("fallback_reason"),
        "requested_model": extraction.get("requested_model"),
        "input_query": raw_query,
        "intent": intent_public,
        "interpretation_th": clean_thai_text(intent["interpretation_th"]),
        "profile": profile,
        "query": first_page.get("query"),
        "weights": first_page.get("weights"),
        "retrieval": {
            "query": retrieval_query,
            "filter_galkini": filter_galkini,
            "strict_galkini": strict_galkini,
            "exclude_leading_vowel": exclude_vowel,
            "excluded_initials": excluded_list,
            "leading_vowel_chars": sorted(THAI_LEADING_VOWELS),
            "filters": {
                "leading_vowel_filtered": real_stats["filtered"]["leading_vowel"] + nick_stats["filtered"]["leading_vowel"],
                "initial_filtered": real_stats["filtered"]["initial"] + nick_stats["filtered"]["initial"],
            },
        },
        "real_names": real_names,
        "nicknames": nicknames,
        "counts": {
            "real_names": len(real_names),
            "nicknames": len(nicknames),
            "real_names_matched": real_stats["matched"],
            "nicknames_matched": nick_stats["matched"],
            "total_candidates": real_stats["total_available"] + nick_stats["total_available"],
            "leading_vowel_filtered": real_stats["filtered"]["leading_vowel"] + nick_stats["filtered"]["leading_vowel"],
            "initial_filtered": real_stats["filtered"]["initial"] + nick_stats["filtered"]["initial"],
        },
        "meta": {
            "embedding_provider": (first_page.get("meta") or {}).get("embedding_provider"),
            "embedding_model": (first_page.get("meta") or {}).get("embedding_model"),
            "filter_galkini": filter_galkini,
            "strict_galkini": strict_galkini,
            "offset": offset,
            "limit": limit,
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
            "llm": {
                "mode": extraction["mode"],
                "model": extraction["model"],
                "fallback_reason": extraction.get("fallback_reason"),
            },
        },
    }


def advisor_status() -> dict[str, Any]:
    """Lightweight status for docs / diagnostics (never exposes the API key)."""
    return {
        "provider": "gemini",
        "model": settings.gemini_model or DEFAULT_GEMINI_MODEL,
        "api_key_configured": bool((settings.gemini_api_key or "").strip()),
        "timeout_seconds": _timeout_seconds(),
        "fallback": "rule-based Thai extractor + query_expansion",
    }


# ---------------------------------------------------------------------------
# Compound Name Generator: free-form prompt -> large Pali/Sanskrit root bank
# ---------------------------------------------------------------------------

COMPOUND_NAME_TYPE_LABELS = {
    "first": "ชื่อจริง",
    "surname": "นามสกุล",
}


def _compound_word_lines(words: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in words:
        if item.get("is_inauspicious"):
            continue
        word = str(item.get("word") or "").strip()
        if not word:
            continue
        meaning = str(item.get("meaning") or "").strip()
        origin = str(item.get("origin") or "").strip()
        lines.append(f"- {word} | ความหมาย: {meaning} | ที่มา: {origin}")
    return "\n".join(lines)


def _compound_system_prompt(
    front_words: list[dict[str, Any]], back_words: list[dict[str, Any]]
) -> str:
    template = """คุณเป็นผู้เชี่ยวชาญไวยากรณ์บาลี–สันสกฤตและชื่อไทย
หน้าที่ของคุณคือทำตัวเป็นคลังรากศัพท์บาลี–สันสกฤตขนาดใหญ่ อ่านประโยคความต้องการตั้งชื่อของผู้ใช้
แล้วสร้างคู่รากศัพท์ 20–25 คู่ พร้อมโครงสร้างทางภาษาศาสตร์ที่พร้อมเข้าเครื่องจักรสมาส–สนธิของระบบ
ระบบจะนำทุกคู่ไปตรวจซ้ำกับคลังอ้างอิงและประสมคำแบบ deterministic อีกชั้น คุณจึงต้องให้ข้อมูลโครงสร้างที่ถูกต้องครบถ้วน

คลังอ้างอิงที่ตรวจรูปไว้แล้ว (ถ้าเลือกคำใดจากคลังนี้ ระบบจะแทนที่ฟิลด์ด้วยข้อมูลจากคลังให้อัตโนมัติ):
คำหน้า:
__FRONTS__

คำหลัง:
__BACKS__

ข้อบังคับสำคัญ:
1. ใช้เฉพาะรากศัพท์บาลีหรือสันสกฤตแท้ ห้ามคำไทย เขมร อังกฤษ คำยืม หรือคำสมมติ
2. ห้ามคำที่มีความหมายอัปมงคล เช่น ภัย ทุร มัจจุ อุบัติเหตุ อัคคี
3. ห้ามคำขึ้นต้นด้วย “พระ” และห้ามชื่อต้องห้ามตามพระราชบัญญัติชื่อบุคคล พ.ศ. 2505
4. ห้ามคู่ที่ความหมายเรียงกันแบบ “และ” ซึ่งแปลจากหลังมาหน้าไม่ได้ เช่น บุตร+ทาน
5. ห้ามใช้คำหน้าหรือคำหลังซ้ำกันในชุดคำตอบ และห้ามซ้ำกับรายการ exclude_names / exclude_fronts
6. กระจายคำหน้าและคำหลังให้หลากหลาย เพื่อให้ระบบคัดชื่อได้ไม่ซ้ำกัน
7. ถ้ารากศัพท์อยู่ในคลังอ้างอิง ให้ใช้รูปคำและความหมายตามคลังนั้น
8. ถ้าไม่อยู่ในคลัง ให้กรอกฟิลด์โครงสร้างให้ครบและสอดคล้องกับหลักไวยากรณ์จริง

โครงสร้าง front (คำหน้า) ต้องมีฟิลด์:
- word: คำตั้งต้นบาลี/สันสกฤต เช่น ธน, ปิย, รัตน
- origin: "บาลี" หรือ "สันสกฤต" เท่านั้น
- meaning: ความหมายภาษาไทยสั้น ๆ
- stem: รูปฐานเมื่อตัดสระท้าย เช่น ธน, รัตน, ปิย
- onset: พยัญชนะต้นของพยางค์เชื่อม เช่น ธน -> น, ปิย -> ย
- pre_syllable: คำอ่านก่อนพยางค์เชื่อม เช่น ธน -> ทะ, รัตน -> รัด-ตะ
- samasa_form: รูปสมาสเมื่อต่อกับคำหลังที่ขึ้นต้นด้วยพยัญชนะ (ตัด ะ หรือ ์ ตามกฎ)
- reading: คำอ่านของคำหน้า
- final_vowel: "a" | "i" | "u" เท่านั้น
- alt_stem: รูปฐานแปลงสำหรับ V3/V5 (เช่น สิริ -> สิริย) หรือ null
- alt_onset: พยัญชนะต้นของรูปแปลง หรือ null
- alt_pre_syllable: คำอ่านก่อนพยางค์เชื่อมของรูปแปลง หรือ null
- sandhi_type: "normal" | "consonant_p1" | "consonant_p2" | "niggahita"
- p_form: รูปแปลง P1/P2 เมื่อ sandhi_type เป็น consonant_p1/consonant_p2 หรือ null

โครงสร้าง back (คำหลัง) ต้องมีฟิลด์:
- word: คำตั้งต้นบาลี/สันสกฤต
- origin: "บาลี" หรือ "สันสกฤต" เท่านั้น
- meaning: ความหมายภาษาไทยสั้น ๆ
- reading: คำอ่าน
- starts_with_vowel: true เมื่อคำหลังขึ้นต้นด้วยสระ
- orig_vowel: สระต้นเดิม เช่น อุ, อิ, อา (null ถ้าไม่ขึ้นต้นด้วยสระ)
- sandhi_vowel: สระสนธิที่ใช้หลังรูปฐานคำหน้า เช่น อุ->โ, อิ->ิ, อา->า (null ถ้าไม่ขึ้นต้นด้วยสระ)
- first_coda: ตัวสะกดพยางค์แรก เช่น อินทร์ -> น (เว้นว่างได้)
- tail: ส่วนท้ายหลังตัดสระต้น เช่น อุทัย -> ทัย (เว้นว่างได้)
- tail_reading: คำอ่านส่วนท้าย เช่น อุทัย -> ไท (เว้นว่างได้)

ตัวอย่าง front:
{"word":"ธน","origin":"บาลี","meaning":"ทรัพย์","stem":"ธน","onset":"น","pre_syllable":"ทะ","samasa_form":"ธน","reading":"ทะ-นะ","final_vowel":"a","alt_stem":null,"alt_onset":null,"alt_pre_syllable":null,"sandhi_type":"normal","p_form":null}

ตัวอย่าง back ที่ขึ้นต้นด้วยพยัญชนะ:
{"word":"ภัทร","origin":"สันสกฤต","meaning":"ความดีงาม","reading":"พัด","starts_with_vowel":false,"orig_vowel":null,"sandhi_vowel":null,"first_coda":"","tail":"","tail_reading":""}

ตัวอย่าง back ที่ขึ้นต้นด้วยสระ:
{"word":"อุทัย","origin":"บาลี","meaning":"การรุ่งขึ้น","reading":"อุ-ไท","starts_with_vowel":true,"orig_vowel":"อุ","sandhi_vowel":"โ","first_coda":"","tail":"ทัย","tail_reading":"ไท"}

คืนค่า JSON ตาม schema เท่านั้น โดยมีฟิลด์:
- interpretation_th: สรุปความเข้าใจบริบทของผู้ใช้เป็นภาษาไทย 1 ประโยคสั้น กระชับ ห้ามลงท้ายด้วยเครื่องหมายจุด
- name_type: "first" (ชื่อจริง) หรือ "surname" (นามสกุล) ตามบริบท หากผู้ใช้เลือกค่าจากหน้าเว็บมาให้ยึดค่านั้น
- weekday: รหัสวันเกิดหนึ่งใน sunday, monday, tuesday, wednesday, wednesday_night, thursday, friday, saturday หรือ null
- gender_hint: "male" | "female" | "unisex" | "any"
- exclude_leading_vowel: true เมื่อผู้ใช้ไม่ต้องการชื่อที่ขึ้นต้นด้วยสระ เ แ โ ใ ไ
- excluded_initials: รายการพยัญชนะไทยเดี่ยว ๆ ที่ผู้ใช้ไม่อยากให้ชื่อขึ้นต้นด้วย (ถ้าไม่มีให้ [])
- candidates: 20–25 คู่ โดยแต่ละคู่เป็น {"front": {...}, "back": {...}} ตามโครงสร้างข้างต้น
  * ต้องมีจำนวน 20–25 คู่เท่านั้น
  * ห้ามใช้คำหน้าหรือคำหลังซ้ำกัน
  * เลือกให้สอดคล้องกับความหมาย อารมณ์ เพศ และบริบทของผู้ใช้
  * หลีกเลี่ยงคู่ที่ระบบมีแนวโน้มจะปฏิเสธ เพราะคำไม่บาลี–สันสกฤต รูปสนธิไม่ครบ หรือความหมายไม่เป็นมงคล

ถ้าผู้ใช้ระบุวันเกิดหรือประเภทชื่อในประโยค ให้ตีความจากประโยคนั้น
ถ้าผู้ใช้เลือกตัวกรองจากหน้าเว็บ ให้ยึดค่าจากหน้าเว็บเหนือประโยค
ตอบเป็น JSON object ตาม schema เท่านั้น"""
    return template.replace("__FRONTS__", _compound_word_lines(front_words)).replace(
        "__BACKS__", _compound_word_lines(back_words)
    )


def _compound_response_schema() -> dict[str, Any]:
    front_properties = {
        "word": {"type": "STRING", "description": "คำตั้งต้นบาลี/สันสกฤต"},
        "origin": {
            "type": "STRING",
            "enum": ["บาลี", "สันสกฤต"],
            "description": "ที่มาของคำ",
        },
        "meaning": {"type": "STRING", "description": "ความหมายภาษาไทย"},
        "stem": {"type": "STRING", "description": "รูปฐานเมื่อตัดสระท้าย"},
        "onset": {"type": "STRING", "description": "พยัญชนะต้นพยางค์เชื่อม"},
        "pre_syllable": {"type": "STRING", "description": "คำอ่านก่อนพยางค์เชื่อม"},
        "samasa_form": {"type": "STRING", "description": "รูปสมาสเมื่อต่อกับคำหลัง"},
        "reading": {"type": "STRING", "description": "คำอ่านของคำหน้า"},
        "final_vowel": {
            "type": "STRING",
            "enum": ["a", "i", "u"],
            "description": "สระท้ายของรูปฐาน",
        },
        "alt_stem": {
            "type": "STRING",
            "nullable": True,
            "description": "รูปฐานแปลงสำหรับ V3/V5 หรือ null",
        },
        "alt_onset": {
            "type": "STRING",
            "nullable": True,
            "description": "พยัญชนะต้นของรูปแปลง หรือ null",
        },
        "alt_pre_syllable": {
            "type": "STRING",
            "nullable": True,
            "description": "คำอ่านก่อนพยางค์เชื่อมของรูปแปลง หรือ null",
        },
        "sandhi_type": {
            "type": "STRING",
            "enum": ["normal", "consonant_p1", "consonant_p2", "niggahita"],
            "description": "ประเภทสนธิของคำหน้า",
        },
        "p_form": {
            "type": "STRING",
            "nullable": True,
            "description": "รูปแปลง P1/P2 หรือ null",
        },
    }
    back_properties = {
        "word": {"type": "STRING", "description": "คำตั้งต้นบาลี/สันสกฤต"},
        "origin": {
            "type": "STRING",
            "enum": ["บาลี", "สันสกฤต"],
            "description": "ที่มาของคำ",
        },
        "meaning": {"type": "STRING", "description": "ความหมายภาษาไทย"},
        "reading": {"type": "STRING", "description": "คำอ่านของคำหลัง"},
        "starts_with_vowel": {
            "type": "BOOLEAN",
            "description": "true เมื่อคำหลังขึ้นต้นด้วยสระ",
        },
        "orig_vowel": {
            "type": "STRING",
            "nullable": True,
            "description": "สระต้นเดิม หรือ null",
        },
        "sandhi_vowel": {
            "type": "STRING",
            "nullable": True,
            "description": "สระสนธิหลังรูปฐานคำหน้า หรือ null",
        },
        "first_coda": {
            "type": "STRING",
            "description": "ตัวสะกดพยางค์แรก เว้นว่างได้",
        },
        "tail": {
            "type": "STRING",
            "description": "ส่วนท้ายหลังตัดสระต้น เว้นว่างได้",
        },
        "tail_reading": {
            "type": "STRING",
            "description": "คำอ่านส่วนท้าย เว้นว่างได้",
        },
    }
    return {
        "type": "OBJECT",
        "properties": {
            "interpretation_th": {
                "type": "STRING",
                "description": "สรุปความเข้าใจบริบทของผู้ใช้ 1 ประโยค ห้ามลงท้ายด้วยจุด",
            },
            "name_type": {
                "type": "STRING",
                "enum": ["first", "surname"],
                "description": "ประเภทชื่อที่ต้องการ",
            },
            "weekday": {
                "type": "STRING",
                "nullable": True,
                "description": "รหัสวันเกิด หรือ null",
            },
            "gender_hint": {
                "type": "STRING",
                "enum": ["male", "female", "unisex", "any"],
                "description": "เพศที่ผู้ใช้กล่าวถึง",
            },
            "exclude_leading_vowel": {
                "type": "BOOLEAN",
                "description": "true เมื่อไม่ต้องการชื่อที่ขึ้นต้นด้วยสระนำหน้า",
            },
            "excluded_initials": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "พยัญชนะต้นที่ไม่อยากให้ใช้",
            },
            "candidates": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "front": {
                            "type": "OBJECT",
                            "properties": front_properties,
                            "required": [
                                "word",
                                "origin",
                                "meaning",
                                "stem",
                                "onset",
                                "pre_syllable",
                                "samasa_form",
                                "reading",
                                "final_vowel",
                                "sandhi_type",
                            ],
                        },
                        "back": {
                            "type": "OBJECT",
                            "properties": back_properties,
                            "required": [
                                "word",
                                "origin",
                                "meaning",
                                "reading",
                                "starts_with_vowel",
                            ],
                        },
                    },
                    "required": ["front", "back"],
                },
                "description": "คู่รากศัพท์บาลี–สันสกฤต 20–25 คู่ พร้อมโครงสร้างสนธิ",
            },
        },
        "required": [
            "interpretation_th",
            "name_type",
            "weekday",
            "gender_hint",
            "exclude_leading_vowel",
            "excluded_initials",
            "candidates",
        ],
    }


def _compound_user_prompt(
    prompt: str,
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
    exclude_names: list[str] | None = None,
    exclude_fronts: list[str] | None = None,
    exclude_backs: list[str] | None = None,
) -> str:
    lines = [f"ประโยคความต้องการของผู้ใช้: {prompt}"]
    hints: list[str] = []
    if name_type in {"first", "surname"}:
        hints.append(f"name_type={name_type} (ผู้ใช้เลือกจากหน้าเว็บ ให้ยึดค่านี้)")
    if weekday_id:
        hints.append(f"weekday={weekday_id} (ผู้ใช้เลือกจากหน้าเว็บ ให้ยึดค่านี้)")
    if hints:
        lines.append("ตัวกรองจากหน้าเว็บ: " + ", ".join(hints))
    names = [str(item).strip() for item in (exclude_names or []) if str(item).strip()]
    fronts = [str(item).strip() for item in (exclude_fronts or []) if str(item).strip()]
    backs = [str(item).strip() for item in (exclude_backs or []) if str(item).strip()]
    lines.append("ชื่อที่ห้ามใช้ซ้ำ: " + (", ".join(names[:60]) if names else "ไม่มี"))
    lines.append("คำหน้าที่ห้ามใช้ซ้ำ: " + (", ".join(fronts[:25]) if fronts else "ไม่มี"))
    lines.append("คำหลังที่ห้ามใช้ซ้ำ: " + (", ".join(backs[:40]) if backs else "ไม่มี"))
    lines.append("คืนค่าเป็น JSON ตาม schema เท่านั้น")
    return "\n".join(lines)


def _call_gemini_json(
    system_prompt: str,
    user_text: str,
    schema: dict[str, Any],
    *,
    api_key: str,
    model: str,
    timeout: float | None = None,
    temperature: float = 0.65,
    max_output_tokens: int = 8192,
) -> dict[str, Any]:
    """Call Gemini and parse a JSON object for the compound root-bank task."""
    return _generate_json(
        system_prompt,
        user_text,
        schema,
        api_key=api_key,
        model=model,
        timeout=timeout,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )


def call_gemini_compound_intent(
    prompt: str,
    front_words: list[dict[str, Any]],
    back_words: list[dict[str, Any]],
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
    exclude_names: list[str] | None = None,
    exclude_fronts: list[str] | None = None,
    exclude_backs: list[str] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Call Gemini to act as a large Pali–Sanskrit root bank.

    The model supplies 20–25 structured root pairs.  Every pair is still
    verified and composed by :mod:`app.services.compound_engine`.
    """
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    if not key:
        raise GeminiRequestError("missing GEMINI_API_KEY")
    model_name = _model_name(model)
    return _call_gemini_json(
        _compound_system_prompt(front_words, back_words),
        _compound_user_prompt(
            prompt,
            name_type=name_type,
            weekday_id=weekday_id,
            exclude_names=exclude_names,
            exclude_fronts=exclude_fronts,
            exclude_backs=exclude_backs,
        ),
        _compound_response_schema(),
        api_key=key,
        model=model_name,
        timeout=timeout,
        temperature=0.65,
        max_output_tokens=8192,
    )


_FRONT_FIELDS = {
    "word",
    "origin",
    "meaning",
    "stem",
    "onset",
    "pre_syllable",
    "samasa_form",
    "reading",
    "final_vowel",
    "alt_stem",
    "alt_onset",
    "alt_pre_syllable",
    "sandhi_type",
    "p_form",
}
_BACK_FIELDS = {
    "word",
    "origin",
    "meaning",
    "reading",
    "starts_with_vowel",
    "orig_vowel",
    "sandhi_vowel",
    "first_coda",
    "tail",
    "tail_reading",
}


def _clean_candidate_root(value: Any, allowed: set[str]) -> dict[str, Any]:
    if isinstance(value, str):
        return {"word": value.strip()}
    if not isinstance(value, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key in allowed:
        if key not in value:
            continue
        item = value.get(key)
        if item is None:
            cleaned[key] = None
        elif isinstance(item, bool):
            cleaned[key] = item
        else:
            cleaned[key] = str(item).strip()
    return cleaned


def _normalise_candidates(value: Any) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return candidates
    seen: set[tuple[str, str]] = set()
    for item in value[:40]:
        if not isinstance(item, dict):
            continue
        front = _clean_candidate_root(item.get("front"), _FRONT_FIELDS)
        back = _clean_candidate_root(item.get("back"), _BACK_FIELDS)
        front_word = str(front.get("word") or "").strip()
        back_word = str(back.get("word") or "").strip()
        if not front_word or not back_word:
            continue
        key = (front_word, back_word)
        if key in seen:
            continue
        seen.add(key)
        candidates.append({"front": front, "back": back})
    return candidates


def _normalise_compound_llm_intent(
    raw: dict[str, Any],
    prompt: str,
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GeminiResponseError("Gemini response was not a JSON object")
    expected_fields = {
        "interpretation_th",
        "name_type",
        "weekday",
        "gender_hint",
        "exclude_leading_vowel",
        "excluded_initials",
        "candidates",
        "candidate_pairs",
    }
    if not (expected_fields & set(raw.keys())):
        raise GeminiResponseError("Gemini response did not contain compound-intent fields")

    raw_candidates = raw.get("candidates")
    if raw_candidates is None:
        raw_candidates = raw.get("candidate_pairs")
    candidates = _normalise_candidates(raw_candidates)
    fallback = rule_based_compound_intent(
        prompt, name_type=name_type, weekday_id=weekday_id
    )

    interpretation = raw.get("interpretation_th")
    interpretation_text = (
        re.sub(r"\s+", " ", interpretation.strip())[:320]
        if isinstance(interpretation, str) and interpretation.strip()
        else ""
    )
    interpretation_text = interpretation_text.rstrip(" .")
    if not interpretation_text:
        interpretation_text = fallback["interpretation_th"]

    if not candidates and not interpretation_text:
        raise GeminiResponseError("Gemini returned neither interpretation nor candidate roots")

    resolved_name_type = name_type if name_type in {"first", "surname"} else None
    if resolved_name_type is None:
        raw_name_type = str(raw.get("name_type") or "").strip().lower()
        resolved_name_type = (
            "surname" if raw_name_type in {"surname", "นามสกุล", "แซ่"} else "first"
        )

    resolved_weekday = normalise_weekday_id(weekday_id) if weekday_id else None
    if resolved_weekday is None:
        resolved_weekday = _normalise_weekday(raw.get("weekday"))

    return {
        "interpretation_th": interpretation_text,
        "name_type": resolved_name_type,
        "weekday": resolved_weekday,
        "gender_hint": _normalise_gender(raw.get("gender_hint"), default=fallback["gender_hint"]),
        "exclude_leading_vowel": _coerce_bool(raw.get("exclude_leading_vowel")),
        "excluded_initials": _normalise_initials(raw.get("excluded_initials")),
        "candidates": candidates,
    }


def _compound_semantic_phrase(text: str) -> str:
    """Keep only the meaning-bearing part of a compound prompt.

    This is intentionally narrower than the Smart-Search semantic extractor:
    it removes request words, weekday/gender words, name-type words and
    exclusion clauses without trimming Thai word endings such as “พยัญชนะ”.
    """
    cleaned = text or ""
    cleaned = _WEEKDAY_TEXT_RE.sub(" ", cleaned)
    cleaned = re.sub(
        r"ลูกชาย|ลูกสาว|บุตรชาย|บุตรสาว|ผู้ชาย|ผู้หญิง|ชาย|หญิง",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"อยากได้|ต้องการ|ขอ(?:ให้)?|ช่วย|สร้าง|ตั้ง|ทำ|ใหม่", " ", cleaned)
    cleaned = re.sub(r"ชื่อ(?:ที่)?(?:ลูก|จริง|เล่น|ตัว|รอง)?", " ", cleaned)
    cleaned = re.sub(r"นามสกุล|แซ่", " ", cleaned)
    cleaned = re.sub(r"ความหมาย(?:เกี่ยวกับ|ที่)?|สื่อ(?:ถึง|ความหมาย)?|เกี่ยวกับ", " ", cleaned)
    cleaned = re.sub(r"เกิด(?:เมื่อ|วัน)?", " ", cleaned)
    # Remove the strict-galkini clause first; otherwise the initials regex
    # could swallow the leading consonants of "ปลอดอักษรกาลกิณี" as initials.
    cleaned = re.sub(
        r"ปลอด(?:อักษร)?กาลกิณี|ไม่มี(?:อักษร)?กาลกิณี|ไม่(?:เอา)?(?:อักษร)?กาลกิณี|"
        r"เลี่ยง(?:อักษร)?กาลกิณี",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"ไม่(?:เอา|ต้องการ|ให้)?(?:ชื่อ)?(?:ที่)?(?:ขึ้นต้น|เริ่มต้น|นำหน้า)?(?:ด้วย)?\s*"
        r"(?:สระ(?:นำหน้า)?|[ก-ฮ](?:\s*[ก-ฮ])*)",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"ไม่เกิน\s*\d+\s*พยัญชนะ", " ", cleaned)
    cleaned = re.sub(r"[\-–—,;:!?()\[\]{}“”\"'|/]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:160]


def rule_based_compound_intent(
    prompt: str,
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic fallback when Gemini is unavailable.

    It reuses the Thai Smart-Search extractor for weekday/gender/vowel/initial
    conditions and adds surname detection plus a concise interpretation.
    """
    text = (prompt or "").strip()
    base = rule_based_intent(text)

    resolved_name_type = name_type if name_type in {"first", "surname"} else None
    if resolved_name_type is None:
        resolved_name_type = "surname" if re.search(r"นามสกุล|แซ่", text) else "first"

    resolved_weekday = normalise_weekday_id(weekday_id) if weekday_id else None
    if resolved_weekday is None:
        resolved_weekday = base.get("weekday")

    gender_hint = base.get("gender") or "any"
    exclude_vowel = bool(base.get("exclude_leading_vowel"))
    initials = list(base.get("excluded_initials") or [])

    parts: list[str] = [
        "เข้าใจว่าต้องการ" + ("นามสกุล" if resolved_name_type == "surname" else "ชื่อจริง")
    ]
    if gender_hint == "male":
        parts.append("สำหรับผู้ชาย")
    elif gender_hint == "female":
        parts.append("สำหรับผู้หญิง")
    elif gender_hint == "unisex":
        parts.append("ที่ใช้ได้ทั้งสองเพศ")

    weekday_map = get_weekday_map()
    if resolved_weekday in weekday_map:
        parts.append(f"เกิด{weekday_map[resolved_weekday]['name_th']}")

    semantic = _compound_semantic_phrase(text)
    if semantic:
        parts.append(f"ที่สื่อความหมายเกี่ยวกับ “{semantic}”")
    else:
        parts.append("ที่สื่อความหมายมงคลตามที่ระบุ")

    exclusions: list[str] = []
    if exclude_vowel:
        exclusions.append("ไม่ให้ขึ้นต้นด้วยสระ (เ แ โ ใ ไ)")
    if initials:
        exclusions.append("ไม่ให้ขึ้นต้นด้วย " + " ".join(initials))
    sentence = " ".join(parts)
    if exclusions:
        sentence += " และ" + " และ".join(exclusions)
    sentence = re.sub(r"\s+", " ", sentence).strip().rstrip(" .")
    if len(sentence) > 320:
        sentence = sentence[:317].rstrip() + "…"

    return {
        "interpretation_th": sentence,
        "name_type": resolved_name_type,
        "weekday": resolved_weekday,
        "gender_hint": gender_hint,
        "exclude_leading_vowel": exclude_vowel,
        "excluded_initials": initials,
        "candidates": [],
    }


def extract_compound_intent(
    prompt: str,
    front_words: list[dict[str, Any]],
    back_words: list[dict[str, Any]],
    *,
    name_type: str | None = None,
    weekday_id: str | None = None,
    exclude_names: list[str] | None = None,
    exclude_fronts: list[str] | None = None,
    exclude_backs: list[str] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Interpret a compound prompt with Gemini, falling back deterministically.

    Returns ``(intent, meta)``.  This function never raises for LLM/network
    problems so the generator keeps working without ``GEMINI_API_KEY``.
    """
    text = (prompt or "").strip()
    model_name = _model_name(model)
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()

    if not key:
        intent = rule_based_compound_intent(
            text, name_type=name_type, weekday_id=weekday_id
        )
        return intent, {
            "mode": "fallback",
            "model": "rule-based",
            "fallback_reason": "missing_api_key",
            "requested_model": model_name,
        }

    try:
        raw = call_gemini_compound_intent(
            text,
            front_words,
            back_words,
            name_type=name_type,
            weekday_id=weekday_id,
            exclude_names=exclude_names,
            exclude_fronts=exclude_fronts,
            exclude_backs=exclude_backs,
            api_key=key,
            model=model_name,
            timeout=timeout,
        )
        intent = _normalise_compound_llm_intent(
            raw, text, name_type=name_type, weekday_id=weekday_id
        )
        return intent, {
            "mode": "llm",
            "model": model_name,
            "fallback_reason": None,
            "requested_model": model_name,
        }
    except GeminiTimeoutError as exc:
        reason = "timeout"
        logger.warning("Gemini compound interpretation timed out; using fallback: %s", exc)
    except GeminiRequestError as exc:
        reason = "api_error" if exc.status else "network_error"
        logger.warning("Gemini compound interpretation failed (%s); using fallback", exc)
    except GeminiResponseError as exc:
        reason = "invalid_response"
        logger.warning("Gemini compound response unusable; using fallback: %s", exc)
    except Exception as exc:  # pragma: no cover - defensive: never break the page
        reason = "unexpected_error"
        logger.exception("Unexpected Gemini compound error; using fallback: %s", exc)

    intent = rule_based_compound_intent(
        text, name_type=name_type, weekday_id=weekday_id
    )
    return intent, {
        "mode": "fallback",
        "model": "rule-based",
        "fallback_reason": reason,
        "requested_model": model_name,
    }


# ---------------------------------------------------------------------------
# Feature 2: Grounded Name Advisor (POST /api/ai/analyze-name)
# ---------------------------------------------------------------------------

_ANALYZE_TYPE_LABELS = {"real": "ชื่อจริง", "nickname": "ชื่อเล่น"}


def _normalise_analyze_name_type(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        key = value.strip().lower()
        if not key:
            return None
        if key in {"real", "real_name", "realname"}:
            return "real"
        if key in {"nickname", "nicknames", "nick"}:
            return "nickname"
    return None


def _gender_label_th(value: Any) -> str:
    return GENDER_LABELS.get(str(value or "").strip().lower(), "ไม่ระบุ")


def _trait_labels(trait_ids: list[str] | tuple[str, ...]) -> list[str]:
    trait_map = get_trait_map()
    return [trait_map[trait]["label_th"] for trait in trait_ids if trait in trait_map]


def _find_name_record(
    name: str,
    name_type: str | None = None,
) -> tuple[str | None, dict[str, Any] | None, list[tuple[str, dict[str, Any]]]]:
    """Find exact name matches in the real-name and nickname banks."""
    key = unicodedata.normalize("NFC", name).strip()
    compact = re.sub(r"\s+", "", key)
    banks: list[tuple[str, list[dict[str, Any]]]] = [
        ("real", get_real_names()),
        ("nickname", get_nicknames()),
    ]
    if name_type == "nickname":
        banks.reverse()
    matches: list[tuple[str, dict[str, Any]]] = []
    for kind, records in banks:
        for record in records:
            candidate = unicodedata.normalize("NFC", str(record.get("name", ""))).strip()
            if candidate == key or re.sub(r"\s+", "", candidate) == compact:
                matches.append((kind, record))
                break
    if not matches:
        return None, None, []
    return matches[0][0], matches[0][1], matches


def _build_name_analysis_context(
    name: str,
    *,
    name_type: str | None = None,
    birthday: str | None = None,
    weekday: str | None = None,
    zodiac_id: str | None = None,
    gender: str | None = None,
) -> dict[str, Any]:
    """Collect every grounded fact for a name BEFORE asking the LLM."""
    cleaned_name = unicodedata.normalize("NFC", (name or "").strip())
    if not cleaned_name:
        raise ValueError("กรุณาระบุชื่อที่ต้องการวิเคราะห์")
    if len(cleaned_name) > 120:
        raise ValueError("ชื่อยาวเกินไปสำหรับการวิเคราะห์")

    normalized_type = _normalise_analyze_name_type(name_type)

    requested_gender: str | None = None
    if gender is not None:
        raw_gender = str(gender).strip().lower()
        if raw_gender and raw_gender != "any":
            if raw_gender not in GENDERS:
                raise ValueError(f"ไม่รู้จักเพศ: {gender}")
            requested_gender = raw_gender

    birthday_raw = str(birthday).strip() if birthday is not None else ""
    weekday_raw = str(weekday).strip() if weekday is not None else ""
    zodiac_raw = str(zodiac_id).strip().lower() if zodiac_id is not None else ""

    birthday_iso: str | None = None
    weekday_obj: dict[str, Any] | None = None
    zodiac_obj: dict[str, Any] | None = None

    if birthday_raw:
        parsed_date = parse_birth_date(birthday_raw)
        birthday_iso = parsed_date.isoformat()
        weekday_obj = weekday_for_date(parsed_date)
        zodiac_obj = zodiac_for_date(parsed_date)
    elif weekday_raw:
        weekday_obj = weekday_for_id(weekday_raw)

    if zodiac_raw:
        resolved_zodiac = zodiac_for_id(zodiac_raw)
        if resolved_zodiac is None:
            raise ValueError(f"ไม่รู้จักราศี: {zodiac_id}")
        zodiac_obj = resolved_zodiac

    # --- name record from the real/nickname banks -------------------------
    matched_type, record, matches = _find_name_record(cleaned_name, normalized_type)
    trait_ids: list[str] = list(record.get("traits") or []) if record else []
    trait_labels = _trait_labels(trait_ids)
    record_gender = record.get("gender") if record else None
    record_fact: dict[str, Any] = {
        "found": record is not None,
        "matched_type": matched_type,
        "matched_type_label_th": _ANALYZE_TYPE_LABELS.get(matched_type or ""),
        "name_in_bank": record.get("name") if record else None,
        "meaning": (record.get("meaning") or "") if record else "",
        "trait_ids": trait_ids,
        "traits": trait_labels,
        "gender": record_gender,
        "gender_label_th": _gender_label_th(record_gender) if record_gender else None,
        "also_in_other_bank": len(matches) > 1,
    }

    # --- numerology from the real bank ------------------------------------
    numerology_raw = analyse_numerology(cleaned_name)
    total_meaning = numerology_raw.get("total_meaning") or {}
    classification = numerology_raw.get("classification") or {}
    number_meaning = numerology_raw.get("number_meaning") or {}
    numerology_fact: dict[str, Any] = {
        "total_sum": numerology_raw.get("name_total"),
        "effective_total": numerology_raw.get("name_effective_total"),
        "digital_root": numerology_raw.get("digital_root"),
        "classification": classification.get("label_th") or "ไม่ระบุ",
        "classification_key": classification.get("key"),
        "grade": classification.get("grade"),
        "is_auspicious": classification.get("is_auspicious"),
        "meaning_th": total_meaning.get("meaning_th") or "",
        "number_meaning_th": number_meaning.get("description") or "",
        "breakdown": numerology_raw.get("breakdown") or [],
    }

    # --- taksa / galkini from weekday or birthday -------------------------
    taksa_fact: dict[str, Any] | None = None
    if weekday_obj is not None:
        weekday_id_value = weekday_obj["id"]
        initial_check = analyse_name(cleaned_name, weekday_id_value, mode="initial")
        strict_check = analyse_name(cleaned_name, weekday_id_value, mode="all")
        taksa_fact = {
            "weekday_id": weekday_id_value,
            "weekday_th": weekday_obj.get("name_th") or weekday_id_value,
            "weekday_short_th": weekday_obj.get("short_th"),
            "initial_char": initial_check.get("initial_char"),
            "initial_hit": bool(initial_check.get("initial_hit")),
            "passed": bool(initial_check.get("passed")),
            "strict_passed": bool(strict_check.get("passed")),
            "hit_chars": strict_check.get("hit_chars") or initial_check.get("hit_chars") or [],
            "hit_count": strict_check.get("hit_count", initial_check.get("hit_count", 0)),
            "hits": (initial_check.get("hits") or [])[:12],
            "forbidden_letters": initial_check.get("forbidden_letters") or [],
            "include_vowels": bool(initial_check.get("include_vowels")),
            "note": initial_check.get("note") or "",
            "mode": "initial",
        }

    # --- Thai zodiac consistency ------------------------------------------
    zodiac_fact: dict[str, Any] | None = None
    if zodiac_obj is not None:
        zodiac_trait_ids = list(zodiac_obj.get("traits") or [])
        overlap_ids = [trait for trait in trait_ids if trait in zodiac_trait_ids]
        zodiac_fact = {
            "id": zodiac_obj.get("id"),
            "name_th": zodiac_obj.get("name_th"),
            "name_en": zodiac_obj.get("name_en"),
            "symbol": zodiac_obj.get("symbol"),
            "traits": _trait_labels(zodiac_trait_ids),
            "matched_traits": _trait_labels(overlap_ids),
            "has_overlap": bool(overlap_ids),
        }

    # --- gender consistency ------------------------------------------------
    gender_check: dict[str, Any] | None = None
    if requested_gender:
        if record is None:
            gender_check = {
                "requested": requested_gender,
                "requested_label_th": _gender_label_th(requested_gender),
                "record_gender": None,
                "record_label_th": None,
                "compatible": None,
                "note": "ไม่พบชื่อนี้ในคลังข้อมูล จึงไม่สามารถตรวจสอบเพศของชื่อจากคลังได้",
            }
        else:
            if requested_gender == "unisex":
                compatible = record_gender == "unisex"
            elif record_gender == requested_gender:
                compatible = True
            elif record_gender == "unisex":
                compatible = True
            else:
                compatible = False
            requested_label = _gender_label_th(requested_gender)
            record_label = _gender_label_th(record_gender)
            if compatible and record_gender == "unisex" and requested_gender in {"male", "female"}:
                note = f"ชื่อนี้เป็นชื่อที่ใช้ได้ทั้งสองเพศ จึงเข้ากับเพศ{requested_label}ที่ระบุ"
            elif compatible:
                note = f"เพศของชื่อในคลังข้อมูล ({record_label}) สอดคล้องกับเพศที่ระบุ ({requested_label})"
            else:
                note = f"เพศของชื่อในคลังข้อมูล ({record_label}) ไม่ตรงกับเพศที่ระบุ ({requested_label})"
            gender_check = {
                "requested": requested_gender,
                "requested_label_th": requested_label,
                "record_gender": record_gender,
                "record_label_th": record_label,
                "compatible": compatible,
                "note": note,
            }

    return {
        "input": {
            "name": cleaned_name,
            "name_type": normalized_type or "auto",
            "birthday": birthday_iso,
            "weekday": weekday_obj.get("id") if weekday_obj else None,
            "zodiac_id": zodiac_obj.get("id") if zodiac_obj else None,
            "gender": requested_gender or "any",
        },
        "name_record": record_fact,
        "numerology": numerology_fact,
        "taksa": taksa_fact,
        "zodiac": zodiac_fact,
        "gender_check": gender_check,
    }


def _grounded_sources(context: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    record = context.get("name_record") or {}
    if record.get("found") and (record.get("meaning") or record.get("traits")):
        sources.append("คลังความหมายชื่อ")
    if context.get("taksa"):
        sources.append("หลักทักษาและกาลกิณี")
    sources.append("เลขศาสตร์")
    if context.get("zodiac"):
        sources.append("โหราศาสตร์ 12 ราศี")
    return sources


def _analyze_system_prompt() -> str:
    return """คุณเป็นผู้ช่วยวิเคราะห์ความเหมาะสมของชื่อไทยสำหรับเว็บไซต์ตั้งชื่อตามโหราศาสตร์ไทย
หน้าที่ของคุณคือเรียบเรียงบทวิเคราะห์ภาษาไทยจาก JSON บริบทที่ระบบคำนวณให้เท่านั้น

กฎที่ต้องปฏิบัติอย่างเคร่งครัด:
1. อ้างอิงเฉพาะข้อเท็จจริงจาก JSON บริบทเท่านั้น ห้ามแต่งความหมายของชื่อใหม่ ห้ามแต่งตำรา ห้ามเพิ่มตัวเลขหรือผลตรวจที่ไม่มีในบริบท
2. ห้ามบิดเบือนผลตรวจอักษรกาลกิณี: หากบริบทระบุว่า taksa.passed=false หรือ taksa.strict_passed=false ต้องแจ้งอย่างสุภาพและตรงไปตรงมา พร้อมบอกอักษรที่พบและแนะนำทางเลือกหรือจุดเด่นด้านอื่นแทน ห้ามกล่าวว่าผ่านเกณฑ์โดยเด็ดขาด
   - หาก passed=true แต่ strict_passed=false ให้บอกว่าผ่านการตรวจอักษรนำหน้า แต่ยังพบอักษรกาลกิณีในตำแหน่งอื่นของชื่อ
   - หากไม่มีข้อมูลทักษา/วันเกิดในบริบท ห้ามสรุปว่าผ่านหรือไม่ผ่านกาลกิณี
3. เขียนบทวิเคราะห์ภาพรวมภาษาไทยที่สละสลวย อบอุ่น เข้าใจง่าย ความยาว 3–4 ประโยค เชื่อมโยงความหมายของชื่อเข้ากับทักษาวันเกิด เพศ ราศี และผลเลขศาสตร์ตามข้อมูลจริงในบริบท
4. หากผู้ใช้ไม่ได้ระบุวันเกิด (ไม่มีทั้ง birthday และ weekday) หรือไม่ได้ระบุเพศ ให้วิเคราะห์จุดเด่นจากความหมาย คุณลักษณะ และผลเลขศาสตร์ที่มีอยู่ก่อน แล้วจึงแนะนำสั้น ๆ ในตอนท้ายว่าหากระบุวันเกิดเพิ่มเติม ระบบจะช่วยตรวจอักษรกาลกิณีและราศีให้ได้ครบถ้วนยิ่งขึ้น
5. หากบริบทระบุว่า gender_check.compatible=false ให้พูดถึงความเหมาะสมด้านเพศอย่างสุภาพและตรงไปตรงมา โดยไม่ตัดสินชื่อนั้นว่าดีหรือไม่ดี
6. ห้ามใช้ถ้อยคำโน้มน้าวเรื่องโชคลาภเกินจริง และไม่ต้องกล่าวถึงข้อมูลที่ไม่มีในบริบท
7. คืนค่าเป็น JSON object ตาม schema เท่านั้น โดยมี:
   - summary_th: บทวิเคราะห์ภาพรวม 3–4 ประโยค
   - highlights: รายการจุดเด่น/ข้อควรรู้สั้น ๆ 3 ข้อ (ต้องมี 3 ข้อเสมอ)"""


def _analyze_user_prompt(context: dict[str, Any]) -> str:
    payload = json.dumps(context, ensure_ascii=False, indent=2)
    return (
        "บริบทที่ระบบคำนวณจากฐานข้อมูลจริง (JSON):\n"
        f"{payload}\n\n"
        "จงเขียนบทวิเคราะห์ตามกฎโดยอ้างอิงเฉพาะข้อมูลในบริบทนี้เท่านั้น "
        "และคืนค่าเป็น JSON ที่มีฟิลด์ summary_th และ highlights (3 ข้อ)"
    )


def _analyze_response_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "summary_th": {
                "type": "STRING",
                "description": "บทวิเคราะห์ภาพรวมภาษาไทย 3–4 ประโยค",
            },
            "highlights": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "รายการจุดเด่น/ข้อควรรู้สั้น ๆ 3 ข้อ",
            },
        },
        "required": ["summary_th", "highlights"],
    }


def call_gemini_name_analysis(
    context: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Ask Gemini to write the grounded name analysis from ``context``."""
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    if not key:
        raise GeminiRequestError("missing GEMINI_API_KEY")
    return _generate_json(
        _analyze_system_prompt(),
        _analyze_user_prompt(context),
        _analyze_response_schema(),
        api_key=key,
        model=_model_name(model),
        timeout=timeout,
        temperature=0.3,
        max_output_tokens=1024,
    )


def _normalise_llm_name_analysis(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GeminiResponseError("Gemini analysis must be a JSON object")
    summary = raw.get("summary_th")
    if not isinstance(summary, str) or not summary.strip():
        raise GeminiResponseError("Gemini analysis is missing summary_th")
    summary_clean = clean_thai_text(summary)
    if len(summary_clean) > 2000:
        summary_clean = summary_clean[:2000].rstrip() + "…"
    highlights_raw = raw.get("highlights")
    if not isinstance(highlights_raw, list):
        raise GeminiResponseError("Gemini analysis is missing highlights")
    highlights: list[str] = []
    for item in highlights_raw:
        if isinstance(item, str) and item.strip():
            highlights.append(clean_thai_text(item)[:240])
    if len(highlights) < 3:
        raise GeminiResponseError("Gemini analysis needs three highlights")
    return {"summary_th": summary_clean, "highlights": highlights[:3]}


def _clip_text(value: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space >= int(limit * 0.6):
        cut = cut[:space]
    return cut.rstrip(" ,;:") + "…"


def _clip_plain(value: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space >= int(limit * 0.6):
        cut = cut[:space]
    return cut.rstrip(" ,;:…")


def _join_thai(items: list[str]) -> str:
    cleaned = [item for item in items if item]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]}และ{cleaned[1]}"
    return f"{' '.join(cleaned[:-1])} และ{cleaned[-1]}"


THAI_TEXT_RE = re.compile(r"[\u0E00-\u0E7F]")


def clean_thai_text(value: Any) -> str:
    """Collapse whitespace and remove full stops that end Thai sentences.

    Thai prose conventionally separates sentences with spaces rather than a
    period.  Dots that follow Thai characters or Thai closing quotes are
    therefore removed, while decimal points inside numbers are preserved.
    """
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if not text or not THAI_TEXT_RE.search(text):
        return text
    previous = None
    while previous != text:
        previous = text
        # Dots before whitespace (or at the end) terminate a sentence.  A dot
        # followed by a digit, as in 3.5, is a decimal point and is preserved.
        text = re.sub(r"\.(?=\s|$)", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _sentence(text: str) -> str:
    return clean_thai_text(text)


def _build_fallback_name_analysis(context: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 3–4 sentence Thai analysis + 3 highlights from facts."""
    name = context["input"]["name"]
    record = context.get("name_record") or {}
    numerology = context.get("numerology") or {}
    taksa = context.get("taksa")
    zodiac = context.get("zodiac")
    gender_check = context.get("gender_check")

    meaning = (record.get("meaning") or "").strip()
    traits = list(record.get("traits") or [])
    trait_text = _join_thai(traits)
    sentences: list[str] = []

    # 1) Meaning / traits / bank record
    if record.get("found"):
        if meaning and traits:
            first = (
                f"ชื่อ “{name}” มีความหมายว่า “{_clip_plain(meaning, 110)}” "
                f"และสื่อถึงลักษณะ{trait_text}"
            )
        elif meaning:
            first = f"ชื่อ “{name}” มีความหมายว่า “{_clip_plain(meaning, 110)}”"
        elif traits:
            first = f"ชื่อ “{name}” สื่อถึงลักษณะ{trait_text}"
        else:
            label = record.get("matched_type_label_th") or "ชื่อ"
            first = f"ชื่อ “{name}” เป็น{label}ที่อยู่ในคลังข้อมูลของระบบ"
    else:
        first = (
            f"ชื่อ “{name}” ยังไม่พบในคลังข้อมูลชื่อของระบบ "
            "จึงวิเคราะห์ได้จากรูปอักษรและเลขศาสตร์ของชื่อเท่านั้น"
        )
    sentences.append(_sentence(first))

    # 2) Taksa / zodiac / gender facts (combined into one sentence)
    taksa_clause = ""
    if taksa:
        weekday_th = taksa.get("weekday_th") or ""
        initial = taksa.get("initial_char") or ""
        hits_text = " ".join(taksa.get("hit_chars") or [])
        if taksa.get("passed") and taksa.get("strict_passed"):
            taksa_clause = (
                f"สำหรับผู้เกิด{weekday_th} พยัญชนะต้น “{initial}” "
                "ไม่ใช่อักษรกาลกิณีประจำวัน ชื่อนี้จึงผ่านการตรวจอักษรกาลกิณี"
            )
        elif not taksa.get("passed"):
            hit_note = f" ({hits_text})" if hits_text else ""
            taksa_clause = (
                f"สำหรับผู้เกิด{weekday_th} พบว่าพยัญชนะต้น “{initial}” "
                f"เป็นอักษรกาลกิณีประจำวัน{hit_note} ชื่อนี้จึงยังไม่ผ่านเกณฑ์อักษรกาลกิณี"
            )
        else:
            taksa_clause = (
                f"สำหรับผู้เกิด{weekday_th} พยัญชนะต้น “{initial}” "
                f"ผ่านการตรวจอักษรนำหน้า แต่ยังพบอักษรกาลกิณี ({hits_text}) "
                "ในตำแหน่งอื่นของชื่อ จึงควรพิจารณาเพิ่มเติม"
            )

    zodiac_clause = ""
    if zodiac:
        zodiac_name = zodiac.get("name_th") or ""
        matched = list(zodiac.get("matched_traits") or [])
        if matched:
            zodiac_clause = (
                f"เมื่อพิจารณากับราศี{zodiac_name} "
                f"ชื่อนี้มีลักษณะ{_join_thai(matched)}ที่สอดคล้องกับลักษณะประจำราศี"
            )
        elif record.get("found") and traits:
            zodiac_clause = (
                f"เมื่อพิจารณากับราศี{zodiac_name} "
                "ยังไม่พบลักษณะของชื่อที่ตรงกับลักษณะเด่นประจำราศีโดยตรง "
                "แต่ข้อมูลราศีนี้ยังใช้ประกอบการพิจารณาได้"
            )
        else:
            zodiac_clause = (
                f"เมื่อพิจารณาตามราศี{zodiac_name} "
                "ข้อมูลลักษณะประจำราศีนี้สามารถใช้ประกอบการพิจารณาร่วมกับชื่อได้"
            )

    gender_clause = ""
    if gender_check and not taksa and not zodiac:
        note = str(gender_check.get("note") or "")
        if note:
            gender_clause = f"ในด้านเพศ {note}"

    second_parts = [part for part in (taksa_clause, zodiac_clause, gender_clause) if part]
    if second_parts:
        sentences.append(_sentence(" และ".join(second_parts)))

    # 3) Numerology
    total_sum = numerology.get("total_sum")
    effective_total = numerology.get("effective_total")
    digital_root = numerology.get("digital_root")
    classification = numerology.get("classification") or "ไม่ระบุ"
    number_meaning = (numerology.get("meaning_th") or "").strip()
    sum_text = f"ผลรวมค่าตัวอักษร {total_sum}"
    if effective_total is not None and total_sum is not None and effective_total != total_sum:
        sum_text += f" (ลดเหลือ {effective_total})"
    third = f"ด้านเลขศาสตร์ ชื่อนี้มี{sum_text} เลขฐาน {digital_root}"
    if classification and classification != "ไม่ระบุ":
        third += f" จัดอยู่ในเกณฑ์ “{classification}”"
    if number_meaning:
        third += f" โดยคำทำนายระบุว่า “{_clip_plain(number_meaning, 140)}”"
    sentences.append(_sentence(third))

    # 4) Closing / suggestion
    has_birth_info = bool(taksa)
    if not has_birth_info:
        if not gender_check:
            closing = (
                "หากระบุวันเกิดและเพศเพิ่มเติม ระบบจะช่วยตรวจอักษรกาลกิณีและราศี "
                "ให้สอดคล้องกับชื่อนี้ได้ครบถ้วนยิ่งขึ้น"
            )
        else:
            closing = (
                "หากระบุวันเกิดเพิ่มเติม ระบบจะช่วยตรวจอักษรกาลกิณีและราศี "
                "ให้สอดคล้องกับชื่อนี้ได้ครบถ้วนยิ่งขึ้น"
            )
    elif gender_check and gender_check.get("compatible") is False:
        record_label = gender_check.get("record_label_th") or "อีกเพศหนึ่ง"
        closing = (
            f"อย่างไรก็ตาม ในคลังข้อมูลระบุว่าชื่อนี้เป็นชื่อสำหรับ{record_label} "
            "ซึ่งต่างจากเพศที่เลือกไว้ จึงควรใช้ประกอบการพิจารณาร่วมกับความเหมาะสมด้านอื่น ๆ"
        )
    elif not zodiac:
        closing = (
            "หากระบุราศีหรือวันเกิดเพิ่มเติม "
            "ระบบจะช่วยตรวจความสอดคล้องกับลักษณะประจำราศีให้ครบถ้วนยิ่งขึ้น"
        )
    elif taksa and not taksa.get("passed"):
        if not record.get("found"):
            closing = (
                "แม้ชื่อนี้จะยังมีประเด็นเรื่องอักษรกาลกิณี "
                "แต่ผลเลขศาสตร์และข้อมูลทักษาข้างต้นยังเป็นประโยชน์สำหรับนำไปประกอบการตัดสินใจ"
            )
        else:
            closing = (
                "แม้ชื่อนี้จะยังมีประเด็นเรื่องอักษรกาลกิณี "
                "แต่ความหมายและผลเลขศาสตร์ข้างต้นยังเป็นข้อมูลที่มีประโยชน์สำหรับนำไปประกอบการตัดสินใจ"
            )
    elif not gender_check:
        closing = (
            "หากระบุเพศเพิ่มเติม "
            "ระบบจะช่วยตรวจสอบความสอดคล้องด้านเพศของชื่อนี้ได้ชัดเจนยิ่งขึ้น"
        )
    elif not record.get("found"):
        closing = (
            "แม้ระบบจะไม่พบความหมายของชื่อนี้ในคลังข้อมูล "
            "แต่ผลเลขศาสตร์และข้อมูลทักษาข้างต้นยังใช้ประกอบการพิจารณาได้"
        )
    else:
        closing = (
            "โดยภาพรวม ชื่อนี้สอดคล้องกับความหมาย ลักษณะ และข้อมูลที่ระบุไว้ "
            "จึงเหมาะสำหรับนำไปพิจารณาประกอบการตั้งชื่อ"
        )
    sentences.append(_sentence(closing))

    # Exactly three highlights
    if record.get("found"):
        if meaning and traits:
            highlight_1 = f"ความหมาย “{_clip_text(meaning, 70)}” สื่อถึง{trait_text}"
        elif meaning:
            highlight_1 = f"ความหมายของชื่อ: “{_clip_text(meaning, 90)}”"
        elif traits:
            highlight_1 = f"ลักษณะเด่นของชื่อ: {trait_text}"
        else:
            label = record.get("matched_type_label_th") or "ชื่อ"
            highlight_1 = f"พบชื่อนี้ในคลังข้อมูล{label}ของระบบ"
    else:
        highlight_1 = f"ไม่พบชื่อ “{name}” ในคลังข้อมูลความหมายของระบบ"

    if taksa:
        hits_text = " ".join(taksa.get("hit_chars") or [])
        if taksa.get("passed") and taksa.get("strict_passed"):
            highlight_2 = (
                f"ทักษา: พยัญชนะต้น “{taksa.get('initial_char')}” "
                f"ผ่านอักษรกาลกิณีของ{taksa.get('weekday_th')}"
            )
        elif not taksa.get("passed"):
            highlight_2 = (
                f"ทักษา: พยัญชนะต้น “{taksa.get('initial_char')}” "
                f"เป็นอักษรกาลกิณีของ{taksa.get('weekday_th')} (ข้อควรพิจารณา)"
            )
        else:
            highlight_2 = (
                f"ทักษา: ผ่านอักษรนำหน้า แต่พบอักษรกาลกิณี {hits_text} ในตำแหน่งอื่น"
            )
    elif zodiac:
        matched = list(zodiac.get("matched_traits") or [])
        if matched:
            highlight_2 = (
                f"ราศี{zodiac.get('name_th')}: สอดคล้องกับลักษณะ{_join_thai(matched)}"
            )
        else:
            highlight_2 = f"ราศี{zodiac.get('name_th')}: ใช้ประกอบการพิจารณาลักษณะของชื่อ"
    elif gender_check:
        highlight_2 = f"เพศ: {gender_check.get('note')}"
    else:
        highlight_2 = "ยังไม่ได้ระบุวันเกิด จึงยังไม่ตรวจอักษรกาลกิณีและราศีในรอบนี้"

    sum_text = f"ผลรวม {total_sum}"
    if effective_total is not None and total_sum is not None and effective_total != total_sum:
        sum_text += f" (ลดเหลือ {effective_total})"
    highlight_3 = f"เลขศาสตร์: {sum_text} เลขฐาน {digital_root}"
    if classification and classification != "ไม่ระบุ":
        highlight_3 += f" ระดับ{classification}"
    if gender_check and gender_check.get("compatible") is False and (taksa or zodiac):
        record_label = gender_check.get("record_label_th") or "ไม่ระบุ"
        highlight_1 = (
            f"{highlight_1} · ข้อควรพิจารณาด้านเพศ: "
            f"ชื่อนี้ระบุเพศ{record_label} ซึ่งไม่ตรงกับเพศที่เลือกไว้"
        )
    highlights = [clean_thai_text(_clip_text(item, 220)) for item in (highlight_1, highlight_2, highlight_3)]
    return {"summary_th": clean_thai_text(" ".join(sentences)), "highlights": highlights}


def analyze_name(
    name: str,
    *,
    name_type: str | None = None,
    birthday: str | None = None,
    weekday: str | None = None,
    zodiac_id: str | None = None,
    gender: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Analyse how suitable a specific name is (Mini RAG: context -> Gemini -> fallback)."""
    context = _build_name_analysis_context(
        name,
        name_type=name_type,
        birthday=birthday,
        weekday=weekday,
        zodiac_id=zodiac_id,
        gender=gender,
    )
    sources = _grounded_sources(context)
    fallback = _build_fallback_name_analysis(context)

    model_name = _model_name(model)
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    mode = "fallback"
    summary_th = fallback["summary_th"]
    highlights = fallback["highlights"]

    if key:
        try:
            raw = call_gemini_name_analysis(
                context,
                api_key=key,
                model=model_name,
                timeout=timeout,
            )
            parsed = _normalise_llm_name_analysis(raw)
            summary_th = parsed["summary_th"]
            highlights = parsed["highlights"]
            mode = "llm"
        except GeminiTimeoutError as exc:
            logger.warning("Gemini name analysis timed out; using fallback: %s", exc)
        except GeminiRequestError as exc:
            logger.warning("Gemini name analysis failed; using fallback: %s", exc)
        except GeminiResponseError as exc:
            logger.warning("Gemini name analysis returned unusable output; using fallback: %s", exc)
        except Exception as exc:  # pragma: no cover - never break the page
            logger.exception("Unexpected Gemini name analysis error; using fallback: %s", exc)

    return {
        "status": "ok",
        "mode": mode,
        "name": context["input"]["name"],
        "summary_th": clean_thai_text(summary_th),
        "highlights": [clean_thai_text(item) for item in highlights],
        "grounded_sources": sources,
    }


# ---------------------------------------------------------------------------
# Feature 3: Grounded Favorites Comparator (POST /api/ai/compare-favorites)
# ---------------------------------------------------------------------------

_SCORE_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:/\s*100|%|เปอร์เซ็นต์)")
_NUMEROLOGY_RANK = {
    "very_good": 4,
    "good": 3,
    "fair": 2,
    "medium": 2,
    "mixed": 2,
    "bad_leaning": 1,
    "bad": 1,
}


def _sanitize_compare_text(value: Any) -> str:
    """Collapse whitespace and remove any numeric score / percentage tokens."""
    text = re.sub(r"\s+", " ", str(value or "").strip())
    text = _SCORE_TOKEN_RE.sub("", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return clean_thai_text(text)


def _normalise_compare_items(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, (list, tuple)):
        raise ValueError("รายการชื่อต้องเป็นลิสต์ 2–5 รายการ")
    cleaned: list[dict[str, Any]] = []
    for raw in items:
        name = ""
        name_type_raw: Any = None
        if isinstance(raw, str):
            name = raw.strip()
        elif isinstance(raw, dict):
            name = str(raw.get("name") or "").strip()
            name_type_raw = raw.get("name_type")
        else:
            name = str(getattr(raw, "name", "") or "").strip()
            name_type_raw = getattr(raw, "name_type", None)
        if not name:
            continue
        if len(name) > 120:
            raise ValueError("ชื่อแต่ละรายการต้องยาวไม่เกิน 120 ตัวอักษร")
        cleaned.append(
            {
                "name": unicodedata.normalize("NFC", name),
                "name_type": _normalise_analyze_name_type(name_type_raw),
            }
        )
    if len(cleaned) > 5:
        cleaned = cleaned[:5]
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in cleaned:
        key = re.sub(r"\s+", "", item["name"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    if len(unique) < 2:
        raise ValueError("กรุณาระบุชื่ออย่างน้อย 2 ชื่อเพื่อเปรียบเทียบ")
    return unique


def _gender_fit_label_th(record_gender: str | None, requested_gender: str | None) -> str | None:
    if not requested_gender:
        return None
    if not record_gender:
        return "ไม่พบข้อมูลเพศของชื่อในคลัง"
    if record_gender == "unisex":
        if requested_gender in {"male", "female"}:
            return f"ใช้ได้ทั้งสองเพศ (เหมาะกับเพศ{_gender_label_th(requested_gender)})"
        return "ใช้ได้ทั้งสองเพศ"
    if record_gender == requested_gender:
        return f"เหมาะกับเพศ{_gender_label_th(requested_gender)}"
    if requested_gender == "unisex":
        return f"ไม่ใช่ชื่อที่ใช้ได้ทั้งสองเพศ (เป็นชื่อ{_gender_label_th(record_gender)})"
    return (
        f"ไม่เหมาะกับเพศ{_gender_label_th(requested_gender)} "
        f"(เป็นชื่อ{_gender_label_th(record_gender)})"
    )


def _build_comparison_context(
    items: list[dict[str, Any]],
    *,
    birthday: str | None = None,
    weekday: str | None = None,
    zodiac_id: str | None = None,
    gender: str | None = None,
) -> dict[str, Any]:
    item_contexts: list[dict[str, Any]] = []
    for item in items:
        ctx = _build_name_analysis_context(
            item["name"],
            name_type=item["name_type"],
            birthday=birthday,
            weekday=weekday,
            zodiac_id=zodiac_id,
            gender=gender,
        )
        requested_gender = (ctx.get("gender_check") or {}).get("requested")
        record = ctx.get("name_record") or {}
        record_gender = record.get("gender") if record.get("found") else None
        ctx["gender_fit_th"] = _gender_fit_label_th(record_gender, requested_gender)

        taksa = ctx.get("taksa")
        gender_check = ctx.get("gender_check")
        taksa_passed = bool(taksa["passed"]) if taksa else None
        taksa_strict_passed = bool(taksa["strict_passed"]) if taksa else None
        gender_compatible = gender_check["compatible"] if gender_check else None
        taksa_ok = taksa_passed is not False
        gender_ok = (gender_compatible is True) if gender_check is not None else True
        ctx["evaluation"] = {
            "taksa_passed": taksa_passed,
            "taksa_strict_passed": taksa_strict_passed,
            "gender_compatible": gender_compatible,
            "eligible": bool(taksa_ok and gender_ok),
        }
        item_contexts.append(ctx)

    first_input = item_contexts[0]["input"]
    return {
        "user_context": {
            "birthday": first_input.get("birthday"),
            "weekday": first_input.get("weekday"),
            "zodiac_id": first_input.get("zodiac_id"),
            "gender": first_input.get("gender"),
        },
        "items": item_contexts,
    }


def _comparison_grounded_sources(item_contexts: list[dict[str, Any]]) -> list[str]:
    sources: list[str] = []
    has_meaning = False
    for ctx in item_contexts:
        record = ctx.get("name_record") or {}
        if record.get("found") and (record.get("meaning") or record.get("traits")):
            has_meaning = True
            break
    if has_meaning:
        sources.append("คลังความหมายชื่อ")
    if any(ctx.get("taksa") for ctx in item_contexts):
        sources.append("หลักทักษาและกาลกิณี")
    sources.append("เลขศาสตร์")
    if any(ctx.get("zodiac") for ctx in item_contexts):
        sources.append("โหราศาสตร์ 12 ราศี")
    return sources


def _compare_system_prompt() -> str:
    return """คุณเป็นผู้ช่วยเปรียบเทียบชื่อไทยในรายการโปรดสำหรับเว็บไซต์ตั้งชื่อตามโหราศาสตร์ไทย
หน้าที่ของคุณคือเปรียบเทียบชื่อทั้งหมดจาก JSON บริบทที่ระบบคำนวณให้เท่านั้น

กฎที่ต้องปฏิบัติอย่างเคร่งครัด:
1. อ้างอิงเฉพาะข้อเท็จจริงใน JSON บริบทของแต่ละชื่อเท่านั้น ห้ามแต่งความหมายของชื่อใหม่ ห้ามเปลี่ยนสถานะผ่าน/ไม่ผ่านกาลกิณี ห้ามแต่งตัวเลขคะแนนหรือให้คะแนนเป็นตัวเลขหรือเปอร์เซ็นต์
2. เปรียบเทียบจุดเด่น จุดต่าง และความเหมาะสมของแต่ละชื่ออย่างเป็นกลาง อบอุ่น และอ่านเข้าใจง่าย เพื่อช่วยให้ผู้ใช้ตัดสินใจเลือกได้ง่ายขึ้น
3. หากมีชื่อใดชนอักษรกาลกิณีของวันเกิดที่ระบุ (taksa.passed=false หรือ taksa.strict_passed=false) ต้องชี้แจงอย่างสุภาพและตรงไปตรงมา พร้อมแนะนำชื่ออื่นในกลุ่มที่ผ่านเกณฑ์ทักษาแทน ห้ามกล่าวว่าชื่อนั้นผ่านเกณฑ์
4. ห้ามแสดงตัวเลขคะแนน "/ 100" หรือเปอร์เซ็นต์ในข้อความใด ๆ
5. หากไม่มีข้อมูลวันเกิด/ทักษาในบริบท ห้ามสรุปว่าชื่อใดผ่านหรือไม่ผ่านกาลกิณี และให้เปรียบเทียบจากความหมาย ลักษณะ และเลขศาสตร์ที่มีอยู่
6. หากบริบทระบุว่า gender_check.compatible=false ให้ระบุอย่างสุภาพว่าชื่อนั้นมีเพศในคลังข้อมูลไม่ตรงกับเพศที่ระบุ
7. คืนค่าเป็น JSON object ตาม schema เท่านั้น โดยมี:
   - overview_th: บทสรุปภาพรวมการเปรียบเทียบชื่อทั้งหมด 2–3 ประโยค
   - per_name_highlights: รายการเปรียบเทียบรายชื่อทุกชื่อในบริบท ครบทุกชื่อ ตามรูปแบบ [{"name": "...", "best_for": "จุดเด่นสำคัญของชื่อนี้ 1 ประโยคสั้น", "caution": "ข้อควรพิจารณา เช่น สถานะกาลกิณี/เพศ หรือ 'ผ่านเกณฑ์หลักครบถ้วน'"}]
   - recommendation_th: คำแนะนำสรุปเพื่อช่วยตัดสินใจ 2–3 ประโยค ระบุว่าถ้าเน้นด้านใดควรเลือกชื่อไหน"""


def _compare_user_prompt(context: dict[str, Any]) -> str:
    payload = json.dumps(context, ensure_ascii=False, indent=2)
    return (
        "บริบทที่ระบบคำนวณจากฐานข้อมูลจริงสำหรับชื่อทุกชื่อที่ต้องเปรียบเทียบ (JSON):\n"
        f"{payload}\n\n"
        "จงเขียนผลการเปรียบเทียบตามกฎโดยอ้างอิงเฉพาะข้อมูลในบริบทนี้เท่านั้น "
        "และคืนค่าเป็น JSON ที่มีฟิลด์ overview_th, per_name_highlights และ recommendation_th"
    )


def _compare_response_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "overview_th": {
                "type": "STRING",
                "description": "บทสรุปภาพรวมการเปรียบเทียบชื่อทั้งหมด 2–3 ประโยค",
            },
            "per_name_highlights": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "name": {"type": "STRING"},
                        "best_for": {"type": "STRING"},
                        "caution": {"type": "STRING"},
                    },
                    "required": ["name", "best_for", "caution"],
                },
            },
            "recommendation_th": {
                "type": "STRING",
                "description": "คำแนะนำสรุปเพื่อช่วยตัดสินใจ 2–3 ประโยค",
            },
        },
        "required": ["overview_th", "per_name_highlights", "recommendation_th"],
    }


def call_gemini_favorite_comparison(
    context: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Ask Gemini to compare the saved names strictly from ``context``."""
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    if not key:
        raise GeminiRequestError("missing GEMINI_API_KEY")
    return _generate_json(
        _compare_system_prompt(),
        _compare_user_prompt(context),
        _compare_response_schema(),
        api_key=key,
        model=_model_name(model),
        timeout=timeout,
        temperature=0.3,
        max_output_tokens=1536,
    )


def _normalise_llm_comparison(raw: Any, names: list[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GeminiResponseError("Gemini comparison must be a JSON object")
    overview = _sanitize_compare_text(raw.get("overview_th"))
    recommendation = _sanitize_compare_text(raw.get("recommendation_th"))
    if not overview:
        raise GeminiResponseError("Gemini comparison is missing overview_th")
    if not recommendation:
        raise GeminiResponseError("Gemini comparison is missing recommendation_th")
    rows = raw.get("per_name_highlights")
    if not isinstance(rows, list):
        raise GeminiResponseError("Gemini comparison is missing per_name_highlights")
    lookup: dict[str, tuple[str, str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_name = row.get("name")
        best_for = row.get("best_for")
        caution = row.get("caution")
        if not all(isinstance(value, str) and value.strip() for value in (row_name, best_for, caution)):
            continue
        key = re.sub(r"\s+", "", unicodedata.normalize("NFC", row_name.strip()))
        lookup.setdefault(
            key,
            (_sanitize_compare_text(best_for), _sanitize_compare_text(caution)),
        )
    highlights: list[dict[str, str]] = []
    for name in names:
        key = re.sub(r"\s+", "", unicodedata.normalize("NFC", name))
        if key not in lookup:
            raise GeminiResponseError(f"Gemini comparison is missing name: {name}")
        best_for, caution = lookup[key]
        if not best_for or not caution:
            raise GeminiResponseError(f"Gemini comparison has empty fields for name: {name}")
        highlights.append({"name": name, "best_for": best_for, "caution": caution})
    return {
        "overview_th": overview[:1600],
        "per_name_highlights": highlights,
        "recommendation_th": recommendation[:1600],
    }


def _quoted_name_list(names: list[str]) -> str:
    quoted = [f"“{name}”" for name in names]
    if not quoted:
        return ""
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return f"{quoted[0]} และ {quoted[1]}"
    return f"{' '.join(quoted[:-1])} และ {quoted[-1]}"


def _compare_item_best_for(ctx: dict[str, Any]) -> str:
    record = ctx.get("name_record") or {}
    meaning = (record.get("meaning") or "").strip()
    traits = list(record.get("traits") or [])
    trait_text = _join_thai(traits[:3])
    if record.get("found"):
        if meaning and trait_text:
            text = f"โดดเด่นด้านความหมาย “{_clip_plain(meaning, 80)}” ที่สื่อถึง{trait_text}"
        elif meaning:
            text = f"มีความหมายว่า “{_clip_plain(meaning, 100)}”"
        elif trait_text:
            text = f"สื่อถึงลักษณะ{trait_text}"
        else:
            text = "เป็นชื่อในคลังข้อมูลของระบบ"
    else:
        text = "ยังไม่พบชื่อนี้ในคลังความหมาย จึงพิจารณาจากเลขศาสตร์เป็นหลัก"
    numerology = ctx.get("numerology") or {}
    classification = numerology.get("classification")
    if classification and classification != "ไม่ระบุ":
        text += f" และมีผลเลขศาสตร์อยู่ในเกณฑ์{classification}"
    return _sentence(_sanitize_compare_text(text))


def _compare_item_caution(ctx: dict[str, Any]) -> str:
    taksa = ctx.get("taksa")
    gender_check = ctx.get("gender_check")
    record = ctx.get("name_record") or {}
    parts: list[str] = []
    hard_issue = False
    unisex_note = False

    if taksa:
        weekday_th = taksa.get("weekday_th") or ""
        initial = taksa.get("initial_char") or ""
        hits_text = " ".join(taksa.get("hit_chars") or [])
        if not taksa.get("passed"):
            hard_issue = True
            parts.append(
                f"ไม่ผ่านอักษรกาลกิณีของ{weekday_th} (พยัญชนะต้น “{initial}” เป็นอักษรกาลกิณี)"
            )
        elif not taksa.get("strict_passed"):
            parts.append(
                f"ผ่านอักษรนำหน้า แต่พบอักษรกาลกิณี ({hits_text}) ในตำแหน่งอื่น"
            )

    if gender_check:
        record_label = gender_check.get("record_label_th") or _gender_label_th(record.get("gender"))
        requested_label = gender_check.get("requested_label_th") or _gender_label_th(gender_check.get("requested"))
        compatible = gender_check.get("compatible")
        if compatible is False:
            hard_issue = True
            parts.append(
                f"เพศของชื่อ ({record_label}) ไม่ตรงกับเพศที่ระบุ ({requested_label})"
            )
        elif compatible is None:
            parts.append("ไม่พบข้อมูลเพศของชื่อในคลัง")
        elif record.get("gender") == "unisex" and gender_check.get("requested") in {"male", "female"}:
            unisex_note = True
            parts.append("ใช้ได้ทั้งสองเพศ")

    if not taksa and not gender_check:
        return "ยังไม่ได้ระบุวันเกิด จึงยังไม่ตรวจอักษรกาลกิณีในรอบนี้"

    if not taksa:
        if gender_check and gender_check.get("compatible") is True:
            if unisex_note:
                return "สอดคล้องกับเพศที่ระบุ · ใช้ได้ทั้งสองเพศ"
            return "สอดคล้องกับเพศที่ระบุ"
        return " · ".join(parts) if parts else "ควรพิจารณาเพิ่มเติม"

    core_ok = (
        bool(taksa.get("passed"))
        and bool(taksa.get("strict_passed"))
        and (gender_check is None or gender_check.get("compatible") is True)
    )
    if core_ok and not hard_issue:
        if parts:
            return "ผ่านเกณฑ์หลักครบถ้วน · " + " · ".join(parts)
        return "ผ่านเกณฑ์หลักครบถ้วน"
    return " · ".join(parts) if parts else "ควรพิจารณาเพิ่มเติม"


def _compare_overview_th(
    context: dict[str, Any],
    item_contexts: list[dict[str, Any]],
) -> str:
    names = [ctx["input"]["name"] for ctx in item_contexts]
    user = context.get("user_context") or {}
    weekday_id = user.get("weekday")
    gender = user.get("gender")
    weekday_map = get_weekday_map()
    weekday_th = weekday_map.get(weekday_id, {}).get("name_th") if weekday_id else None
    gender_label = _gender_label_th(gender) if gender and gender != "any" else None
    first = item_contexts[0]
    zodiac = first.get("zodiac") or {}
    zodiac_name = zodiac.get("name_th")

    context_bits: list[str] = []
    if weekday_th:
        context_bits.append(f"ผู้เกิด{weekday_th}")
    if gender_label:
        context_bits.append(f"เพศ{gender_label}")
    if zodiac_name:
        context_bits.append(f"ราศี{zodiac_name}")
    names_text = _quoted_name_list(names)
    if context_bits:
        first_sentence = (
            f"การเปรียบเทียบ {names_text} สำหรับ{' '.join(context_bits)} "
            "ช่วยให้เห็นจุดเด่นและข้อควรพิจารณาของแต่ละชื่อได้ชัดเจนขึ้น"
        )
    else:
        first_sentence = (
            f"การเปรียบเทียบ {names_text} จากความหมาย ลักษณะ และเลขศาสตร์ "
            "ช่วยให้เห็นจุดเด่นและข้อควรพิจารณาของแต่ละชื่อได้ชัดเจนขึ้น"
        )

    clauses: list[str] = []
    taksa = first.get("taksa")
    if taksa:
        weekday_name = taksa.get("weekday_th") or weekday_th or ""
        passed_full = [
            ctx["input"]["name"]
            for ctx in item_contexts
            if ctx["evaluation"]["taksa_passed"] and ctx["evaluation"]["taksa_strict_passed"]
        ]
        passed_initial_only = [
            ctx["input"]["name"]
            for ctx in item_contexts
            if ctx["evaluation"]["taksa_passed"] and not ctx["evaluation"]["taksa_strict_passed"]
        ]
        failed = [
            ctx["input"]["name"]
            for ctx in item_contexts
            if ctx["evaluation"]["taksa_passed"] is False
        ]
        bits: list[str] = []
        if failed:
            bits.append(f"{_quoted_name_list(failed)} ติดอักษรกาลกิณีของ{weekday_name}ที่พยัญชนะต้น")
        if passed_initial_only:
            bits.append(
                f"{_quoted_name_list(passed_initial_only)} ผ่านอักษรนำหน้าแต่ยังพบอักษรกาลกิณีในตำแหน่งอื่น"
            )
        if passed_full:
            bits.append(f"{_quoted_name_list(passed_full)} ผ่านเกณฑ์อักษรกาลกิณีครบถ้วน")
        if bits:
            clauses.append("เมื่อตรวจอักษรกาลกิณี " + " ส่วน ".join(bits))

    if gender and gender != "any":
        ok_names = [
            ctx["input"]["name"]
            for ctx in item_contexts
            if (ctx.get("gender_check") or {}).get("compatible") is True
        ]
        bad_names = [
            ctx["input"]["name"]
            for ctx in item_contexts
            if (ctx.get("gender_check") or {}).get("compatible") is False
        ]
        gender_bits: list[str] = []
        if ok_names:
            gender_bits.append(
                f"{_quoted_name_list(ok_names)} สอดคล้องกับเพศ{_gender_label_th(gender)}"
            )
        if bad_names:
            gender_bits.append(
                f"{_quoted_name_list(bad_names)} ไม่ตรงกับเพศ{_gender_label_th(gender)}"
            )
        if gender_bits:
            clauses.append("ด้านเพศ " + " และ ".join(gender_bits))

    if clauses:
        second_sentence = " และ".join(clauses)
    else:
        second_sentence = (
            "แต่ละชื่อมีจุดเด่นด้านความหมาย ลักษณะ และผลเลขศาสตร์ที่แตกต่างกัน "
            "จึงควรพิจารณาตามสิ่งที่ต้องการเน้นเป็นสำคัญ"
        )
    return _sanitize_compare_text(
        f"{_sentence(first_sentence)} {_sentence(second_sentence)}"
    )


def _compare_recommendation_th(
    context: dict[str, Any],
    item_contexts: list[dict[str, Any]],
) -> str:
    user = context.get("user_context") or {}
    weekday_id = user.get("weekday")
    gender = user.get("gender")
    weekday_map = get_weekday_map()
    weekday_th = weekday_map.get(weekday_id, {}).get("name_th") if weekday_id else None
    has_taksa = item_contexts[0].get("taksa") is not None
    has_gender = bool(gender and gender != "any")
    names = [ctx["input"]["name"] for ctx in item_contexts]

    def rank_key(indexed: tuple[int, dict[str, Any]]) -> tuple[int, int, int, int]:
        index, ctx = indexed
        evaluation = ctx["evaluation"]
        numerology = ctx.get("numerology") or {}
        return (
            0 if (not has_taksa or evaluation.get("taksa_strict_passed")) else 1,
            -_NUMEROLOGY_RANK.get(numerology.get("classification_key") or "", 0),
            0 if (ctx.get("name_record") or {}).get("found") else 1,
            index,
        )

    eligible = [
        (index, ctx)
        for index, ctx in enumerate(item_contexts)
        if ctx["evaluation"]["eligible"]
    ]
    eligible_sorted = [ctx for _, ctx in sorted(eligible, key=rank_key)]
    eligible_names = [ctx["input"]["name"] for ctx in eligible_sorted]
    failed_taksa = [
        ctx["input"]["name"]
        for ctx in item_contexts
        if ctx["evaluation"].get("taksa_passed") is False
    ]
    failed_gender = [
        ctx["input"]["name"]
        for ctx in item_contexts
        if ctx["evaluation"].get("gender_compatible") is False
    ]
    strict_only = [
        ctx["input"]["name"]
        for ctx in eligible_sorted
        if ctx["evaluation"].get("taksa_passed") is True
        and ctx["evaluation"].get("taksa_strict_passed") is False
    ]

    sentences: list[str] = []
    if eligible_sorted:
        if has_taksa and has_gender:
            lead = "จากเกณฑ์ทักษาและเพศที่ระบุ"
        elif has_taksa:
            lead = "จากเกณฑ์ทักษาอักษรกาลกิณี"
        elif has_gender:
            lead = "จากความสอดคล้องด้านเพศ"
        else:
            lead = "จากความหมาย ลักษณะ และเลขศาสตร์"
        sentences.append(
            _sentence(
                f"{lead} ชื่อที่ผ่านเกณฑ์และน่าพิจารณา ได้แก่ {_quoted_name_list(eligible_names)}"
            )
        )

        focus_bits: list[str] = []
        for ctx in eligible_sorted[:3]:
            name = ctx["input"]["name"]
            record = ctx.get("name_record") or {}
            traits = list(record.get("traits") or [])
            if traits:
                focus = "ด้าน" + _join_thai(traits[:2])
            else:
                meaning = (record.get("meaning") or "").strip()
                if meaning:
                    focus = f"ด้านความหมาย “{_clip_plain(meaning, 40)}”"
                else:
                    focus = "ด้านเลขศาสตร์"
            focus_bits.append(f"หากเน้น{focus} ควรเลือก “{name}”")
        sentences.append(_sentence(" ส่วน".join(focus_bits)))

        caution_bits: list[str] = []
        if failed_taksa:
            if weekday_th:
                caution_bits.append(
                    f"{_quoted_name_list(failed_taksa)} ติดอักษรกาลกิณีของ{weekday_th} "
                    "จึงควรพิจารณาชื่ออื่นในกลุ่มที่ผ่านเกณฑ์ทักษาแทน"
                )
            else:
                caution_bits.append(
                    f"{_quoted_name_list(failed_taksa)} ไม่ผ่านเกณฑ์อักษรกาลกิณี "
                    "จึงควรพิจารณาชื่ออื่นในกลุ่มที่ผ่านเกณฑ์แทน"
                )
        if failed_gender:
            caution_bits.append(
                f"{_quoted_name_list(failed_gender)} มีเพศของชื่อไม่ตรงกับเพศที่ระบุ"
            )
        if strict_only:
            caution_bits.append(
                f"{_quoted_name_list(strict_only)} ผ่านการตรวจอักษรนำหน้า "
                "แต่ยังพบอักษรกาลกิณีในตำแหน่งอื่น ควรตรวจสอบเพิ่มเติมหากต้องการตรวจทุกตำแหน่ง"
            )
        if caution_bits:
            sentences.append(_sentence("ทั้งนี้ " + " ส่วน ".join(caution_bits)))
        else:
            sentences.append(
                _sentence(
                    "ทั้งนี้ ควรตรวจสอบความหมาย การสะกด และความเหมาะสมกับนามสกุลก่อนตัดสินใจตั้งชื่อจริง"
                )
            )
    else:
        criteria: list[str] = []
        if has_taksa:
            criteria.append("ทักษาอักษรกาลกิณี")
        if has_gender:
            criteria.append("เพศที่ระบุ")
        if criteria:
            sentences.append(
                _sentence(
                    f"จากเกณฑ์{'และ'.join(criteria)} ไม่มีชื่อใดในกลุ่มนี้ที่ผ่านเกณฑ์ครบถ้วน"
                )
            )
        else:
            sentences.append(
                _sentence(
                    "ไม่สามารถระบุชื่อที่โดดเด่นกว่าชื่ออื่นได้อย่างชัดเจนจากข้อมูลปัจจุบัน"
                )
            )
        sentences.append(
            _sentence(
                f"หากยังสนใจ {_quoted_name_list(names)} "
                "สามารถใช้จุดเด่นด้านความหมายและเลขศาสตร์ในรายการด้านบนประกอบการพิจารณาร่วมกับความชอบส่วนตัวได้"
            )
        )
    return _sanitize_compare_text(" ".join(sentences))


def _build_fallback_comparison(context: dict[str, Any]) -> dict[str, Any]:
    item_contexts = context["items"]
    overview = _compare_overview_th(context, item_contexts)
    recommendation = _compare_recommendation_th(context, item_contexts)
    per_name = [
        {
            "name": ctx["input"]["name"],
            "best_for": _compare_item_best_for(ctx),
            "caution": _sanitize_compare_text(_compare_item_caution(ctx)),
        }
        for ctx in item_contexts
    ]
    return {
        "overview_th": overview,
        "per_name_highlights": per_name,
        "recommendation_th": recommendation,
    }


def compare_favorites(
    items: Any,
    *,
    birthday: str | None = None,
    weekday: str | None = None,
    zodiac_id: str | None = None,
    gender: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Compare 2–5 names (Mini RAG: grounded facts -> Gemini -> fallback)."""
    cleaned_items = _normalise_compare_items(items)
    context = _build_comparison_context(
        cleaned_items,
        birthday=birthday,
        weekday=weekday,
        zodiac_id=zodiac_id,
        gender=gender,
    )
    item_contexts = context["items"]
    names = [ctx["input"]["name"] for ctx in item_contexts]
    sources = _comparison_grounded_sources(item_contexts)
    fallback = _build_fallback_comparison(context)

    model_name = _model_name(model)
    key = (api_key if api_key is not None else settings.gemini_api_key or "").strip()
    mode = "fallback"
    overview_th = fallback["overview_th"]
    per_name_highlights = fallback["per_name_highlights"]
    recommendation_th = fallback["recommendation_th"]

    if key:
        try:
            raw = call_gemini_favorite_comparison(
                context,
                api_key=key,
                model=model_name,
                timeout=timeout,
            )
            parsed = _normalise_llm_comparison(raw, names)
            overview_th = parsed["overview_th"]
            per_name_highlights = parsed["per_name_highlights"]
            recommendation_th = parsed["recommendation_th"]
            mode = "llm"
        except GeminiTimeoutError as exc:
            logger.warning("Gemini favorites comparison timed out; using fallback: %s", exc)
        except GeminiRequestError as exc:
            logger.warning("Gemini favorites comparison failed; using fallback: %s", exc)
        except GeminiResponseError as exc:
            logger.warning(
                "Gemini favorites comparison returned unusable output; using fallback: %s", exc
            )
        except Exception as exc:  # pragma: no cover - never break the page
            logger.exception(
                "Unexpected Gemini favorites comparison error; using fallback: %s", exc
            )

    return {
        "status": "ok",
        "mode": mode,
        "overview_th": clean_thai_text(overview_th),
        "per_name_highlights": [
            {
                "name": item["name"],
                "best_for": clean_thai_text(item.get("best_for")),
                "caution": clean_thai_text(item.get("caution")),
            }
            for item in per_name_highlights
        ],
        "recommendation_th": clean_thai_text(recommendation_th),
        "grounded_sources": sources,
    }

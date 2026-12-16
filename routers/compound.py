from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.schemas import CompoundAICreateRequest, CompoundCreateRequest
from app.services.compound_engine import (
    ai_generate_compound_names,
    create_compound,
    list_words,
)

router = APIRouter()


@router.get("/api/compound/words")
def get_compound_words() -> dict[str, Any]:
    """Return the curated Pali–Sanskrit word bank used by the generator."""
    return list_words()


@router.post("/api/compound/create")
def create_compound_name(payload: CompoundCreateRequest) -> dict[str, Any]:
    """Create one deterministic compound name or explain why it is rejected."""
    result = create_compound(
        payload.front_word,
        payload.back_word,
        name_type=payload.name_type,
        weekday_id=payload.weekday_id,
        strict_galkini=payload.strict_galkini,
    )
    if result.get("ok"):
        exclude_names = {item.strip() for item in payload.exclude_names}
        exclude_fronts = {item.strip() for item in payload.exclude_fronts}
        if result.get("name") in exclude_names or payload.front_word in exclude_fronts:
            result = {
                **result,
                "ok": False,
                "reason_th": "ชื่อหรือคำหน้านี้อยู่ในรายการที่ขอไม่ให้ซ้ำ",
            }
    return result


@router.post("/api/compound/ai-create")
def create_compound_names_with_ai(payload: CompoundAICreateRequest) -> dict[str, Any]:
    """Interpret a free-form prompt, then verify every name with the rules.

    Gemini acts as a large Pali–Sanskrit root bank; the deterministic engine
    decides the spelling and applies galkini, numerology and legal-name filters.
    """
    return ai_generate_compound_names(
        payload.prompt,
        name_type=payload.name_type,
        weekday_id=payload.weekday_id,
        strict_galkini=payload.strict_galkini,
        limit=payload.limit,
        exclude_names=payload.exclude_names,
        exclude_fronts=payload.exclude_fronts,
    )

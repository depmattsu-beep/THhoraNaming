from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.schemas import (
    FavoriteCompareRequest,
    NameAnalyzeRequest,
    SmartSearchRequest,
)
from app.services.llm_advisor import (
    advisor_status,
    analyze_name,
    compare_favorites,
    smart_search,
)

router = APIRouter()


@router.post("/api/ai/smart-search")
def ai_smart_search(payload: SmartSearchRequest) -> dict[str, Any]:
    """Understand a natural-language Thai sentence and search the real name banks.

    Gemini is used only for intent extraction; every name in the response comes
    from the existing recommender/galkini engines.  If Gemini is unavailable
    the service automatically falls back to the rule-based extractor and
    reports ``mode: "fallback"`` instead of failing.
    """
    return smart_search(
        payload.query,
        gender=payload.gender,
        name_type=payload.name_type,
        weekday_id=payload.weekday_id,
        birth_date=payload.birth_date,
        birth_time=payload.birth_time,
        zodiac_id=payload.zodiac_id,
        limit=payload.limit,
        offset=payload.offset,
        filter_galkini=payload.filter_galkini,
        strict_galkini=payload.strict_galkini,
        include_numerology=payload.include_numerology,
        exclude_leading_vowel=payload.exclude_leading_vowel,
        excluded_initials=payload.excluded_initials,
        traits=payload.traits,
        semantic_query=payload.semantic_query,
    )


@router.post("/api/ai/analyze-name")
def ai_analyze_name(payload: NameAnalyzeRequest) -> dict[str, Any]:
    """Analyse the suitability of one specific name (Mini RAG Name Advisor).

    The rule engine (name bank, numerology, taksa/galkini, zodiac, gender)
    collects grounded facts first.  Gemini only writes the Thai summary from
    that JSON context; if the API key is missing or the API fails, a grounded
    Thai template is returned instead so the page never breaks.
    """
    return analyze_name(
        payload.name,
        name_type=payload.name_type,
        birthday=payload.birthday,
        weekday=payload.weekday,
        zodiac_id=payload.zodiac_id,
        gender=payload.gender,
    )


@router.post("/api/ai/compare-favorites")
def ai_compare_favorites(payload: FavoriteCompareRequest) -> dict[str, Any]:
    """Compare 2–5 saved names (Mini RAG Favorites Comparator).

    Each name is grounded in the name banks, numerology, taksa/galkini,
    zodiac and gender facts before Gemini writes the comparison.  When the
    API key is missing or Gemini fails, a deterministic Thai comparison is
    returned with ``mode: "fallback"`` so the page never breaks.
    """
    return compare_favorites(
        payload.items,
        birthday=payload.birthday,
        weekday=payload.weekday,
        zodiac_id=payload.zodiac_id,
        gender=payload.gender,
    )


@router.get("/api/ai/status")
def ai_status() -> dict[str, Any]:
    return advisor_status()

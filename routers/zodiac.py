from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.data_loader import get_weekday_letters, get_zodiac_traits, get_zodiacs, get_zodiac_map
from app.schemas import GalkiniCheckRequest, ZodiacRequest
from app.services.galkini import check_name, galkini_summary
from app.services.name_index import get_name_index
from app.services.recommender import recommend
from app.services.weekday import weekday_for_date, weekday_for_id, weekday_rows, weekday_summary
from app.services.zodiac import parse_birth_date, zodiac_for_date, zodiac_summary

router = APIRouter()


def _zodiac_with_traits(zodiac: dict[str, Any]) -> dict[str, Any]:
    return {
        **zodiac,
        "detail": get_zodiac_traits().get(zodiac["id"]),
    }


@router.get("/api/zodiacs")
def list_zodiacs() -> dict[str, Any]:
    return {
        "items": [_zodiac_with_traits(item) for item in get_zodiacs()],
        "count": len(get_zodiacs()),
    }


@router.get("/api/zodiacs/{zodiac_id}")
def get_zodiac(zodiac_id: str) -> dict[str, Any]:
    zodiac = get_zodiac_map().get(zodiac_id)
    if zodiac is None:
        raise HTTPException(status_code=404, detail=f"ไม่พบราศี {zodiac_id}")
    return _zodiac_with_traits(zodiac)


@router.post("/api/zodiac/calculate")
def calculate_zodiac(payload: ZodiacRequest) -> dict[str, Any]:
    parsed = parse_birth_date(payload.birth_date)
    zodiac = zodiac_for_date(parsed)
    weekday = weekday_for_date(parsed, payload.birth_time)
    return {
        "birth_date": parsed.isoformat(),
        "zodiac": zodiac_summary(zodiac),
        "weekday": weekday_summary(weekday),
        "galkini": galkini_summary(weekday["id"]),
    }


@router.get("/api/zodiacs/{zodiac_id}/names")
def zodiac_names(
    zodiac_id: str,
    gender: str = Query("any", pattern="^(male|female|unisex|any)$"),
    limit: int = Query(12, ge=1, le=50),
) -> dict[str, Any]:
    index = get_name_index()
    result = recommend(
        index,
        mode="meaning",
        gender=gender,
        zodiac_id=zodiac_id,
        limit=limit,
        include_real_names=True,
        include_nicknames=False,
        filter_galkini=False,
    )
    return {
        "zodiac": result["profile"]["zodiac"],
        "items": result["real_names"],
        "count": len(result["real_names"]),
        "meta": result["meta"],
    }


@router.get("/api/zodiacs/{zodiac_id}/nicknames")
def zodiac_nicknames(
    zodiac_id: str,
    gender: str = Query("any", pattern="^(male|female|unisex|any)$"),
    limit: int = Query(12, ge=1, le=50),
) -> dict[str, Any]:
    index = get_name_index()
    result = recommend(
        index,
        mode="meaning",
        gender=gender,
        zodiac_id=zodiac_id,
        limit=limit,
        include_real_names=False,
        include_nicknames=True,
        filter_galkini=False,
    )
    return {
        "zodiac": result["profile"]["zodiac"],
        "items": result["nicknames"],
        "count": len(result["nicknames"]),
        "meta": result["meta"],
    }


@router.get("/api/weekdays")
def list_weekdays() -> dict[str, Any]:
    items = weekday_rows()
    return {"items": items, "count": len(items)}


@router.get("/api/weekdays/{weekday_id}")
def get_weekday(weekday_id: str) -> dict[str, Any]:
    weekday = weekday_for_id(weekday_id)
    letters = get_weekday_letters().get("days", {}).get(weekday["id"])
    return {**weekday, "galkini_summary": galkini_summary(weekday["id"]), "letter_banks": letters}


@router.post("/api/galkini/check")
def check_galkini(payload: GalkiniCheckRequest) -> dict[str, Any]:
    result = check_name(payload.name, payload.weekday_id, strict=payload.strict)
    return {
        **result,
        "weekday_summary": galkini_summary(payload.weekday_id),
    }

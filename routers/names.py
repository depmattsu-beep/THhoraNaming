from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.data_loader import get_nicknames, get_real_names, get_trait_map
from app.schemas import BirthdayRecommendRequest, MeaningRecommendRequest, RecommendRequest
from app.services.galkini import analyse_name
from app.services.name_index import get_name_index
from app.services.recommender import recommend
from app.services.weekday import normalise_weekday_id

router = APIRouter()


def _basic_item(record: dict[str, Any], kind: str) -> dict[str, Any]:
    trait_map = get_trait_map()
    return {
        "id": record["id"],
        "kind": kind,
        "name": record["name"],
        "roman": record.get("roman"),
        "gender": record.get("gender"),
        "meaning": record.get("meaning", ""),
        "traits": [
            {"id": trait, "label_th": trait_map[trait]["label_th"]}
            for trait in record.get("traits", [])
            if trait in trait_map
        ],
        "style": record.get("style"),
        "origin": record.get("origin"),
        "source": record.get("source"),
        "source_url": record.get("source_url"),
    }


@router.post("/api/recommend")
def recommend_names(payload: RecommendRequest) -> dict[str, Any]:
    return recommend(
        get_name_index(),
        mode=payload.mode,
        gender=payload.gender,
        query=payload.query,
        birth_date=payload.birth_date,
        birth_time=payload.birth_time,
        zodiac_id=payload.zodiac_id,
        weekday_id=payload.weekday_id,
        limit=payload.limit,
        offset=payload.offset,
        include_real_names=payload.include_real_names,
        include_nicknames=payload.include_nicknames,
        filter_galkini=payload.filter_galkini,
        strict_galkini=payload.strict_galkini,
        include_numerology=payload.include_numerology,
        weights=payload.weights,
    )


@router.post("/api/recommend/by-meaning")
def recommend_by_meaning(payload: MeaningRecommendRequest) -> dict[str, Any]:
    return recommend(
        get_name_index(),
        mode="meaning",
        gender=payload.gender,
        query=payload.query,
        birth_date=payload.birth_date,
        birth_time=payload.birth_time,
        zodiac_id=payload.zodiac_id,
        weekday_id=payload.weekday_id,
        limit=payload.limit,
        offset=payload.offset,
        include_real_names=payload.include_real_names,
        include_nicknames=payload.include_nicknames,
        filter_galkini=payload.filter_galkini,
        strict_galkini=payload.strict_galkini,
        include_numerology=payload.include_numerology,
        weights=payload.weights,
    )


@router.post("/api/recommend/by-birthday")
def recommend_by_birthday(payload: BirthdayRecommendRequest) -> dict[str, Any]:
    return recommend(
        get_name_index(),
        mode="birthday",
        gender=payload.gender,
        birth_date=payload.birth_date,
        birth_time=payload.birth_time,
        weekday_id=payload.weekday_id,
        limit=payload.limit,
        offset=payload.offset,
        include_real_names=payload.include_real_names,
        include_nicknames=payload.include_nicknames,
        filter_galkini=payload.filter_galkini,
        strict_galkini=payload.strict_galkini,
        include_numerology=payload.include_numerology,
        weights=payload.weights,
    )


@router.get("/api/search")
def search_names(
    q: str = Query(..., min_length=1, max_length=300, description="ความหมาย/ลักษณะที่ต้องการ"),
    gender: str = Query("any", pattern="^(male|female|unisex|any)$"),
    birth_date: str | None = Query(None),
    birth_time: str | None = Query(None),
    zodiac_id: str | None = Query(None),
    weekday_id: str | None = Query(None),
    filter_galkini: bool = Query(True),
    strict_galkini: bool = Query(False),
    limit: int = Query(12, ge=1, le=50),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return recommend(
        get_name_index(),
        mode="meaning",
        gender=gender,
        query=q,
        birth_date=birth_date,
        birth_time=birth_time,
        zodiac_id=zodiac_id,
        weekday_id=weekday_id,
        limit=limit,
        offset=offset,
        include_real_names=True,
        include_nicknames=True,
        filter_galkini=filter_galkini,
        strict_galkini=strict_galkini,
    )


def _browse(records: list[dict[str, Any]], kind: str, *, q: str | None, gender: str, weekday_id: str | None, strict: bool, limit: int, offset: int) -> dict[str, Any]:
    needle = (q or "").strip()
    trait_map = get_trait_map()
    filtered: list[dict[str, Any]] = []
    for record in records:
        if gender != "any":
            if record["gender"] != gender and record["gender"] != "unisex":
                continue
        if needle:
            trait_labels = " ".join(
                trait_map[trait]["label_th"]
                for trait in record.get("traits", [])
                if trait in trait_map
            )
            haystack = " ".join(
                [
                    record["name"],
                    record.get("meaning", ""),
                    record.get("origin") or "",
                    " ".join(record.get("traits", [])),
                    trait_labels,
                ]
            )
            if needle not in haystack:
                continue
        if weekday_id:
            if not analyse_name(record["name"], weekday_id, mode="all" if strict else "initial")["passed"]:
                continue
        filtered.append(record)

    total = len(filtered)
    page = filtered[offset : offset + limit]
    return {
        "items": [_basic_item(record, kind) for record in page],
        "count": len(page),
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/api/names")
def list_names(
    q: str | None = Query(None, max_length=200),
    gender: str = Query("any", pattern="^(male|female|unisex|any)$"),
    weekday_id: str | None = Query(None),
    strict_galkini: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return _browse(
        get_real_names(),
        "real_name",
        q=q,
        gender=gender,
        weekday_id=normalise_weekday_id(weekday_id),
        strict=strict_galkini,
        limit=limit,
        offset=offset,
    )


@router.get("/api/nicknames")
def list_nicknames(
    q: str | None = Query(None, max_length=200),
    gender: str = Query("any", pattern="^(male|female|unisex|any)$"),
    weekday_id: str | None = Query(None),
    strict_galkini: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return _browse(
        get_nicknames(),
        "nickname",
        q=q,
        gender=gender,
        weekday_id=normalise_weekday_id(weekday_id),
        strict=strict_galkini,
        limit=limit,
        offset=offset,
    )


@router.get("/api/names/{name_id}")
def get_name(name_id: str) -> dict[str, Any]:
    record = next((item for item in get_real_names() if item["id"] == name_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="ไม่พบชื่อที่ต้องการ")
    return _basic_item(record, "real_name")


@router.get("/api/nicknames/{name_id}")
def get_nickname(name_id: str) -> dict[str, Any]:
    record = next((item for item in get_nicknames() if item["id"] == name_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="ไม่พบชื่อเล่นที่ต้องการ")
    return _basic_item(record, "nickname")

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from app.config import settings
from app.data_loader import bank_stats, get_numerology, get_site, get_traits, get_zodiacs
from app.services.embeddings import embedding_status
from app.services.name_index import get_name_index, index_status
from app.services.weekday import weekday_rows
from app.services.zodiac import calendar_rows

router = APIRouter()


def _data_banks() -> list[dict[str, Any]]:
    stats = bank_stats()
    numerology = get_numerology()
    return [
        {
            "id": "real_names",
            "name_th": "คลังชื่อจริง",
            "name_en": "Real name bank",
            "description": "ชื่อจริงไทยพร้อมความหมาย เพศ และลักษณะ 13 มิติ",
            "count": stats["real_names"],
            "unit": "ชื่อ",
            "icon": "sparkles",
        },
        {
            "id": "nicknames",
            "name_th": "คลังชื่อเล่น",
            "name_en": "Nickname bank",
            "description": "ชื่อเล่นที่ใช้จริงพร้อมความหมายและลักษณะ",
            "count": stats["nicknames"],
            "unit": "ชื่อ",
            "icon": "star",
        },
        {
            "id": "galkini",
            "name_th": "อักษรกาลกิณีตามวัน",
            "name_en": "Inauspicious letters",
            "description": "ชุดอักษรต้องห้ามและอักษรมงคลรายวัน",
            "count": stats["weekdays"],
            "unit": "วัน",
            "icon": "shield",
        },
        {
            "id": "letter_values",
            "name_th": "ตัวเลขของแต่ละอักษร",
            "name_en": "Letter values",
            "description": "ตารางแปลงพยัญชนะ สระ และวรรณยุกต์เป็นเลข 1–9",
            "count": len(numerology.get("letter_values", {})),
            "unit": "อักษร",
            "icon": "hash",
        },
        {
            "id": "number_meanings",
            "name_th": "ความหมายของตัวเลข",
            "name_en": "Number meanings",
            "description": "คำทำนายเลขศาสตร์ 1–100 พร้อมระดับคะแนน",
            "count": stats["numerology_numbers"],
            "unit": "เลข",
            "icon": "orbit",
        },
        {
            "id": "backend",
            "name_th": "ระบบ Backend",
            "name_en": "Backend service",
            "description": "FastAPI, cosine similarity, favorites, numerology และ galkini engine",
            "count": 1,
            "unit": "ระบบ",
            "icon": "server",
        },
        {
            "id": "zodiacs",
            "name_th": "คลังราศี",
            "name_en": "Zodiac bank",
            "description": "ราศีไทย 12 ราศี ลักษณะรายเพศ และชื่อที่เข้ากัน",
            "count": stats["zodiacs"],
            "unit": "ราศี",
            "icon": "zodiac",
        },
    ]


@router.get("/api")
def api_root() -> dict[str, Any]:
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "endpoints": {
            "home": "/api/home",
            "zodiacs": "/api/zodiacs",
            "calculate_zodiac": "POST /api/zodiac/calculate",
            "recommend": "POST /api/recommend",
            "smart_search": "POST /api/ai/smart-search",
            "analyze_name": "POST /api/ai/analyze-name",
            "compare_favorites": "POST /api/ai/compare-favorites",
            "search": "GET /api/search?q=อ่อนโยนนุ่มนวล",
            "galkini": "POST /api/galkini/check",
            "numerology": "POST /api/numerology",
            "compound_words": "GET /api/compound/words",
            "compound_create": "POST /api/compound/create",
            "compound_ai_create": "POST /api/compound/ai-create",
            "favorites": "/api/favorites",
        },
    }


@router.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "name": settings.app_name,
        "version": settings.app_version,
        "stats": bank_stats(),
        "embedding": embedding_status(),
        "index": index_status(),
    }


@router.get("/api/home")
def home() -> dict[str, Any]:
    site = get_site()
    stats = bank_stats()
    return {
        "site": site["brand"],
        "hero": site["hero"],
        "features": site["features"],
        "tabs": site["tabs"],
        "zodiacs": calendar_rows(),
        "weekdays": weekday_rows(),
        "data_banks": _data_banks(),
        "stats": {
            **stats,
            "embedding_model": settings.embedding_model,
            "embedding_provider": embedding_status()["active_provider"],
        },
        "disclaimer": site["disclaimer"],
        "sources": site["sources"],
    }


@router.get("/api/meta")
def meta() -> dict[str, Any]:
    return {
        "traits": get_traits(),
        "zodiacs": get_zodiacs(),
        "weekdays": weekday_rows(),
        "site": get_site(),
    }


@router.get("/api/data-banks")
def data_banks() -> dict[str, Any]:
    items = _data_banks()
    return {"items": items, "count": len(items)}


@router.post("/api/admin/build-index")
def build_index(x_admin_token: str | None = Header(None)) -> dict[str, Any]:
    required = os.getenv("ADMIN_TOKEN")
    if required and x_admin_token != required:
        raise HTTPException(status_code=403, detail="ADMIN_TOKEN ไม่ถูกต้อง")
    index = get_name_index()
    index.ensure_ready()
    return {"status": "ready", "index": index.status()}

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas import NumerologyRequest
from app.services.galkini import check_name
from app.services.numerology import analyse_numerology, number_lookup
from app.services.weekday import weekday_for_date

router = APIRouter()


@router.post("/api/numerology")
def numerology(payload: NumerologyRequest) -> dict[str, Any]:
    first_name = (payload.name or payload.first_name or "").strip()
    surname = (payload.surname if payload.surname is not None else payload.last_name)
    surname = surname.strip() if isinstance(surname, str) and surname.strip() else None
    weekday_id = payload.weekday_id
    if weekday_id is None and payload.birth_date:
        weekday_id = weekday_for_date(payload.birth_date)["id"]
    galkini = check_name(first_name, weekday_id, strict=payload.strict_galkini) if weekday_id else None
    return analyse_numerology(first_name, surname=surname, weekday_id=weekday_id, galkini=galkini)


@router.get("/api/numerology/numbers")
def numerology_numbers() -> dict[str, Any]:
    from app.data_loader import get_numerology_meanings

    meanings = get_numerology_meanings()
    items = []
    for key in sorted(meanings, key=lambda value: int(value)):
        item = meanings[key]
        items.append(
            {
                "number": int(item.get("number", key)),
                "meaning_th": item.get("meaning_th", ""),
                "stars_th": item.get("stars_th", []),
                "rating": item.get("rating"),
                "rating_score": item.get("rating_score"),
                "advise_change": item.get("advise_change", False),
            }
        )
    return {"items": items, "count": len(items)}


@router.get("/api/numerology/number/{number}")
def numerology_number(number: int) -> dict[str, Any]:
    if number < 1:
        raise HTTPException(status_code=400, detail="หมายเลขต้องมากกว่า 0")
    return number_lookup(number)

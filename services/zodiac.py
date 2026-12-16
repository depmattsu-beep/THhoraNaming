from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.data_loader import get_zodiac_map, get_zodiacs

_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DMY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


class DateInputError(ValueError):
    pass


def _normalise_year(year: int) -> int:
    # Thai Buddhist years are commonly entered in the 2500s.
    if year > 2400:
        return year - 543
    return year


def parse_birth_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    raw = (value or "").strip()
    if not raw:
        raise DateInputError("กรุณาระบุวันเกิด")

    match = _ISO_RE.match(raw)
    if match:
        year, month, day = (int(part) for part in match.groups())
        year = _normalise_year(year)
        try:
            return date(year, month, day)
        except ValueError as exc:
            raise DateInputError(f"วันเกิดไม่ถูกต้อง: {raw}") from exc

    match = _DMY_RE.match(raw)
    if match:
        day, month, year = (int(part) for part in match.groups())
        year = _normalise_year(year)
        try:
            return date(year, month, day)
        except ValueError as exc:
            raise DateInputError(f"วันเกิดไม่ถูกต้อง: {raw}") from exc

    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise DateInputError("รูปแบบวันเกิดที่รองรับคือ YYYY-MM-DD หรือ DD/MM/YYYY") from exc
    return date(_normalise_year(parsed.year), parsed.month, parsed.day)


def parse_birth_time(value: str | None) -> tuple[int, int] | None:
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    match = re.match(r"^(\d{1,2})(?::(\d{2}))?$", raw)
    if not match:
        raise DateInputError("รูปแบบเวลาเกิดที่รองรับคือ HH:MM")
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise DateInputError("เวลาเกิดไม่ถูกต้อง")
    return hour, minute


def _within(month: int, day: int, start_month: int, start_day: int, end_month: int, end_day: int) -> bool:
    value = (month, day)
    start = (start_month, start_day)
    end = (end_month, end_day)
    if start <= end:
        return start <= value <= end
    # A range that wraps around the new year, e.g. 16 Dec – 14 Jan.
    return value >= start or value <= end


def zodiac_for_date(birth_date: date | str) -> dict[str, Any]:
    parsed = parse_birth_date(birth_date)
    for zodiac in get_zodiacs():
        dates = zodiac["dates"]
        if _within(
            parsed.month,
            parsed.day,
            dates["start_month"],
            dates["start_day"],
            dates["end_month"],
            dates["end_day"],
        ):
            return zodiac
    raise RuntimeError("Zodiac calendar has a gap; please check zodiacs.json")


def zodiac_for_id(zodiac_id: str) -> dict[str, Any] | None:
    return get_zodiac_map().get(zodiac_id)


def zodiac_summary(zodiac: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": zodiac["id"],
        "name_th": zodiac["name_th"],
        "name_en": zodiac["name_en"],
        "symbol": zodiac["symbol"],
        "dates": zodiac["dates"],
        "image_url": zodiac["image_url"],
    }


def calendar_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": zodiac["id"],
            "name_th": zodiac["name_th"],
            "name_en": zodiac["name_en"],
            "symbol": zodiac["symbol"],
            "dates": zodiac["dates"],
            "image_url": zodiac["image_url"],
        }
        for zodiac in get_zodiacs()
    ]


def date_from_datetime(value: datetime) -> date:
    return value.date()

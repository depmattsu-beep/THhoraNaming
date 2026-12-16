from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.data_loader import get_weekday_letters, get_weekday_map, get_weekdays
from app.services.zodiac import DateInputError, parse_birth_date, parse_birth_time

# Python is Monday=0. Thai weekday ids follow Sunday-first order.
_PYTHON_TO_WEEKDAY = {
    0: "monday",
    1: "tuesday",
    2: "wednesday",
    3: "thursday",
    4: "friday",
    5: "saturday",
    6: "sunday",
}

_ALIASES = {
    "sunday": "sunday",
    "sun": "sunday",
    "อาทิตย์": "sunday",
    "monday": "monday",
    "mon": "monday",
    "จันทร์": "monday",
    "tuesday": "tuesday",
    "tue": "tuesday",
    "อังคาร": "tuesday",
    "wednesday": "wednesday",
    "wednesday_day": "wednesday",
    "wed": "wednesday",
    "พุธ": "wednesday",
    "พุธกลางวัน": "wednesday",
    "wednesday_night": "wednesday_night",
    "wednesday-night": "wednesday_night",
    "พุธกลางคืน": "wednesday_night",
    "ราหู": "wednesday_night",
    "thursday": "thursday",
    "thu": "thursday",
    "พฤหัสบดี": "thursday",
    "friday": "friday",
    "fri": "friday",
    "ศุกร์": "friday",
    "saturday": "saturday",
    "sat": "saturday",
    "เสาร์": "saturday",
}


def normalise_weekday_id(value: str | None) -> str | None:
    if value is None:
        return None
    key = value.strip().lower()
    if key in _ALIASES:
        return _ALIASES[key]
    if key in get_weekday_map():
        return key
    raise DateInputError(f"ไม่รู้จักวันในสัปดาห์: {value}")


def weekday_for_date(birth_date: date | str, birth_time: str | None = None) -> dict[str, Any]:
    parsed = parse_birth_date(birth_date)
    time_parts = parse_birth_time(birth_time)
    effective_date = parsed
    shifted = False

    if time_parts is not None:
        hour, _minute = time_parts
        # In the Thai astrological day, the day starts around 06:00.
        if hour < 6:
            effective_date = parsed - timedelta(days=1)
            shifted = True

    weekday_id = _PYTHON_TO_WEEKDAY[effective_date.weekday()]
    is_night = False
    if time_parts is not None and weekday_id == "wednesday":
        hour, _minute = time_parts
        if hour >= 18 or hour < 6:
            weekday_id = "wednesday_night"
            is_night = True

    weekday = get_weekday_map()[weekday_id]
    return {
        **weekday,
        "effective_date": effective_date.isoformat(),
        "astro_day_shifted": shifted,
        "is_night_variant": is_night,
        "birth_time": birth_time,
    }


def weekday_for_id(weekday_id: str) -> dict[str, Any]:
    normalised = normalise_weekday_id(weekday_id)
    if normalised is None:
        raise DateInputError("กรุณาระบุวันในสัปดาห์")
    return get_weekday_map()[normalised]


def weekday_summary(weekday: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": weekday["id"],
        "name_th": weekday["name_th"],
        "name_en": weekday["name_en"],
        "short_th": weekday["short_th"],
        "effective_date": weekday.get("effective_date"),
        "astro_day_shifted": weekday.get("astro_day_shifted", False),
    }


def weekday_rows() -> list[dict[str, Any]]:
    letter_banks = get_weekday_letters().get("days", {})
    return [
        {
            "id": item["id"],
            "name_th": item["name_th"],
            "name_en": item["name_en"],
            "short_th": item["short_th"],
            "order": item["order"],
            "galkini": item["galkini"],
            "letter_banks": letter_banks.get(item["id"]),
        }
        for item in get_weekdays()
    ]

from __future__ import annotations

from typing import Any, Literal

from app.config import settings
from app.data_loader import get_trait_map
from app.services.galkini import analyse_name, galkini_summary
from app.services.name_index import EmbeddingBank, NameIndex
from app.services.numerology import analyse_numerology
from app.services.query_expansion import analyse_query, record_match_reason
from app.services.weekday import weekday_for_date, weekday_for_id, weekday_summary
from app.services.zodiac import parse_birth_date, zodiac_for_date, zodiac_for_id, zodiac_summary

Mode = Literal["meaning", "birthday"]
Gender = Literal["male", "female", "unisex", "any"]

_GENDER_LABELS = {"male": "ชาย", "female": "หญิง", "unisex": "ใช้ได้ทั้งสองเพศ", "any": "ไม่จำกัด"}


def _clamp_similarity(value: float) -> float:
    return max(0.0, min(1.0, value))


def _normalised_weights(weights: dict[str, float], keys: list[str]) -> dict[str, float]:
    present = {key: max(0.0, float(weights.get(key, 0.0))) for key in keys}
    total = sum(present.values())
    if total <= 0:
        return {key: 0.0 for key in keys}
    return {key: value / total for key, value in present.items()}


def _gender_filter(record_gender: str, requested: str | None) -> tuple[bool, float]:
    requested = (requested or "any").lower()
    if requested == "any":
        return True, 1.0
    if record_gender == "unknown":
        return False, 0.0
    if record_gender == "unisex":
        return True, 0.8
    if record_gender == requested:
        return True, 1.0
    return False, 0.0


def _trait_objects(trait_ids: list[str]) -> list[dict[str, str]]:
    trait_map = get_trait_map()
    return [
        {"id": trait, "label_th": trait_map[trait]["label_th"]}
        for trait in trait_ids
        if trait in trait_map
    ]


def _profile(
    *,
    birth_date: str | None,
    birth_time: str | None,
    zodiac_id: str | None,
    weekday_id: str | None,
) -> dict[str, Any]:
    parsed_date = parse_birth_date(birth_date) if birth_date else None
    zodiac = None
    weekday = None

    if parsed_date is not None:
        zodiac = zodiac_for_date(parsed_date)
        weekday = weekday_for_date(parsed_date, birth_time)

    if zodiac_id:
        override = zodiac_for_id(zodiac_id)
        if override is None:
            raise ValueError(f"ไม่รู้จักราศี: {zodiac_id}")
        zodiac = override

    if weekday_id:
        weekday = weekday_for_id(weekday_id)

    return {
        "birth_date": parsed_date.isoformat() if parsed_date else None,
        "zodiac": zodiac,
        "weekday": weekday,
        "galkini": galkini_summary(weekday["id"]) if weekday else None,
    }


def _serialize_galkini(galkini: dict[str, Any] | None) -> dict[str, Any] | None:
    if not galkini:
        return None
    return {
        "weekday_id": galkini["weekday_id"],
        "mode": galkini["mode"],
        "mode_label_th": galkini["mode_label_th"],
        "initial_char": galkini["initial_char"],
        "initial_hit": galkini["initial_hit"],
        "hits": galkini["hits"][:12],
        "hit_chars": galkini["hit_chars"],
        "hit_count": galkini["hit_count"],
        "passed": galkini["passed"],
        "day_score": galkini["day_score"],
        "forbidden_letters": galkini["forbidden_letters"],
        "include_vowels": galkini["include_vowels"],
        "note": galkini["note"],
    }


def _serialize_item(
    record: dict[str, Any],
    *,
    kind: str,
    score: float,
    meaning_similarity: float | None,
    zodiac_similarity: float | None,
    weekday_similarity: float | None,
    day_score: float | None,
    gender_score: float | None,
    galkini: dict[str, Any] | None,
    match: dict[str, Any],
    zodiac: dict[str, Any] | None,
    include_numerology: bool,
    query: str | None,
) -> dict[str, Any]:
    reasons: list[str] = []
    if match["matched_trait_labels"]:
        reasons.append(f"สื่อลักษณะ{', '.join(match['matched_trait_labels'][:3])}")
    if match["matched_terms"]:
        reasons.append(f"ความหมายใกล้กับคำว่า {', '.join(match['matched_terms'][:3])}")
    if zodiac:
        zodiac_traits = set(zodiac.get("traits", []))
        hit = [trait for trait in record.get("traits", []) if trait in zodiac_traits]
        if hit:
            trait_map = get_trait_map()
            labels = [trait_map[trait]["label_th"] for trait in hit if trait in trait_map]
            reasons.append(f"เข้ากับราศี{zodiac['name_th']} ({', '.join(labels)})")
    if galkini:
        if galkini["passed"]:
            reasons.append("ไม่ชนอักษรกาลกิณีตามวันเกิด")
        else:
            reasons.append("มีอักษรกาลกิณี ซึ่งถูกกรองออกแล้ว")
    if not reasons:
        reasons.append("อยู่ในคลังชื่อที่ผ่านการคัดกรอง")

    item: dict[str, Any] = {
        "id": record["id"],
        "kind": kind,
        "name": record["name"],
        "roman": record.get("roman"),
        "gender": record.get("gender"),
        "gender_label_th": _GENDER_LABELS.get(record.get("gender", "unisex"), "ไม่ระบุ"),
        "meaning": record.get("meaning", ""),
        "traits": _trait_objects(record.get("traits", [])),
        "style": record.get("style"),
        "origin": record.get("origin"),
        "source": record.get("source"),
        "source_url": record.get("source_url"),
        "score": round(score, 6),
        "score_100": round(score * 100, 2),
        "meaning_similarity": round(meaning_similarity, 6) if meaning_similarity is not None else None,
        "zodiac_similarity": round(zodiac_similarity, 6) if zodiac_similarity is not None else None,
        "weekday_similarity": round(weekday_similarity, 6) if weekday_similarity is not None else None,
        "day_score": round(day_score, 6) if day_score is not None else None,
        "gender_score": round(gender_score, 6) if gender_score is not None else None,
        "matched_traits": match["matched_traits"],
        "matched_trait_labels": match["matched_trait_labels"],
        "matched_terms": match["matched_terms"],
        "galkini": _serialize_galkini(galkini),
        "reason_th": " · ".join(reasons),
    }
    item["numerology"] = analyse_numerology(record["name"]) if include_numerology else None
    return item


def _rank_bank(
    index: NameIndex,
    bank: EmbeddingBank,
    *,
    kind: str,
    mode: Mode,
    query_analysis: dict[str, Any] | None,
    query_vector: list[float] | None,
    zodiac: dict[str, Any] | None,
    zodiac_vector: list[float] | None,
    weekday: dict[str, Any] | None,
    weekday_vector: list[float] | None,
    gender: str | None,
    filter_galkini: bool,
    strict_galkini: bool,
    weights: dict[str, float],
    include_numerology: bool,
    query: str | None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    items: list[dict[str, Any]] = []
    stats = {"total": len(bank.records), "gender_filtered": 0, "galkini_filtered": 0}
    zodiac_traits = set(zodiac.get("traits", [])) if zodiac else set()

    for record, vector in zip(bank.records, bank.vectors or []):
        allowed, gender_score = _gender_filter(record.get("gender", "unisex"), gender)
        if not allowed:
            stats["gender_filtered"] += 1
            continue

        galkini = None
        if weekday is not None:
            galkini = analyse_name(
                record["name"],
                weekday["id"],
                mode="all" if strict_galkini else "initial",
            )
            if filter_galkini and not galkini["passed"]:
                stats["galkini_filtered"] += 1
                continue

        meaning_similarity = None
        if query_vector is not None:
            meaning_similarity = _clamp_similarity(index.similarity(vector, query_vector))
        zodiac_similarity = None
        if zodiac_vector is not None:
            zodiac_similarity = _clamp_similarity(index.similarity(vector, zodiac_vector))
        weekday_similarity = None
        if weekday_vector is not None:
            weekday_similarity = _clamp_similarity(index.similarity(vector, weekday_vector))

        default_match = {"matched_traits": [], "matched_trait_labels": [], "matched_terms": []}
        match = record_match_reason(query_analysis, record) if query_analysis else default_match
        if zodiac:
            matched_zodiac_traits = [trait for trait in record.get("traits", []) if trait in zodiac_traits]
            for trait in matched_zodiac_traits:
                if trait not in match["matched_traits"]:
                    match["matched_traits"].append(trait)
            trait_map = get_trait_map()
            match["matched_trait_labels"] = [
                trait_map[trait]["label_th"]
                for trait in match["matched_traits"]
                if trait in trait_map
            ]

        day_score = galkini["day_score"] if galkini is not None else 1.0
        if weekday_similarity is not None:
            day_score = 0.8 * day_score + 0.2 * weekday_similarity

        if mode == "birthday":
            score = weights.get("day", 0.0) * day_score + weights.get("gender", 0.0) * gender_score
            meaning_similarity = None
        else:
            if query_vector is not None and zodiac_vector is not None:
                score = weights.get("meaning", 0.0) * meaning_similarity + weights.get("zodiac", 0.0) * zodiac_similarity
            elif query_vector is not None:
                score = meaning_similarity or 0.0
            elif zodiac_vector is not None:
                score = zodiac_similarity or 0.0
            else:
                score = 0.0

        items.append(
            _serialize_item(
                record,
                kind=kind,
                score=score,
                meaning_similarity=meaning_similarity,
                zodiac_similarity=zodiac_similarity,
                weekday_similarity=weekday_similarity,
                day_score=day_score if mode == "birthday" else None,
                gender_score=gender_score if mode == "birthday" else None,
                galkini=galkini,
                match=match,
                zodiac=zodiac,
                include_numerology=include_numerology,
                query=query,
            )
        )

    items.sort(
        key=lambda item: (
            -item["score"],
            -(item["zodiac_similarity"] or 0.0),
            -(item["day_score"] or 0.0),
            -float(item.get("gender_score") or 0.0),
            item["name"],
        )
    )
    return items, stats


def recommend(
    index: NameIndex,
    *,
    mode: Mode,
    gender: str | None = None,
    query: str | None = None,
    birth_date: str | None = None,
    birth_time: str | None = None,
    zodiac_id: str | None = None,
    weekday_id: str | None = None,
    limit: int = 12,
    offset: int = 0,
    include_real_names: bool = True,
    include_nicknames: bool = True,
    filter_galkini: bool = True,
    strict_galkini: bool = False,
    include_numerology: bool = False,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    if mode not in {"meaning", "birthday"}:
        raise ValueError("mode ต้องเป็น meaning หรือ birthday")
    if limit < 1 or limit > settings.max_limit:
        raise ValueError(f"limit ต้องอยู่ระหว่าง 1–{settings.max_limit}")
    if offset < 0:
        raise ValueError("offset ต้องไม่ติดลบ")

    query_analysis = analyse_query(query) if mode == "meaning" else None
    has_query = bool(query_analysis and query_analysis["text"])
    if mode == "meaning" and not has_query and not birth_date and not zodiac_id:
        raise ValueError("โหมดตามความหมายต้องมี query หรือวันเกิด/ราศี")

    profile = _profile(
        birth_date=birth_date,
        birth_time=birth_time,
        zodiac_id=zodiac_id,
        weekday_id=weekday_id,
    )
    zodiac = profile["zodiac"]
    weekday = profile["weekday"]

    if mode == "birthday" and weekday is None:
        raise ValueError("โหมดตามวันเกิดต้องมีวันเกิดหรือระบุ weekday_id")

    index.ensure_ready()
    query_vector = None
    if has_query:
        query_vector = index.query_vector(query_analysis["expanded_text"])
    zodiac_vector = index.vector_for_zodiac(zodiac["id"]) if zodiac else None
    weekday_vector = index.vector_for_weekday(weekday["id"]) if weekday else None

    if mode == "birthday":
        raw_weights = weights or {"day": settings.birthday_weight, "gender": settings.gender_weight}
        effective_weights = _normalised_weights(raw_weights, ["day", "gender"])
    else:
        if has_query and zodiac_vector is not None:
            raw_weights = weights or {"meaning": settings.meaning_weight, "zodiac": settings.zodiac_weight}
            effective_weights = _normalised_weights(raw_weights, ["meaning", "zodiac"])
        elif has_query:
            effective_weights = {"meaning": 1.0, "zodiac": 0.0}
        else:
            effective_weights = {"meaning": 0.0, "zodiac": 1.0}

    all_items: list[dict[str, Any]] = []
    stats: dict[str, int] = {"total": 0, "gender_filtered": 0, "galkini_filtered": 0}

    if include_real_names:
        real_items, real_stats = _rank_bank(
            index,
            index.real,
            kind="real_name",
            mode=mode,
            query_analysis=query_analysis,
            query_vector=query_vector,
            zodiac=zodiac,
            zodiac_vector=zodiac_vector,
            weekday=weekday,
            weekday_vector=weekday_vector,
            gender=gender,
            filter_galkini=filter_galkini,
            strict_galkini=strict_galkini,
            weights=effective_weights,
            include_numerology=include_numerology,
            query=query,
        )
        all_items.extend(real_items)
        stats["total"] += real_stats["total"]
        stats["gender_filtered"] += real_stats["gender_filtered"]
        stats["galkini_filtered"] += real_stats["galkini_filtered"]

    if include_nicknames:
        nick_items, nick_stats = _rank_bank(
            index,
            index.nick,
            kind="nickname",
            mode=mode,
            query_analysis=query_analysis,
            query_vector=query_vector,
            zodiac=zodiac,
            zodiac_vector=zodiac_vector,
            weekday=weekday,
            weekday_vector=weekday_vector,
            gender=gender,
            filter_galkini=filter_galkini,
            strict_galkini=strict_galkini,
            weights=effective_weights,
            include_numerology=include_numerology,
            query=query,
        )
        all_items.extend(nick_items)
        stats["total"] += nick_stats["total"]
        stats["gender_filtered"] += nick_stats["gender_filtered"]
        stats["galkini_filtered"] += nick_stats["galkini_filtered"]

    real_items = [item for item in all_items if item["kind"] == "real_name"]
    nick_items = [item for item in all_items if item["kind"] == "nickname"]
    sort_key = lambda item: (
        -item["score"],
        -(item["zodiac_similarity"] or 0.0),
        -(item["day_score"] or 0.0),
        -float(item.get("gender_score") or 0.0),
        item["name"],
    )
    real_items.sort(key=sort_key)
    nick_items.sort(key=sort_key)

    def paginate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return items[offset : offset + limit]

    warnings: list[str] = []
    if mode == "meaning" and not has_query:
        warnings.append("ไม่ได้ระบุความหมายที่ต้องการ ระบบจึงจัดลำดับจากราศีเพียงอย่างเดียว")
    if weekday and filter_galkini and not strict_galkini:
        warnings.append("โหมดปกติตรวจอักษรกาลกิณีเฉพาะอักษรแรก หากต้องการตรวจทุกตำแหน่ง โปรดเปิดการตรวจแบบเข้มงวด")
    if weekday and weekday["id"] == "monday":
        warnings.append("วันจันทร์กำหนดให้สระทั้งหมดเป็นอักษรกาลกิณี การตรวจทุกตำแหน่งจะเหลือชื่อจำนวนน้อย")

    return {
        "mode": mode,
        "profile": {
            "birth_date": profile["birth_date"],
            "zodiac": zodiac_summary(zodiac) if zodiac else None,
            "weekday": weekday_summary(weekday) if weekday else None,
            "galkini": profile["galkini"],
        },
        "query": query_analysis,
        "weights": effective_weights,
        "real_names": paginate(real_items),
        "nicknames": paginate(nick_items) if include_nicknames else [],
        "counts": {
            "real_names": len(real_items),
            "nicknames": len(nick_items),
            "total_candidates": stats["total"],
            "gender_filtered": stats["gender_filtered"],
            "galkini_filtered": stats["galkini_filtered"],
        },
        "meta": {
            "embedding_provider": index.real.embedder.provider_name,
            "embedding_model": index.real.embedder.model_name,
            "filter_galkini": filter_galkini,
            "strict_galkini": strict_galkini,
            "offset": offset,
            "limit": limit,
            "warnings": warnings,
            "disclaimer": (
                "ราศีและหลักทักษาเป็นความเชื่อทางวัฒนธรรม ไม่ใช่การพยากรณ์ "
                "โปรดตรวจสอบความหมาย การสะกด และความเหมาะสมกับนามสกุลก่อนใช้งานจริง"
            ),
        },
    }


def zodiac_catalog(index: NameIndex, zodiac_id: str, *, gender: str | None = None, limit: int = 12) -> dict[str, Any]:
    zodiac = zodiac_for_id(zodiac_id)
    if zodiac is None:
        raise ValueError(f"ไม่รู้จักราศี: {zodiac_id}")
    return recommend(
        index,
        mode="meaning",
        gender=gender,
        zodiac_id=zodiac_id,
        limit=limit,
        filter_galkini=False,
        include_numerology=False,
    )

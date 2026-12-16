from __future__ import annotations

import hashlib
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query

from app.schemas import FavoriteCreate, FavoriteUpdate
from app.services.favorites import (
    add_favorite,
    clear_favorites,
    delete_favorite,
    list_favorites,
    update_favorite,
)

router = APIRouter()


def _client_id(x_client_id: str | None = Header(None), client_id: str | None = Query(None)) -> str:
    value = (x_client_id or client_id or "default").strip()
    if not value:
        return "default"
    return value[:128]


@router.get("/api/favorites")
def get_favorites(
    x_client_id: str | None = Header(None),
    client_id: str | None = Query(None),
    item_type: str | None = Query(None),
) -> dict[str, Any]:
    owner = _client_id(x_client_id, client_id)
    items = list_favorites(owner, item_type)
    return {"items": items, "count": len(items), "client_id": owner}


@router.post("/api/favorites", status_code=201)
def create_favorite(
    payload: FavoriteCreate,
    x_client_id: str | None = Header(None),
    client_id: str | None = Query(None),
) -> dict[str, Any]:
    owner = _client_id(x_client_id, client_id)
    item_id = payload.item_id or f"{payload.item_type}-{hashlib.sha1(payload.name.encode('utf-8')).hexdigest()[:12]}"
    item = add_favorite(
        owner,
        item_type=payload.item_type,
        item_id=item_id,
        name=payload.name,
        kind=payload.kind,
        meaning=payload.meaning,
        gender=payload.gender,
        zodiac_id=payload.zodiac_id,
        metadata=payload.metadata,
        note=payload.note,
    )
    return item


@router.patch("/api/favorites/{favorite_id}")
def patch_favorite(
    favorite_id: int,
    payload: FavoriteUpdate,
    x_client_id: str | None = Header(None),
    client_id: str | None = Query(None),
) -> dict[str, Any]:
    owner = _client_id(x_client_id, client_id)
    item = update_favorite(owner, favorite_id, note=payload.note, metadata=payload.metadata)
    if item is None:
        raise HTTPException(status_code=404, detail="ไม่พบรายการโปรดนี้")
    return item


@router.delete("/api/favorites/{favorite_id}")
def remove_favorite(
    favorite_id: int,
    x_client_id: str | None = Header(None),
    client_id: str | None = Query(None),
) -> dict[str, Any]:
    owner = _client_id(x_client_id, client_id)
    deleted = delete_favorite(owner, favorite_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="ไม่พบรายการโปรดนี้")
    return {"deleted": True, "id": favorite_id}


@router.delete("/api/favorites")
def remove_all_favorites(
    x_client_id: str | None = Header(None),
    client_id: str | None = Query(None),
    item_type: str | None = Query(None),
) -> dict[str, Any]:
    owner = _client_id(x_client_id, client_id)
    count = clear_favorites(owner, item_type)
    return {"deleted": count, "client_id": owner}

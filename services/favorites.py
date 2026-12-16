from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.config import settings


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(settings.database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id TEXT NOT NULL,
                item_type TEXT NOT NULL,
                item_id TEXT NOT NULL,
                name TEXT NOT NULL,
                kind TEXT,
                meaning TEXT,
                gender TEXT,
                zodiac_id TEXT,
                metadata TEXT,
                note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(client_id, item_type, item_id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_favorites_client ON favorites(client_id, created_at DESC)"
        )
        connection.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    if item.get("metadata"):
        try:
            item["metadata"] = json.loads(item["metadata"])
        except json.JSONDecodeError:
            item["metadata"] = {}
    else:
        item["metadata"] = {}
    return item


def list_favorites(client_id: str, item_type: str | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM favorites WHERE client_id = ?"
    params: list[Any] = [client_id]
    if item_type:
        query += " AND item_type = ?"
        params.append(item_type)
    query += " ORDER BY created_at DESC, id DESC"
    with _connect() as connection:
        rows = connection.execute(query, params).fetchall()
    return [_row_to_dict(row) for row in rows]


def add_favorite(
    client_id: str,
    *,
    item_type: str,
    item_id: str,
    name: str,
    kind: str | None = None,
    meaning: str | None = None,
    gender: str | None = None,
    zodiac_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    now = _now()
    payload = json.dumps(metadata or {}, ensure_ascii=False)
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO favorites
                (client_id, item_type, item_id, name, kind, meaning, gender, zodiac_id, metadata, note, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(client_id, item_type, item_id)
            DO UPDATE SET
                name = excluded.name,
                kind = excluded.kind,
                meaning = excluded.meaning,
                gender = excluded.gender,
                zodiac_id = excluded.zodiac_id,
                metadata = excluded.metadata,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (
                client_id,
                item_type,
                item_id,
                name,
                kind,
                meaning,
                gender,
                zodiac_id,
                payload,
                note,
                now,
                now,
            ),
        )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM favorites WHERE client_id = ? AND item_type = ? AND item_id = ?",
            (client_id, item_type, item_id),
        ).fetchone()
    return _row_to_dict(row)


def update_favorite(client_id: str, favorite_id: int, *, note: str | None = None, metadata: dict[str, Any] | None = None) -> dict[str, Any] | None:
    with _connect() as connection:
        existing = connection.execute(
            "SELECT * FROM favorites WHERE client_id = ? AND id = ?",
            (client_id, favorite_id),
        ).fetchone()
        if existing is None:
            return None
        current = _row_to_dict(existing)
        next_note = note if note is not None else current.get("note")
        next_metadata = metadata if metadata is not None else current.get("metadata", {})
        connection.execute(
            "UPDATE favorites SET note = ?, metadata = ?, updated_at = ? WHERE client_id = ? AND id = ?",
            (next_note, json.dumps(next_metadata, ensure_ascii=False), _now(), client_id, favorite_id),
        )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM favorites WHERE client_id = ? AND id = ?",
            (client_id, favorite_id),
        ).fetchone()
    return _row_to_dict(row)


def delete_favorite(client_id: str, favorite_id: int) -> bool:
    with _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM favorites WHERE client_id = ? AND id = ?",
            (client_id, favorite_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def clear_favorites(client_id: str, item_type: str | None = None) -> int:
    query = "DELETE FROM favorites WHERE client_id = ?"
    params: list[Any] = [client_id]
    if item_type:
        query += " AND item_type = ?"
        params.append(item_type)
    with _connect() as connection:
        cursor = connection.execute(query, params)
        connection.commit()
        return cursor.rowcount

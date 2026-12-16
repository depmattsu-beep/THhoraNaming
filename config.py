from __future__ import annotations

import os
import re
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent


def _parse_dotenv_value(raw: str) -> str:
    """Parse a single .env value (quoted values, escapes, inline comments)."""
    value = raw.strip()
    if not value:
        return ""
    if value[0] in {'"', "'"}:
        quote = value[0]
        chars: list[str] = []
        escaped = False
        for index in range(1, len(value)):
            char = value[index]
            if quote == '"' and escaped:
                chars.append({"n": "\n", "r": "\r", "t": "\t"}.get(char, char))
                escaped = False
            elif quote == '"' and char == "\\":
                escaped = True
            elif char == quote:
                return "".join(chars)
            else:
                chars.append(char)
        return "".join(chars)
    for index, char in enumerate(value):
        if char == "#" and (index == 0 or value[index - 1].isspace()):
            value = value[:index].rstrip()
            break
    return value


def load_env_file(path: Path) -> None:
    """Minimal .env reader (works even when python-dotenv is not installed).

    Existing environment variables always win, matching ``override=False``.
    """
    try:
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        os.environ.setdefault(key, _parse_dotenv_value(raw_value))


for _env_path in (PROJECT_DIR / ".env", APP_DIR / ".env"):
    load_env_file(_env_path)

DATA_DIR = APP_DIR / "data"
STATIC_DIR = APP_DIR / "static"
CACHE_DIR = Path(os.getenv("EMBEDDING_CACHE_DIR", str(DATA_DIR / "cache")))
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "app.db")))


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings:
    app_name = "Thai Hora Naming API"
    app_version = "1.0.0"

    data_dir = DATA_DIR
    static_dir = STATIC_DIR
    cache_dir = CACHE_DIR
    database_path = DATABASE_PATH

    embedding_provider = os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower()
    embedding_model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3").strip()
    embedding_device = os.getenv("EMBEDDING_DEVICE", "cpu").strip()
    embedding_batch_size = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
    embedding_cache = _env_bool("EMBEDDING_CACHE", True)

    meaning_weight = _env_float("MEANING_WEIGHT", 0.7)
    zodiac_weight = _env_float("ZODIAC_WEIGHT", 0.3)
    birthday_weight = _env_float("BIRTHDAY_WEIGHT", 0.6)
    gender_weight = _env_float("GENDER_WEIGHT", 0.4)

    default_limit = int(os.getenv("DEFAULT_LIMIT", "12"))
    max_limit = int(os.getenv("MAX_LIMIT", "50"))

    cors_origins = _env_list("CORS_ORIGINS", ["*"])

    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip() or "gemini-3.1-flash-lite"
    gemini_api_base = os.getenv(
        "GEMINI_API_BASE", "https://generativelanguage.googleapis.com/v1beta"
    ).strip().rstrip("/")
    gemini_timeout = _env_float("GEMINI_TIMEOUT", 15.0)

    @classmethod
    def weights(cls, mode: str) -> dict[str, float]:
        if mode == "birthday":
            return {"day": cls.birthday_weight, "gender": cls.gender_weight}
        return {"meaning": cls.meaning_weight, "zodiac": cls.zodiac_weight}


settings = Settings()

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers import ai, compound, favorites, home, names, numerology, zodiac
from app.services.favorites import init_db
from app.services.name_index import get_name_index

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if os.getenv("BUILD_INDEX_ON_STARTUP", "false").lower() in {"1", "true", "yes", "on"}:
        logger.info("Building name index at startup")
        get_name_index().ensure_ready()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend API สำหรับเว็บไซต์ตั้งชื่อไทยตามราศีโหราศาสตร์ไทย "
            "รองรับการค้นชื่อตามความหมายด้วย cosine similarity, ตามวันเกิดและเพศ, "
            "ตรวจอักษรกาลกิณี, เลขศาสตร์ และรายการชื่อโปรด"
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    settings.static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=settings.static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def website():
        index = settings.static_dir / "index.html"
        if not index.exists():
            return JSONResponse(status_code=404, content={"detail": "frontend not found"})
        return FileResponse(index)

    app.include_router(home.router, tags=["home"])
    app.include_router(zodiac.router, tags=["zodiac"])
    app.include_router(names.router, tags=["names"])
    app.include_router(compound.router, tags=["compound"])
    app.include_router(numerology.router, tags=["numerology"])
    app.include_router(favorites.router, tags=["favorites"])
    app.include_router(ai.router, tags=["ai"])

    return app


app = create_app()

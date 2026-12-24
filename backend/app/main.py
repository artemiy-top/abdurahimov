"""Точка входа API и раздача собранного интерфейса."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, TypedDict

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine

from app.auth.router import router as auth_router
from app.auth.sessions import RateLimit, cleanup_loop
from app.catalog.router import invalid_query, router
from app.database import create_db_engine, is_ready
from app.diary.errors import DiaryError
from app.diary.products import NutrientCache
from app.diary.router import router as diary_router


class DatabaseStatus(TypedDict):
    status: Literal["connected", "unavailable"]


class Health(TypedDict):
    ok: bool
    db: DatabaseStatus


def create_app(dist: Path | None = None, *, periodic_cleanup: bool = False) -> FastAPI:
    """Создать сервер. В режиме разработки интерфейс обслуживает Vite."""
    engine: Engine

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        nonlocal engine
        engine = create_db_engine()
        application.state.engine = engine
        application.state.creation_limit = RateLimit()
        application.state.auth_limit = RateLimit(30)
        application.state.email_limit = RateLimit(10)
        application.state.nutrients = NutrientCache()
        stop = asyncio.Event()
        cleanup = asyncio.create_task(cleanup_loop(engine, stop)) if periodic_cleanup else None
        try:
            yield
        finally:
            stop.set()
            try:
                if cleanup:
                    await cleanup
            finally:
                engine.dispose()

    api = FastAPI(title="Protein", version="0.1.0", lifespan=lifespan)
    api.include_router(router)
    api.include_router(auth_router)
    api.include_router(diary_router)

    @api.exception_handler(DiaryError)
    async def diary_error(request: Request, exc: DiaryError) -> Response:
        body = {"code": exc.code, "message": str(exc)}
        if exc.field:
            body["field"] = exc.field
        return JSONResponse(body, exc.status, headers={"Cache-Control": "no-store"})

    @api.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> Response:
        if request.url.path == "/api/v1/products":
            return invalid_query(str(exc.errors()[0]["loc"][-1]))
        if request.url.path.startswith("/api/v1/"):
            field = str(exc.errors()[0]["loc"][-1])
            if field == "grams":
                error = DiaryError(
                    422,
                    "invalid_weight",
                    "Укажите вес от 0,001 до 999999,999 г, до трёх знаков после запятой.",
                    field,
                )
            else:
                error = DiaryError(422, "invalid_input", "Проверьте параметры запроса.", field)
            return await diary_error(request, error)
        return await request_validation_exception_handler(request, exc)

    @api.get("/api/health", operation_id="health", responses={503: {"model": Health}})
    def health(response: Response) -> Health:
        """Проверить доступность PostgreSQL. При сбое вернуть 503."""
        response.headers["Cache-Control"] = "no-store"
        if not is_ready(engine):
            response.status_code = 503
            return {"ok": False, "db": {"status": "unavailable"}}
        return {"ok": True, "db": {"status": "connected"}}

    root = dist if dist is not None else Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (root / "index.html").is_file():
        api.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

        @api.get("/", include_in_schema=False)
        @api.get("/diary", include_in_schema=False)
        @api.get("/reports", include_in_schema=False)
        def frontend() -> FileResponse:
            return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return api


app = create_app(periodic_cleanup=True)

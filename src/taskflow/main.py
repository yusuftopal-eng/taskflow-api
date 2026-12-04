import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from . import __version__
from .config import get_settings
from .deps import DB
from .routers import auth, projects, tasks, workspaces

logger = logging.getLogger("taskflow")


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    app = FastAPI(
        title="Taskflow API",
        version=__version__,
        description=(
            "Task management for teams: workspaces, role-based access, projects, tasks, comments and an audit trail."
        ),
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "%s %s %s %.1fms rid=%s", request.method, request.url.path, response.status_code, elapsed_ms, request_id
        )
        return response

    for router in (auth.router, workspaces.router, projects.router, tasks.router):
        app.include_router(router, prefix="/api/v1")

    @app.get("/health", tags=["meta"])
    def health(db: DB) -> dict[str, str]:
        db.execute(text("select 1"))
        return {"status": "ok", "version": __version__}

    return app


app = create_app()

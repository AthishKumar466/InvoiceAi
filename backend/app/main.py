"""The InvoiceAI application: API plus the compiled frontend, as one service."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import datasets, exceptions, invoices, procurement, reports, runs, system
from .config import FRONTEND_DIST, get_settings
from .db import prepare_database
from .pipeline.worker import recover_interrupted_runs
from .security import configure_logging, require_access

logger = logging.getLogger("invoiceai")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    ),
}


def _seed_in_background() -> None:
    from data_generation.seed_database import seed

    system.seeding.set()
    try:
        seeded = seed()
        if seeded:
            logger.info("auto_seeded invoices=%d", len(seeded))
    except Exception:
        logger.exception("auto_seed_failed")
    finally:
        system.seeding.clear()
        system.seed_finished.set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    if prepare_database():
        logger.warning("schema_outdated rebuilt the demonstration database for the new schema")
    recovered = recover_interrupted_runs()
    settings = get_settings()
    if settings.auto_seed:
        # In the background, so the port opens at once. A small free host can take a
        # while to seed, and it would fail its health check if the port stayed closed.
        threading.Thread(target=_seed_in_background, name="seed", daemon=True).start()
    if settings.app_mode == "hosted" and not settings.access_control_enabled:
        logger.warning("hosted_without_password set APP_ACCESS_PASSWORD to protect the shared quota")
    logger.info("started mode=%s gemini=%s recovered_runs=%d",
                settings.app_mode, settings.gemini_configured, recovered)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="InvoiceAI", version="1.0.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            if name == "Content-Security-Policy" and request.url.path.startswith("/api/docs"):
                continue
            response.headers.setdefault(name, value)
        return response

    @app.exception_handler(Exception)
    async def safe_errors(_request: Request, error: Exception):
        logger.exception("unhandled_error type=%s", type(error).__name__)
        return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)

    protected = [Depends(require_access)]
    app.include_router(system.router)
    for module in (invoices, runs, exceptions, procurement, datasets, reports):
        app.include_router(module.router, dependencies=protected)

    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def single_page_app(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        target = (FRONTEND_DIST / path).resolve()
        if path and target.is_file() and FRONTEND_DIST.resolve() in target.parents:
            return FileResponse(target)
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"detail": "The frontend has not been built. Run: npm run build"}, status_code=503)

    return app


app = create_app()

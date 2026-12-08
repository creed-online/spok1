"""App factory and the `spok1-web` console script."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from spok1_web import __version__
from spok1_web.auth import Csrf, OwnerOnlyMiddleware
from spok1_web.config import Settings, load_settings
from spok1_web.db_reader import DbReader
from spok1_web.models import StoreLike
from spok1_web.pages import AppState, make_env, register

STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings, store: StoreLike, db_reader: DbReader) -> FastAPI:
    app = FastAPI(
        title="spok1 HQ", version=__version__, docs_url=None, redoc_url=None, openapi_url=None
    )
    csrf = Csrf()
    app.state.csrf = csrf  # H2 checks `app.state.csrf.verify(token)` on every POST
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
    register(app, AppState(settings, store, db_reader, csrf, make_env(csrf)))
    app.add_middleware(OwnerOnlyMiddleware, settings=settings)
    return app


def build_store(settings: Settings) -> StoreLike:
    """The real transcript store lives in `spok1_web.transcripts` (built separately)."""
    try:
        mod = importlib.import_module("spok1_web.transcripts")
    except ImportError as exc:  # pragma: no cover - until the store module lands
        raise SystemExit(f"spok1-web: the transcript store is missing ({exc})") from exc
    return cast(StoreLike, mod.TranscriptStore(list(settings.roots)))


def main() -> None:  # pragma: no cover - thin launcher
    import uvicorn

    settings = load_settings()
    if not settings.owner and not settings.dev:
        print("spok1-web: set SPOK1_WEB_OWNER (the Tailscale login allowed in).", file=sys.stderr)
        raise SystemExit(2)
    app = create_app(settings, build_store(settings), DbReader(settings.db))
    uvicorn.run(app, host=settings.host, port=settings.port, workers=1, log_level="info")

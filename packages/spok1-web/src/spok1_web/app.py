"""App factory and the `spok1-web` console script."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from spok1_web import __version__
from spok1_web.auth import Csrf, OwnerOnlyMiddleware
from spok1_web.config import Settings, load_settings
from spok1_web.db_reader import DbReader
from spok1_web.models import StoreLike
from spok1_web.pages import AppState, make_env, register
from spok1_web.transcripts import Store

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
    return Store(list(settings.roots))


EXIT_CONFIG = 2
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


def startup_error(settings: Settings) -> str | None:
    """Why this configuration must not start, or None. Checked before the server binds."""
    if settings.dev and settings.owner:
        return "SPOK1_WEB_DEV=1 is refused while SPOK1_WEB_OWNER is set (dev trusts local clients)."
    if not settings.dev and not settings.owner:
        return "set SPOK1_WEB_OWNER (the Tailscale login allowed in)."
    if not settings.dev and settings.host not in LOOPBACK:
        return f"host {settings.host!r} is not loopback; HQ is reached through tailscale serve."
    return None


def main() -> None:  # pragma: no cover - thin launcher
    import uvicorn

    settings = load_settings()
    problem = startup_error(settings)
    if problem:
        print(f"spok1-web: {problem}", file=sys.stderr)
        raise SystemExit(
            EXIT_CONFIG
        )  # the unit's RestartPreventExitStatus=2 stops the restart loop
    store = build_store(settings)
    threading.Thread(target=lambda: store.running(), daemon=True).start()  # warm the cache
    app = create_app(settings, store, DbReader(settings.db))
    uvicorn.run(app, host=settings.host, port=settings.port, workers=1, log_level="info")

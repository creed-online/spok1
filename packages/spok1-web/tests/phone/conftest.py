"""Fixtures for the phone-viewport suite: a live app on a free port over synthetic transcripts."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from spok1_web.app import create_app
from spok1_web.config import Settings
from spok1_web.db_reader import DbReader
from spok1_web.transcripts import Store

from ..builders import make_world

SHOTS = Path(__file__).parent / "_shots"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/phone" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.phone)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Live:
    def __init__(self, url: str, coder: Path) -> None:
        self.url = url
        self.coder = coder


@pytest.fixture(scope="session")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Live]:
    base = tmp_path_factory.mktemp("hq")
    root = base / "projects"
    coder = make_world(root)
    settings = Settings(owner="", dev=True, roots=(root,), db=base / "missing.db")
    app = create_app(settings, Store([root]), DbReader(settings.db))
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield Live(f"http://127.0.0.1:{port}", coder)
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="session")
def playwright_ctx() -> Iterator[Any]:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def browser(playwright_ctx: Any) -> Iterator[Any]:
    try:
        b = playwright_ctx.chromium.launch(channel="chrome")
    except Exception:
        try:
            b = playwright_ctx.chromium.launch()
        except Exception as exc:
            pytest.skip(f"no usable Chromium for Playwright: {exc}")
    yield b
    b.close()

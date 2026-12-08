from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from spok1_web.app import build_store, create_app
from spok1_web.config import Settings
from spok1_web.db_reader import DbReader
from spok1_web.models import StoreLike
from spok1_web.transcripts import Store

from .builders import SID, make_world

OWNER = "owner@example.com"


def _client(tmp_path: Path) -> tuple[TestClient, Path]:
    root = tmp_path / "projects"
    coder = make_world(root)
    settings = Settings(owner=OWNER, roots=(root,), db=tmp_path / "missing.db")
    app = create_app(settings, build_store(settings), DbReader(settings.db))
    return TestClient(app, headers={"Tailscale-User-Login": OWNER}), coder


def test_real_store_satisfies_protocol(tmp_path: Path) -> None:
    store: StoreLike = Store([tmp_path])
    assert store.sessions() == [] and store.running() == []
    assert isinstance(build_store(Settings(owner=OWNER, roots=(tmp_path,))), Store)


def test_app_end_to_end_with_real_store(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    assert client.get("/").status_code == 200
    r = client.get("/agents")
    assert r.status_code == 200 and "Coder: slug" in r.text
    r = client.get(f"/agents/{SID}/aCoder")
    assert r.status_code == 200 and "working" in r.text
    assert client.get(f"/agents/{SID}/nope").status_code == 404
    for path in ("/projects", "/more"):
        assert client.get(path).status_code == 200

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spok1_web.app import create_app
from spok1_web.config import Settings
from spok1_web.db_reader import DbReader
from spok1_web.models import Agent, Event, Status

OWNER = "owner@example.com"
NOW = time.time()


def mk(
    id: str,
    parent: str | None = None,
    status: Status = "running",
    session: str = "s1",
    kind: str = "coder",
    project: str = "/work/alpha",
    depth: int = 0,
    updated: float | None = None,
    title: str | None = None,
) -> Agent:
    return Agent(
        id=id,
        session_id=session,
        parent_id=parent,
        kind=kind,
        title=title or f"{kind}: {id}",
        model="sonnet",
        status=status,
        started=NOW - 600,
        updated=updated if updated is not None else NOW - 5,
        turns=7,
        tokens=48_000,
        project_dir=project,
        depth=depth,
    )


class FakeStore:
    def __init__(
        self, agents: list[Agent] | None = None, events: dict[str, list[Event]] | None = None
    ) -> None:
        self.agents = agents or []
        self._events = events or {}

    def sessions(self, since: float | None = None, limit: int = 50) -> list[Agent]:
        roots = [a for a in self.agents if a.parent_id is None]
        if since is not None:
            roots = [a for a in roots if a.updated >= since]
        return sorted(roots, key=lambda a: a.updated, reverse=True)[:limit]

    def tree(self, session_id: str) -> list[Agent]:
        return [a for a in self.agents if a.session_id == session_id]

    def agent(self, session_id: str, agent_id: str) -> Agent | None:
        return next(
            (a for a in self.agents if a.session_id == session_id and a.id == agent_id), None
        )

    def events(
        self, session_id: str, agent_id: str, after: int = -1, limit: int = 500
    ) -> list[Event]:
        return [e for e in self._events.get(agent_id, []) if e.seq > after][:limit]

    def tail(self, session_id: str, agent_id: str, n: int = 200) -> list[Event]:
        return self._events.get(agent_id, [])[-n:]

    def running(self) -> list[Agent]:
        return [a for a in self.agents if a.status == "running"]


def ev(seq: int, text: str = "", kind: str = "text") -> Event:
    return Event(seq, NOW - 100 + seq, kind, text or f"line {seq}")  # type: ignore[arg-type]


@pytest.fixture
def agents() -> list[Agent]:
    return [
        mk("m", kind="manager", title="Track usage"),
        mk("c", parent="m", kind="coder", depth=1, title="coder: parse_date"),
        mk("t", parent="m", kind="tester", status="done", depth=1),
    ]


@pytest.fixture
def events() -> dict[str, list[Event]]:
    return {
        "c": [ev(0, "read the file"), ev(1, "Bash pytest -q", "tool"), ev(2, "all green")],
        "t": [ev(0, "tests pass"), ev(1, "done")],
    }


@pytest.fixture
def make_client(tmp_path: Path) -> Callable[..., TestClient]:
    def _make(
        store: FakeStore,
        dev: bool = False,
        owner: str = OWNER,
        db: Path | None = None,
        client: tuple[str, int] = ("testclient", 50000),
        headers: dict[str, str] | None = None,
    ) -> TestClient:
        settings = Settings(owner=owner, dev=dev, db=db or tmp_path / "missing.db")
        app = create_app(settings, store, DbReader(settings.db))
        h = {"Tailscale-User-Login": OWNER} if headers is None else headers
        return TestClient(app, client=client, headers=h)

    return _make


def make_db(path: Path, now: float = NOW) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE runs (id INTEGER PRIMARY KEY, job_id TEXT, project TEXT, started REAL,
          finished REAL, status TEXT, model TEXT, turns INTEGER, units INTEGER, cost_usd REAL, summary TEXT);
        CREATE TABLE alerts (id INTEGER PRIMARY KEY, project TEXT, priority TEXT, state TEXT);
        CREATE TABLE jobs (id TEXT, spec TEXT, next_run REAL, enabled INTEGER, done INTEGER);
        """
    )
    conn.executemany(
        "INSERT INTO runs(job_id,project,started,status,turns,units) VALUES('j','p',?,'ok',?,?)",
        [(now - 10, 5, 100), (now - 20, 3, 40), (now - 5 * 86400, 9, 999)],
    )
    conn.executemany(
        "INSERT INTO alerts(project,priority,state) VALUES('p',?,?)",
        [("P1", "open"), ("P2", "open"), ("P3", "open"), ("P1", "acked")],
    )
    conn.executemany(
        "INSERT INTO jobs VALUES(?,?,?,?,?)",
        [
            ("a", '{"name":"Daily report"}', now + 100, 1, 0),
            ("b", "{}", now + 50, 1, 0),
            ("c", "{}", now + 10, 0, 0),
            ("d", "{}", now + 200, 1, 1),
            ("e", "{}", now + 300, 1, 0),
            ("f", "{}", now + 400, 1, 0),
            ("g", "{}", now + 500, 1, 0),
        ],
    )
    conn.commit()
    conn.close()

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

from fastapi.testclient import TestClient

from spok1_web import sse
from spok1_web.models import Agent, Event

from .conftest import FakeStore, mk

Make = Callable[..., TestClient]


def parse(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for block in text.split("\n\n"):
        item: dict[str, str] = {}
        for line in block.splitlines():
            if line.startswith(":"):
                item["comment"] = line
            elif ": " in line:
                k, _, v = line.partition(": ")
                item[k] = v
        if item:
            out.append(item)
    return out


def finished(events: dict[str, list[Event]]) -> FakeStore:
    return FakeStore([mk("t", status="done", parent="m")], events)


def test_sse_emits_ids_and_ends(make_client: Make, events: dict[str, list[Event]]) -> None:
    r = make_client(finished({"t": events["c"]})).get("/agents/s1/t/stream")
    assert r.headers["content-type"].startswith("text/event-stream")
    msgs = [m for m in parse(r.text) if m.get("event") == "line"]
    assert [m["id"] for m in msgs] == ["0", "1", "2"]
    assert json.loads(msgs[0]["data"])["text"] == "read the file"
    assert parse(r.text)[-1]["event"] == "end"


def test_sse_resumes_from_last_event_id(make_client: Make, events: dict[str, list[Event]]) -> None:
    c = make_client(finished({"t": events["c"]}))
    r = c.get("/agents/s1/t/stream", headers={"Last-Event-ID": "1"})
    assert [m["id"] for m in parse(r.text) if m.get("event") == "line"] == ["2"]
    # header beats the ?after= fallback
    r = c.get("/agents/s1/t/stream?after=0", headers={"Last-Event-ID": "2"})
    assert [m for m in parse(r.text) if m.get("event") == "line"] == []
    # fallback works on its own
    r = c.get("/agents/s1/t/stream?after=0")
    assert [m["id"] for m in parse(r.text) if m.get("event") == "line"] == ["1", "2"]


def test_resume_point() -> None:
    assert sse.resume_point("5", "1") == 5
    assert sse.resume_point(None, "3") == 3
    assert sse.resume_point("junk", "4") == 4
    assert sse.resume_point(None, None) == -1


class Req:
    def __init__(self, disconnect_after: int) -> None:
        self.n = 0
        self.limit = disconnect_after

    async def is_disconnected(self) -> bool:
        self.n += 1
        return self.n > self.limit


class Growing(FakeStore):
    """A running agent that gains a line on every poll."""

    def __init__(self) -> None:
        super().__init__([mk("c")], {})
        self.count = 0

    def events(
        self, session_id: str, agent_id: str, after: int = -1, limit: int = 500
    ) -> list[Event]:
        from .conftest import ev

        self.count += 1
        return [ev(i) for i in range(self.count) if i > after]


def collect(gen: object) -> list[str]:
    async def run() -> list[str]:
        return [x async for x in gen]  # type: ignore[attr-defined]

    return asyncio.run(run())


def test_running_stream_no_repeats_and_stops_on_disconnect() -> None:
    store = Growing()
    out = collect(sse.stream(store, "s1", "c", -1, Req(4), poll=0.0))
    ids = [m["id"] for m in parse("".join(out)) if m.get("event") == "line"]
    assert ids == ["0", "1", "2", "3"]
    assert len(ids) == len(set(ids))


def test_heartbeat_comment() -> None:
    store = FakeStore([mk("c")], {})
    out = collect(sse.stream(store, "s1", "c", -1, Req(3), poll=0.0, heartbeat=0.0))
    assert any(x.startswith(": keep-alive") for x in out)


def test_status_event_on_change() -> None:
    class Changing(FakeStore):
        n = 0

        def agent(self, session_id: str, agent_id: str) -> Agent | None:
            self.n += 1
            return mk("c", parent="m", status="running" if self.n < 3 else "done")

    out = collect(sse.stream(Changing(), "s1", "c", -1, Req(10), poll=0.0))
    kinds = [m.get("event") for m in parse("".join(out))]
    assert "status" in kinds and kinds[-1] == "end"


def test_gone_agent_ends() -> None:
    out = collect(sse.stream(FakeStore(), "s1", "zz", -1, Req(5), poll=0.0))
    assert parse("".join(out))[-1]["event"] == "end"


def test_top_level_session_never_ends() -> None:
    store = FakeStore([mk("c", status="done")], {})  # parent_id None: a session, can resume
    out = collect(sse.stream(store, "s1", "c", -1, Req(6), poll=0.0))
    assert all(m.get("event") != "end" for m in parse("".join(out)))

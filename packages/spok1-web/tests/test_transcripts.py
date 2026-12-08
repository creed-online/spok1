from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from spok1_web.transcripts import Store, redact

T0 = 1_800_000_000.0
SID = "sess-1"
FAKE_ANT = "sk-ant-api03-ABCDEF1234567890abcdef"
FAKE_GH = "ghp_ABCDEFGHIJKLMNOP1234567890"
FAKE_PAT = "github_pat_11ABCDEFG0123456789_abcdefghij"
FAKE_HOOK = "https://discord.com/api/webhooks/123456/AbCdEfToken"
FAKE_OAUTH = "CLAUDE_CODE_OAUTH_TOKEN=oat01-zzzzzzzzzzzz"
FAKE_BEARER = "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
FAKE_KEY = "-----BEGIN RSA PRIVATE KEY-----\nMIIEfake\nlines\n-----END RSA PRIVATE KEY-----"
SECRETS = [
    "ABCDEF1234567890abcdef",
    "ABCDEFGHIJKLMNOP1234567890",
    "11ABCDEFG0123456789",
    "AbCdEfToken",
    "oat01-zzzz",
    "eyJhbGciOiJIUzI1NiJ9",
    "MIIEfake",
]


def iso(offset: float) -> str:
    return datetime.fromtimestamp(T0 + offset, UTC).isoformat().replace("+00:00", "Z")


def line(kind: str, offset: float, message: dict[str, Any] | None = None, **extra: Any) -> str:
    obj: dict[str, Any] = {
        "type": kind,
        "timestamp": iso(offset),
        "sessionId": SID,
        "cwd": "/w/proj",
    }
    if message is not None:
        obj["message"] = message
    obj.update(extra)
    return json.dumps(obj)


def user(offset: float, text: str) -> str:
    return line("user", offset, {"role": "user", "content": text})


def asst(offset: float, blocks: list[dict[str, Any]], mid: str = "", tokens: int = 10) -> str:
    msg: dict[str, Any] = {
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": blocks,
        "usage": {"input_tokens": tokens, "output_tokens": 1, "cache_read_input_tokens": 2},
    }
    if mid:
        msg["id"] = mid
    return line("assistant", offset, msg)


def launch(tid: str, desc: str) -> dict[str, Any]:
    return {"type": "tool_use", "id": tid, "name": "Agent", "input": {"description": desc}}


def result(offset: float, tid: str, text: str, is_error: bool = False) -> str:
    block = {"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}
    return line("user", offset, {"role": "user", "content": [block]})


def write(path: Path, lines: list[str], mtime: float | None = None, tail: str = "\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + tail, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def meta(path: Path, **kw: Any) -> None:
    path.with_suffix(".meta.json").write_text(json.dumps(kw), encoding="utf-8")


class Clock:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def world(tmp_path: Path) -> tuple[Store, Clock, Path]:
    root = tmp_path / "projects"
    proj = root / "proj"
    sub = proj / SID / "subagents"
    write(
        proj / f"{SID}.jsonl",
        [
            user(0, "You are the manager.\nplan things"),
            asst(
                1,
                [{"type": "thinking", "thinking": "SECRET THOUGHT"}, launch("tu_c", "Coder: slug")],
                "m1",
            ),
            asst(2, [launch("tu_r", "Review slug")], "m2"),
            asst(3, [{"type": "text", "text": "waiting"}], "m3"),
        ],
        T0 + 3,
    )
    write(
        sub / "agent-aCoder.jsonl",
        [
            user(10, "do the slug"),
            asst(11, [launch("tu_t", "Test slug")], "c1"),
            asst(12, [{"type": "text", "text": "done"}], "c2"),
        ],
        T0 + 12,
    )
    meta(
        sub / "agent-aCoder.jsonl",
        agentType="coder",
        description="Coder: slug",
        toolUseId="tu_c",
        spawnDepth=1,
        model="sonnet",
        finished=True,
    )
    write(
        sub / "agent-aTest.jsonl",
        [
            user(20, "test it"),
            asst(
                21,
                [{"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": "pytest"}}],
                "t1",
            ),
            result(22, "x", "boom", True),
        ],
        T0 + 22,
    )
    meta(
        sub / "agent-aTest.jsonl",
        agentType="tester",
        description="Test slug",
        toolUseId="tu_t",
        spawnDepth=2,
        model="haiku",
        finished=True,
    )
    write(
        sub / "agent-aRev.jsonl",
        [user(5, "review"), asst(6, [{"type": "text", "text": "looking"}], "r1")],
        T0 + 6,
    )
    meta(
        sub / "agent-aRev.jsonl",
        agentType="reviewer",
        description="Review slug",
        toolUseId="tu_r",
        spawnDepth=1,
        model="opus",
    )
    clock = Clock(T0 + 30)
    return Store([root], now=clock), clock, proj


def test_tree_order_and_parents(world: tuple[Store, Clock, Path]) -> None:
    store, _, _ = world
    tree = store.tree(SID)
    assert [a.id for a in tree] == [SID, "aRev", "aCoder", "aTest"]  # children by started, DFS
    by = {a.id: a for a in tree}
    assert by[SID].parent_id is None and by[SID].depth == 0
    assert by["aCoder"].parent_id == SID and by["aCoder"].depth == 1
    assert by["aTest"].parent_id == "aCoder" and by["aTest"].depth == 2
    assert by[SID].kind == "manager"
    assert by["aCoder"].kind == "coder" and by["aCoder"].title == "Coder: slug"
    assert by["aCoder"].model == "sonnet"  # from the transcript's claude-sonnet-5-5
    assert by["aRev"].model == "sonnet"
    assert by[SID].title == "You are the manager."
    assert store.agent(SID, "aTest") == by["aTest"]
    assert store.agent(SID, "nope") is None
    assert store.tree("missing") == []


def test_turns_tokens_and_dedupe(tmp_path: Path) -> None:
    root = tmp_path / "r"
    msg_a = asst(1, [{"type": "text", "text": "a"}], "same", tokens=10)
    msg_b = asst(
        1.1,
        [{"type": "tool_use", "id": "q", "name": "Read", "input": {"file_path": "/x"}}],
        "same",
        tokens=10,
    )
    write(root / "p" / f"{SID}.jsonl", [user(0, "hi"), msg_a, msg_b])
    s = Store([root], now=Clock(T0)).sessions()[0]
    assert s.turns == 1 and s.tokens == 13
    assert s.kind == "session"


def test_statuses(world: tuple[Store, Clock, Path]) -> None:
    store, clock, _ = world
    by = {a.id: a for a in store.tree(SID)}
    assert by["aCoder"].status == "done"
    assert by["aTest"].status == "failed"  # last tool_result was an error, no text after
    assert by["aRev"].status == "running"  # mtime 24s ago
    assert by[SID].status == "running"
    clock.t = T0 + 1000
    by = {a.id: a for a in store.tree(SID)}
    assert by["aRev"].status == "waiting"
    assert by[SID].status == "done"
    assert {a.id for a in store.running()} == {"aRev"}
    clock.t = T0 + 10 * 86400
    assert store.running() == []


def test_top_level_failed_on_api_error(tmp_path: Path) -> None:
    root = tmp_path / "r"
    err = line(
        "assistant",
        5,
        {"role": "assistant", "content": [{"type": "text", "text": "API Error: 529"}]},
        isApiErrorMessage=True,
    )
    write(root / "p" / f"{SID}.jsonl", [user(0, "go"), err])
    s = Store([root], now=Clock(T0 + 1000)).sessions()[0]
    assert s.status == "failed"
    ev = Store([root]).events(SID, SID)
    assert ev[-1].kind == "error" and "529" in ev[-1].text


def test_events_paging_and_kinds(world: tuple[Store, Clock, Path]) -> None:
    store, _, _ = world
    evs = store.events(SID, SID)
    assert [e.kind for e in evs] == ["user", "tool", "tool", "text"]
    assert evs[1].text == "Agent(Coder: slug)"
    assert all("SECRET THOUGHT" not in e.text for e in evs)
    assert [e.seq for e in evs] == sorted({e.seq for e in evs})
    page1 = store.events(SID, SID, limit=2)
    page2 = store.events(SID, SID, after=page1[-1].seq, limit=2)
    assert page1 + page2 == evs
    assert store.events(SID, SID, after=evs[-1].seq) == []
    t = store.events(SID, "aTest")
    assert [e.kind for e in t] == ["user", "tool", "error"]
    assert t[1].text == "Bash(pytest)"
    assert store.events(SID, "../evil") == []
    assert store.events("nope", "x") == []


def test_incremental_growth(world: tuple[Store, Clock, Path]) -> None:
    store, clock, proj = world
    path = proj / f"{SID}.jsonl"
    before = store.sessions()[0]
    assert before.turns == 3
    first = store.events(SID, SID)
    clock.t = T0 + 40
    with path.open("a", encoding="utf-8") as fh:
        fh.write(asst(39, [{"type": "text", "text": "more"}], "m4") + "\n")
        fh.write('{"type": "assistant", "timest')  # partial line still being written
    os.utime(path, (T0 + 39, T0 + 39))
    after = store.sessions()[0]
    assert after.turns == 4 and after.updated == pytest.approx(T0 + 39)
    new = store.events(SID, SID, after=first[-1].seq)
    assert [e.text for e in new] == ["more"]
    with path.open("a", encoding="utf-8") as fh:  # the writer finishes the line
        fh.write('amp": "x"}\n')
    os.utime(path, (T0 + 41, T0 + 41))
    assert store.sessions()[0].turns == 5  # the completed line now counts


def test_truncation_reparses(world: tuple[Store, Clock, Path]) -> None:
    store, _, proj = world
    assert store.sessions()[0].turns == 3
    write(proj / f"{SID}.jsonl", [user(0, "fresh")], T0 + 3.5)
    s = store.sessions()[0]
    assert s.turns == 0 and s.title == "fresh"


def test_sessions_order_since_limit(tmp_path: Path) -> None:
    root = tmp_path / "r"
    for i, name in enumerate(["a", "b", "c"]):
        write(root / "p" / f"{name}.jsonl", [user(i, f"prompt {name}")], T0 + i)
    store = Store([root, tmp_path / "missing-root"], now=Clock(T0 + 5))
    assert [s.id for s in store.sessions()] == ["c", "b", "a"]
    assert [s.id for s in store.sessions(limit=2)] == ["c", "b"]
    assert [s.id for s in store.sessions(since=T0 + 1)] == ["c", "b"]


def test_redaction_everywhere(tmp_path: Path) -> None:
    root = tmp_path / "r"
    secrets = f"{FAKE_ANT} {FAKE_GH} {FAKE_PAT} {FAKE_HOOK} {FAKE_OAUTH} {FAKE_BEARER}\n{FAKE_KEY}"
    write(
        root / "p" / f"{SID}.jsonl",
        [
            user(0, f"title {FAKE_ANT} here"),
            asst(
                1,
                [
                    {"type": "text", "text": secrets},
                    {
                        "type": "tool_use",
                        "id": "z",
                        "name": "Bash",
                        "input": {"command": f"curl -H 'Authorization: {FAKE_BEARER}' {FAKE_HOOK}"},
                    },
                ],
                "m",
            ),
            result(2, "z", f"{FAKE_OAUTH}\n{FAKE_KEY}"),
        ],
    )
    store = Store([root], now=Clock(T0))
    blob = " ".join(e.text for e in store.events(SID, SID)) + store.sessions()[0].title
    for s in [*SECRETS, FAKE_ANT, FAKE_GH, FAKE_PAT]:
        assert s not in blob, s
    assert "[redacted]" in blob
    assert redact("PRIVATE KEY -----BEGIN PRIVATE KEY-----\nabc") == "PRIVATE KEY [redacted]"


def test_event_text_capped(tmp_path: Path) -> None:
    root = tmp_path / "r"
    write(root / "p" / f"{SID}.jsonl", [user(0, "x" * 50_000)])
    store = Store([root])
    assert len(store.events(SID, SID)[0].text) == 2000
    assert len(store.sessions()[0].title) == 80


def test_junk_robustness(tmp_path: Path) -> None:
    root = tmp_path / "r"
    path = root / "p" / f"{SID}.jsonl"
    path.parent.mkdir(parents=True)
    good = asst(2, [{"type": "text", "text": "ok"}], "m")
    raw = b"\n".join(
        [
            b"not json",
            b"[1,2,3]",
            b'{"type": "weird", "message": 5}',
            b'{"type": "assistant", "message": {"content": 7, "usage": "x"}}',
            b'{"type": "user", "message": {"content": [1, "s", {"type": "tool_result", "content": [{"text": 3}]}]}}',
            b'{"type": "assistant", "timestamp": "garbage", "message": {"content": [{"type": "tool_use", "name": "Read", "input": []}]}}',
            b"\xff\xfe bad bytes",
            good.encode(),
            b'{"type": "assistant", "mess',
        ]
    )
    path.write_bytes(raw)
    meta_path = root / "p" / SID / "subagents" / "agent-aX.jsonl"
    meta_path.parent.mkdir(parents=True)
    meta_path.write_bytes(b"\xff\n")
    meta_path.with_suffix(".meta.json").write_text("{broken", encoding="utf-8")
    store = Store([root], now=Clock(T0))
    assert store.sessions()[0].turns == 3
    tree = store.tree(SID)
    assert [a.id for a in tree] == [SID, "aX"] and tree[1].parent_id == SID
    assert [e.text for e in store.events(SID, SID)][-1] == "ok"
    assert store.events(SID, "aX") == []
    assert store.running() is not None

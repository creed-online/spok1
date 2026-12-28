"""Synthetic Claude Code transcript builders shared by the store, app and phone tests."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


def make_world(root: Path, running: bool = True) -> Path:
    """A manager session with a coder (running tree: coder -> tester) under `root/proj`.

    Returns the path of the coder's transcript so tests can append to it.
    """
    now = datetime.now(UTC).timestamp()
    proj = root / "proj"
    sub = proj / SID / "subagents"

    def at(offset: float) -> float:
        return now - 60 + offset

    def t(offset: float) -> str:
        return datetime.fromtimestamp(at(offset), UTC).isoformat().replace("+00:00", "Z")

    def ln(kind: str, offset: float, message: dict[str, Any]) -> str:
        return json.dumps(
            {
                "type": kind,
                "timestamp": t(offset),
                "sessionId": SID,
                "cwd": "/w/proj",
                "message": message,
            }
        )

    def u(offset: float, text: str) -> str:
        return ln("user", offset, {"role": "user", "content": text})

    def a(offset: float, blocks: list[dict[str, Any]], mid: str) -> str:
        msg = {
            "role": "assistant",
            "id": mid,
            "model": "claude-sonnet-5-5",
            "content": blocks,
            "usage": {"input_tokens": 120, "output_tokens": 30},
        }
        return ln("assistant", offset, msg)

    def tx(s: str) -> list[dict[str, Any]]:
        return [{"type": "text", "text": s}]

    write(
        proj / f"{SID}.jsonl",
        [
            u(0, "You are the manager.\nShip the thing"),
            a(1, [launch("tu_c", "Coder: slug")], "m1"),
            a(2, tx("waiting on the coder"), "m2"),
        ],
        now - 1,
    )
    coder = sub / "agent-aCoder.jsonl"
    write(
        coder,
        [
            u(10, "do the slug"),
            a(11, [launch("tu_t", "Test slug")], "c1"),
            a(12, tx("working"), "c2"),
        ],
        now - 1 if running else now - 3600,
    )
    meta(
        coder,
        agentType="coder",
        description="Coder: slug",
        toolUseId="tu_c",
        spawnDepth=1,
        model="sonnet",
    )
    tester = sub / "agent-aTest.jsonl"
    write(tester, [u(20, "test it"), a(21, tx("running pytest"), "t1")], now - 1)
    meta(
        tester,
        agentType="tester",
        description="Test slug",
        toolUseId="tu_t",
        spawnDepth=2,
        model="haiku",
    )
    return coder


def append_text(path: Path, text: str, n: int) -> None:
    """Append one assistant text line (unique message id `n`) to a transcript."""
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    obj = {
        "type": "assistant",
        "timestamp": now,
        "sessionId": SID,
        "cwd": "/w/proj",
        "message": {
            "role": "assistant",
            "id": f"app{n}",
            "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj) + "\n")

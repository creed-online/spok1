"""Shared shapes between the web app and the transcript store.

The store is implemented in `spok1_web.transcripts`; the pages only know this Protocol,
so tests can use a small fake.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

Status = Literal["running", "waiting", "done", "failed"]
EventKind = Literal["text", "tool", "result", "user", "error"]


@dataclass(frozen=True)
class Agent:
    id: str
    session_id: str
    parent_id: str | None
    kind: str
    title: str
    model: str
    status: Status
    started: float
    updated: float
    turns: int
    tokens: int
    project_dir: str
    depth: int


@dataclass(frozen=True)
class Event:
    seq: int
    ts: float
    kind: EventKind
    text: str


class StoreLike(Protocol):
    def sessions(self, since: float | None = None, limit: int = 50) -> list[Agent]: ...

    def tree(self, session_id: str) -> list[Agent]: ...

    def agent(self, session_id: str, agent_id: str) -> Agent | None: ...

    def events(
        self, session_id: str, agent_id: str, after: int = -1, limit: int = 500
    ) -> list[Event]: ...

    def tail(self, session_id: str, agent_id: str, n: int = 200) -> list[Event]: ...

    def running(self) -> list[Agent]: ...

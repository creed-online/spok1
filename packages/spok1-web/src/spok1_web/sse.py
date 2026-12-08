"""Server-sent events for one agent's log: resumable, heartbeat, stops on disconnect."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Protocol

from starlette.concurrency import run_in_threadpool

from spok1_web.models import Agent, StoreLike
from spok1_web.viewmodels import STATUS_LABEL, event_view

HEARTBEAT_SECS = 15.0
POLL_SECS = 1.0


class _Disconnectable(Protocol):
    async def is_disconnected(self) -> bool: ...


def resume_point(last_event_id: str | None, after: str | None) -> int:
    """Last-Event-ID wins (the browser sends it on reconnect); `?after=` is the fallback."""
    for raw in (last_event_id, after):
        if raw is None:
            continue
        try:
            return int(raw.strip())
        except ValueError:
            continue
    return -1


def _msg(event: str, data: object, seq: int | None = None) -> str:
    head = f"id: {seq}\n" if seq is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _status_payload(a: Agent) -> dict[str, object]:
    return {
        "status": a.status,
        "label": STATUS_LABEL[a.status],
        "turns": a.turns,
        "tokens": a.tokens,
    }


async def stream(
    store: StoreLike,
    session_id: str,
    agent_id: str,
    after: int,
    request: _Disconnectable,
    poll: float = POLL_SECS,
    heartbeat: float = HEARTBEAT_SECS,
) -> AsyncIterator[str]:
    """Yield SSE text. Ends with an `end` event once a finished agent has nothing more to say."""
    last = after
    last_status: tuple[str, int, int] | None = None
    last_beat = time.monotonic()
    yield "retry: 3000\n\n"
    while True:
        if await request.is_disconnected():
            return
        events = await run_in_threadpool(store.events, session_id, agent_id, last, 500)
        for e in events:
            if e.seq <= last:
                continue
            last = e.seq
            v = event_view(e)
            yield _msg(
                "line",
                {"seq": v.seq, "t": v.time, "k": v.kind, "cls": v.cls, "text": v.text},
                v.seq,
            )
            last_beat = time.monotonic()
        agent = await run_in_threadpool(store.agent, session_id, agent_id)
        if agent is None:
            yield _msg("end", {"reason": "gone"})
            return
        state = (agent.status, agent.turns, agent.tokens)
        if state != last_status:
            if last_status is not None:
                yield _msg("status", _status_payload(agent))
            last_status = state
            last_beat = time.monotonic()
        # a top-level session is never "over": it can be resumed, so it keeps streaming
        if not events and agent.parent_id is not None and agent.status in ("done", "failed"):
            yield _msg("end", {"reason": agent.status})
            return
        if time.monotonic() - last_beat >= heartbeat:
            yield ": keep-alive\n\n"
            last_beat = time.monotonic()
        if not events:
            await asyncio.sleep(poll)

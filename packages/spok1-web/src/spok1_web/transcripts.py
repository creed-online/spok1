"""Read-only reader for Claude Code transcript files (HQ phase H1).

Turns `<root>/<project>/<session>.jsonl` plus `<session>/subagents/agent-<id>.jsonl` files
into an agent tree and redacted log events. Nothing here writes to disk.

Memory: per-file summaries are cached by path and extended incrementally from the last
fully-read byte offset; events are streamed from the file on demand and never cached.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from spok1_guard.audit import redact as _guard_redact
from spok1_web.models import Agent, Event, EventKind, Status

MAX_EVENT_CHARS = 2000
_SEQ_STRIDE = 100  # seq = line_no * stride + block index, so several blocks per line stay unique
_PRE_REDACT_CAP = 20_000
_AGENT_TOOLS = frozenset({"Agent", "Task"})

_EXTRA_REDACT = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
    ),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]+"),
    re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{6,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{6,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{6,}"),
    re.compile(r"CLAUDE_CODE_OAUTH_TOKEN\s*[=:]\s*\S+"),
    re.compile(r"https?://[\w.\-]*(?:discord|discordapp)\.com/api(?:/v\d+)?/webhooks/\S+"),
    re.compile(r"https://hooks\.slack\.com/services/\S+"),
)


def redact(text: str) -> str:
    """Guard's redactor plus transcript-specific patterns."""
    for pattern in _EXTRA_REDACT:
        text = pattern.sub("[redacted]", text)
    return _guard_redact(text)


def _clean(text: str, limit: int = MAX_EVENT_CHARS) -> str:
    return redact(text[:_PRE_REDACT_CAP])[:limit]


# ── parsing helpers ─────────────────────────────────────────────────────────


def _ts(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def _short_model(raw: str) -> str:
    low = raw.lower()
    for name in ("opus", "sonnet", "haiku", "fable"):
        if name in low:
            return name
    return raw


def _loads(raw: bytes) -> dict[str, Any] | None:
    try:
        obj = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _get(obj: object, key: str) -> Any:
    """`obj[key]` if obj is a dict, else None (typed Any so strict mode stays quiet)."""
    if isinstance(obj, dict):
        return obj.get(key)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return None


def _blocks(message: object) -> list[dict[str, Any]]:
    """`message.content` as a list of block dicts (a bare string becomes one text block)."""
    content = _get(message, "content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict)]  # pyright: ignore[reportUnknownVariableType]


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in cast("list[Any]", content):
            text = _get(item, "text")
            if isinstance(text, str):
                parts.append(text)
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


_SUMMARY_KEYS = (
    "command",
    "file_path",
    "notebook_path",
    "url",
    "query",
    "pattern",
    "path",
    "description",
    "prompt",
)


def _tool_summary(block: dict[str, Any]) -> str:
    name = str(block.get("name") or "tool")
    raw: Any = block.get("input")
    arg = ""
    if isinstance(raw, dict):
        inp: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
        for key in _SUMMARY_KEYS:
            if key in inp:
                arg = str(inp[key])
                break
        else:
            arg = json.dumps(inp, sort_keys=True, default=str) if inp else ""
    arg = " ".join(arg.split())
    return _clean(f"{name}({arg})")


def _is_api_error(obj: dict[str, Any]) -> bool:
    if obj.get("isApiErrorMessage") is True:
        return True
    if obj.get("type") == "system":
        return obj.get("subtype") == "api_error" or obj.get("level") == "error"
    return False


def _usage_tokens(message: object) -> int:
    usage = _get(message, "usage")
    total = 0
    for key in (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ):
        val = _get(usage, key)
        if isinstance(val, int) and not isinstance(val, bool):
            total += val
    return total


def _iter_lines(path: Path, offset: int = 0) -> Iterator[tuple[int, bytes]]:
    """Yield (byte offset after the line, raw line) for newline-terminated lines only."""
    try:
        with path.open("rb") as fh:
            fh.seek(offset)
            pos = offset
            for raw in fh:
                if not raw.endswith(b"\n"):
                    return  # partial last line: the writer hasn't finished it
                pos += len(raw)
                yield pos, raw
    except OSError:
        return


def _count_newlines(fh: Any, begin: int, upto: int) -> int:
    """Number of newlines in bytes [begin, upto) of an open binary file."""
    fh.seek(begin)
    left, total = upto - begin, 0
    while left > 0:
        buf = fh.read(min(left, 1 << 22))
        if not buf:
            break
        total += buf.count(b"\n")
        left -= len(buf)
    return total


@dataclass
class _Summary:
    size: int = -1
    mtime: float = -1.0
    offset: int = 0
    line_no: int = 0
    session_id: str = ""
    cwd: str = ""
    first_ts: float | None = None
    last_ts: float | None = None
    turns: int = 0
    tokens: int = 0
    last_msg_id: str = ""
    last_msg_tokens: int = 0
    model: str = ""
    first_prompt: str | None = None
    launch_ids: set[str] = field(default_factory=lambda: set[str]())
    last_result_error: bool = False
    text_after_result: bool = False
    last_api_error: bool = False

    def feed(self, obj: dict[str, Any]) -> None:
        ts = _ts(obj.get("timestamp"))
        if ts is not None:
            if self.first_ts is None:
                self.first_ts = ts
            self.last_ts = ts
        if not self.session_id and isinstance(obj.get("sessionId"), str):
            self.session_id = obj["sessionId"]
        if not self.cwd and isinstance(obj.get("cwd"), str):
            self.cwd = obj["cwd"]
        kind = obj.get("type")
        message: Any = obj.get("message")
        if kind == "assistant":
            self._assistant(obj, message)
        elif kind == "user":
            self._user(obj, message)
        elif kind == "system" and _is_api_error(obj):
            self.last_api_error = True

    def _assistant(self, obj: dict[str, Any], message: Any) -> None:
        self.last_api_error = _is_api_error(obj)
        tokens = _usage_tokens(message)
        msg_id = _get(message, "id")
        if isinstance(msg_id, str) and msg_id and msg_id == self.last_msg_id:
            self.tokens += tokens - self.last_msg_tokens  # same message, one line per block
        else:
            self.turns += 1
            self.tokens += tokens
        self.last_msg_id = msg_id if isinstance(msg_id, str) else ""
        self.last_msg_tokens = tokens
        model = _get(message, "model")
        if isinstance(model, str) and model and not model.startswith("<"):
            self.model = model
        for block in _blocks(message):
            btype = block.get("type")
            if btype == "text" and str(block.get("text") or "").strip():
                self.text_after_result = True
            elif btype == "tool_use" and block.get("name") in _AGENT_TOOLS:
                bid = block.get("id")
                if isinstance(bid, str):
                    self.launch_ids.add(bid)

    def _user(self, obj: dict[str, Any], message: Any) -> None:
        blocks = _blocks(message)
        for block in blocks:
            if block.get("type") == "tool_result":
                self.last_result_error = block.get("is_error") is True
                self.text_after_result = False
        if self.first_prompt is None and obj.get("isMeta") is not True:
            for block in blocks:
                text = block.get("text")
                if block.get("type") == "text" and isinstance(text, str) and text.strip():
                    self.first_prompt = text
                    break

    def failed(self) -> bool:
        return self.last_api_error or (self.last_result_error and not self.text_after_result)


def _events_for(obj: dict[str, Any], line_no: int, fallback_ts: float) -> list[Event]:
    ts = _ts(obj.get("timestamp")) or fallback_ts
    kind = obj.get("type")
    base = line_no * _SEQ_STRIDE
    out: list[Event] = []

    def add(ekind: EventKind, text: str) -> None:
        out.append(Event(base + min(len(out), _SEQ_STRIDE - 1), ts, ekind, text))

    if kind == "system":
        if _is_api_error(obj):
            add("error", _clean(str(obj.get("content") or obj.get("subtype") or "error")))
        return out
    if kind not in ("assistant", "user"):
        return out
    message: Any = obj.get("message")
    api_error = kind == "assistant" and _is_api_error(obj)
    for block in _blocks(message):
        btype = block.get("type")
        if btype == "text":
            text = str(block.get("text") or "")
            if not text.strip():
                continue
            if api_error:
                add("error", _clean(text))
            else:
                add("text" if kind == "assistant" else "user", _clean(text))
        elif btype == "tool_use":
            add("tool", _tool_summary(block))
        elif btype == "tool_result":
            text = _result_text(block.get("content"))
            add("error" if block.get("is_error") is True else "result", _clean(text))
        # `thinking` and anything unknown: never shown
    return out


# ── store ───────────────────────────────────────────────────────────────────

_INDEX_EVERY = 1024
_WAITING_HORIZON = 24 * 3600.0  # running(): ignore sessions untouched for longer than this


class Store:
    def __init__(
        self,
        roots: Sequence[Path],
        *,
        active_window: float = 120.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._roots = [Path(r) for r in roots]
        self._window = active_window
        self._now = now
        self._cache: dict[str, _Summary] = {}
        self._counts: dict[str, tuple[int, int]] = {}  # path -> (offset, newlines before it)
        self._index: dict[str, list[int]] = {}  # path -> byte offset of every 1024th line
        self._lock = threading.RLock()

    # -- discovery

    def _session_files(self) -> list[tuple[float, Path]]:
        found: list[tuple[float, Path]] = []
        for root in self._roots:
            try:
                projects = list(os.scandir(root))
            except OSError:
                continue
            for proj in projects:
                try:
                    if not proj.is_dir():
                        continue
                    for entry in os.scandir(proj.path):
                        if entry.name.endswith(".jsonl") and entry.is_file():
                            found.append((entry.stat().st_mtime, Path(entry.path)))
                except OSError:
                    continue
        return found

    def _session_path(self, session_id: str) -> Path | None:
        if not session_id or "/" in session_id or "\\" in session_id or session_id.startswith("."):
            return None
        for root in self._roots:
            try:
                for proj in os.scandir(root):
                    cand = Path(proj.path) / f"{session_id}.jsonl"
                    if cand.is_file():
                        return cand
            except OSError:
                continue
        return None

    @staticmethod
    def _sub_files(session_path: Path) -> list[Path]:
        sub = session_path.with_suffix("") / "subagents"
        try:
            return sorted(
                p for p in sub.glob("agent-*.jsonl") if p.is_file() and len(p.stem) > len("agent-")
            )
        except OSError:
            return []

    # -- summaries

    def _summary(self, path: Path) -> _Summary | None:
        try:
            st = path.stat()
        except OSError:
            return None
        key = str(path)
        with self._lock:
            summ = self._cache.get(key)
            if summ is not None and summ.size == st.st_size and summ.mtime == st.st_mtime:
                return summ
            if summ is None or st.st_size < summ.offset:
                summ = _Summary()  # new or truncated/rewritten: start over
                self._cache[key] = summ
            for pos, raw in _iter_lines(path, summ.offset):
                obj = _loads(raw)
                if obj is not None:
                    summ.feed(obj)
                summ.line_no += 1
                summ.offset = pos
            summ.size, summ.mtime = st.st_size, st.st_mtime
            return summ

    @staticmethod
    def _meta(path: Path) -> dict[str, Any]:
        meta_path = path.with_name(path.stem + ".meta.json")
        try:
            obj: Any = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            return {}
        return obj if isinstance(obj, dict) else {}  # pyright: ignore[reportUnknownVariableType]

    # -- building agents

    def _top_agent(self, path: Path, summ: _Summary) -> Agent:
        mtime = summ.mtime
        updated = summ.last_ts if summ.last_ts is not None else mtime
        status: Status
        if self._now() - updated <= self._window:
            status = "running"
        else:
            status = "failed" if summ.last_api_error else "done"
        prompt = summ.first_prompt or ""
        first_line = next((ln.strip() for ln in prompt.splitlines() if ln.strip()), "")
        is_manager = "manager" in Path(summ.cwd.replace("\\", "/")).name.lower() or bool(
            re.match(r"(?i)\s*you are the manager\b", prompt)
        )
        sid = path.stem
        return Agent(
            id=sid,
            session_id=sid,
            parent_id=None,
            kind="manager" if is_manager else "session",
            title=_clean(first_line, 80),
            model=_short_model(summ.model) if summ.model else "",
            status=status,
            started=summ.first_ts if summ.first_ts is not None else mtime,
            updated=updated,
            turns=summ.turns,
            tokens=summ.tokens,
            project_dir=summ.cwd,
            depth=0,
        )

    def _sub_agent(
        self, session_id: str, path: Path, summ: _Summary, parent_id: str, depth: int
    ) -> Agent:
        meta = self._meta(path)
        mtime = summ.mtime
        status: Status
        if meta.get("finished") is True:
            status = "failed" if summ.failed() else "done"
        elif self._now() - mtime <= self._window:
            status = "running"
        else:
            status = "waiting"
        raw_model = summ.model or str(meta.get("model") or "")
        title = str(meta.get("description") or "") or (summ.first_prompt or "").strip()
        return Agent(
            id=path.stem[len("agent-") :],
            session_id=session_id,
            parent_id=parent_id,
            kind=str(meta.get("agentType") or "agent"),
            title=_clean(" ".join(title.split()), 200),
            model=_short_model(raw_model),
            status=status,
            started=summ.first_ts if summ.first_ts is not None else mtime,
            updated=summ.last_ts if summ.last_ts is not None else mtime,
            turns=summ.turns,
            tokens=summ.tokens,
            project_dir=summ.cwd,
            depth=depth,
        )

    def _build_tree(self, session_path: Path) -> list[Agent]:
        top_sum = self._summary(session_path)
        if top_sum is None:
            return []
        sid = session_path.stem
        top = self._top_agent(session_path, top_sum)
        subs: list[tuple[Path, _Summary]] = []
        for p in self._sub_files(session_path):
            s = self._summary(p)
            if s is not None:
                subs.append((p, s))
        # who launched what: tool_use id -> id of the transcript that contains it
        owner: dict[str, str] = {tid: sid for tid in top_sum.launch_ids}
        for p, s in subs:
            for tid in s.launch_ids:
                owner.setdefault(tid, p.stem[len("agent-") :])
        parent_of: dict[str, str] = {}
        for p, _ in subs:
            aid = p.stem[len("agent-") :]
            parent = owner.get(str(self._meta(p).get("toolUseId") or ""), sid)
            parent_of[aid] = parent if parent != aid else sid
        # break cycles by re-attaching to the session
        for aid in parent_of:
            seen = {aid}
            cur = parent_of[aid]
            while cur != sid and cur in parent_of:
                if cur in seen:
                    parent_of[aid] = sid
                    break
                seen.add(cur)
                cur = parent_of[cur]
        children: dict[str, list[Agent]] = {}
        by_id = {p.stem[len("agent-") :]: (p, s) for p, s in subs}

        def depth_of(aid: str) -> int:
            d, cur = 1, parent_of[aid]
            while cur != sid:
                d += 1
                cur = parent_of[cur]
            return d

        for aid, (p, s) in by_id.items():
            agent = self._sub_agent(sid, p, s, parent_of[aid], depth_of(aid))
            children.setdefault(parent_of[aid], []).append(agent)
        for kids in children.values():
            kids.sort(key=lambda a: (a.started, a.id))
        out: list[Agent] = [top]

        def walk(pid: str) -> None:
            for kid in children.get(pid, []):
                out.append(kid)
                walk(kid.id)

        walk(sid)
        return out

    # -- public API

    def sessions(self, since: float | None = None, limit: int = 50) -> list[Agent]:
        files = sorted(self._session_files(), key=lambda t: t[0], reverse=True)
        if since is not None:
            files = [f for f in files if f[0] >= since]
        out: list[Agent] = []
        for _, path in files[: max(limit, 0)]:
            summ = self._summary(path)
            if summ is not None:
                out.append(self._top_agent(path, summ))
        out.sort(key=lambda a: a.updated, reverse=True)
        return out

    def tree(self, session_id: str) -> list[Agent]:
        path = self._session_path(session_id)
        return self._build_tree(path) if path else []

    def agent(self, session_id: str, agent_id: str) -> Agent | None:
        for a in self.tree(session_id):
            if a.id == agent_id:
                return a
        return None

    def _agent_path(self, session_id: str, agent_id: str) -> Path | None:
        spath = self._session_path(session_id)
        if spath is None:
            return None
        if agent_id == session_id:
            return spath
        if not re.fullmatch(r"[\w\-]+", agent_id):
            return None
        cand = spath.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
        return cand if cand.is_file() else None

    def events(
        self, session_id: str, agent_id: str, after: int = -1, limit: int = 500
    ) -> list[Event]:
        path = self._agent_path(session_id, agent_id)
        if path is None or limit <= 0:
            return []
        try:
            fallback = path.stat().st_mtime
        except OSError:
            return []
        first_line = max(after, 0) // _SEQ_STRIDE  # lines before this can't hold seq > after
        out: list[Event] = []
        for line_no, raw in self._scan(path, first_line):
            obj = _loads(raw)
            if obj is None:
                continue
            for ev in _events_for(obj, line_no, fallback):
                if ev.seq > after:
                    out.append(ev)
                    if len(out) >= limit:
                        return out
        return out

    def _scan(self, path: Path, first_line: int) -> Iterator[tuple[int, bytes]]:
        """Yield (line number, raw line) from about `first_line` on, seeking via a sparse index."""
        key = str(path)
        try:
            size = path.stat().st_size
        except OSError:
            return
        with self._lock:
            idx = self._index.setdefault(key, [0])
            if idx[-1] > size:  # truncated or rewritten
                idx[:] = [0]
            k = min(first_line // _INDEX_EVERY, len(idx) - 1)
            line_no, offset = k * _INDEX_EVERY, idx[k]
        for pos, raw in _iter_lines(path, offset):
            yield line_no, raw
            line_no += 1
            if line_no % _INDEX_EVERY == 0:
                with self._lock:
                    if line_no // _INDEX_EVERY == len(idx):
                        idx.append(pos)

    def _newlines_before(self, key: str, fh: Any, start: int) -> int:
        """Newlines in [0, start), counted incrementally (the cache only moves forward)."""
        with self._lock:
            pos, total = self._counts.get(key, (0, 0))
            if pos > start:
                pos, total = 0, 0
            total += _count_newlines(fh, pos, start)
            self._counts[key] = (start, total)
            return total

    def tail(self, session_id: str, agent_id: str, n: int = 200) -> list[Event]:
        """The last `n` events (oldest first), read from the end of the file."""
        path = self._agent_path(session_id, agent_id)
        if path is None or n <= 0:
            return []
        try:
            fallback = path.stat().st_mtime
            size = path.stat().st_size
        except OSError:
            return []
        key = str(path)
        window = 4 << 20
        while True:
            start = max(0, size - window)
            try:
                with path.open("rb") as fh:
                    fh.seek(start)
                    chunk = fh.read(size - start)
                    before = self._newlines_before(key, fh, start) if start else 0
            except OSError:
                return []
            end = chunk.rfind(b"\n") + 1  # drop a partial last line
            lines = chunk[:end].split(b"\n")[:-1]
            skip = 1 if start else 0  # a window starting mid-file begins with a cut-off line
            events: list[Event] = []
            for i in range(len(lines) - 1, skip - 1, -1):  # newest first, stop once enough
                obj = _loads(lines[i])
                if obj is not None:
                    events[:0] = _events_for(obj, before + i, fallback)
                if len(events) >= n:
                    return events[-n:]
            if start == 0:
                return events
            window *= 4

    def running(self) -> list[Agent]:
        horizon = self._now() - _WAITING_HORIZON
        out: list[Agent] = []
        for mtime, path in sorted(self._session_files(), key=lambda t: t[0], reverse=True):
            if mtime < horizon:
                break
            out.extend(a for a in self._build_tree(path) if a.status in ("running", "waiting"))
        return out

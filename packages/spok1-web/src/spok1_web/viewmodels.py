"""Turn store data into what the templates show: plain words, short numbers, tree layout."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePath
from urllib.parse import quote

from spok1_web.models import Agent, Event, Status

STATUS_CLASS: dict[Status, str] = {
    "running": "run",
    "waiting": "wait",
    "done": "ok",
    "failed": "fail",
}
DASH = "\N{EN DASH}"  # written as an escape: ruff flags the literal character (RUF001)

STATUS_LABEL: dict[Status, str] = {
    "running": "working",
    "waiting": "waiting",
    "done": "done",
    "failed": "failed",
}
STATUS_VAR: dict[Status, str] = {
    "running": "--ult",
    "waiting": "--idle",
    "done": "--ink",
    "failed": "--ver",
}
GLYPHS = {
    "manager": "hub",
    "coder": "code",
    "tester": "check",
    "reviewer": "eye",
    "librarian": "stack",
}


def agent_url(a: Agent) -> str:
    return f"/agents/{quote(a.session_id, safe='')}/{quote(a.id, safe='')}"


def stream_url(a: Agent) -> str:
    return agent_url(a) + "/stream"


def fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{round(n / 1000)}k"
    return str(n)


def fmt_duration(secs: float) -> str:
    s = max(0, int(secs))
    if s < 60:
        return f"{s}s" if s else DASH
    if s < 3600:
        return f"{s // 60}m"
    h, m = divmod(s // 60, 60)
    return f"{h}h {m:02d}m" if m else f"{h}h"


def clock(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().strftime("%H:%M")


def clock_secs(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().strftime("%H:%M:%S")


def when(ts: float, now: float) -> str:
    dt = datetime.fromtimestamp(ts).astimezone()
    today = datetime.fromtimestamp(now).astimezone().date()
    if dt.date() == today:
        return f"Today {dt:%H:%M}"
    if (today - dt.date()).days == 1:
        return f"Yesterday {dt:%H:%M}"
    return f"{dt:%a %d %b} {dt:%H:%M}"


def project_name(project_dir: str) -> str:
    if not project_dir:
        return "No project"
    name = PurePath(project_dir.replace("\\", "/")).name
    return name or project_dir


@dataclass(frozen=True)
class AgentView:
    id: str
    session_id: str
    title: str
    kind: str
    model: str
    status: Status
    status_class: str
    status_label: str
    status_var: str
    turns: int
    tokens_text: str
    time_text: str
    depth: int
    url: str
    started_text: str


def view(a: Agent, now: float) -> AgentView:
    end = now if a.status in ("running", "waiting") else a.updated
    return AgentView(
        id=a.id,
        session_id=a.session_id,
        title=a.title or a.kind or a.id,
        kind=a.kind,
        model=a.model,
        status=a.status,
        status_class=STATUS_CLASS[a.status],
        status_label=STATUS_LABEL[a.status],
        status_var=STATUS_VAR[a.status],
        turns=a.turns,
        tokens_text=fmt_tokens(a.tokens),
        time_text=fmt_duration(end - a.started) if a.status != "waiting" else DASH,
        depth=a.depth,
        url=agent_url(a),
        started_text=when(a.started, now),
    )


@dataclass
class Node:
    agent: AgentView
    children: list[Node] = field(default_factory=lambda: list[Node]())


def build_forest(agents: list[Agent], now: float) -> list[Node]:
    nodes = {a.id: Node(view(a, now)) for a in agents}
    roots: list[Node] = []
    for a in sorted(agents, key=lambda x: x.started):
        node = nodes[a.id]
        parent = nodes.get(a.parent_id) if a.parent_id else None
        if parent is not None and parent is not node:
            parent.children.append(node)
        else:
            roots.append(node)
    return roots


def flatten(forest: list[Node]) -> list[tuple[AgentView, int]]:
    out: list[tuple[AgentView, int]] = []

    def walk(n: Node, d: int) -> None:
        out.append((n.agent, d))
        for c in n.children:
            walk(c, d + 1)

    for r in forest:
        walk(r, 0)
    return out


GRID_W = 128
GRID_BASE = 24  # a tile (12) plus its label
GRID_ROW = 30  # distance between depth levels, in grid units


def layout(forest: list[Node]) -> dict[str, object]:
    """Positions (percent of the stage) for the pixel-tile tree: leaves evenly spread."""
    flat = flatten(forest)
    max_depth = max((d for _, d in flat), default=0)
    gh = GRID_BASE + GRID_ROW * max_depth  # grid height in tile units; the stage keeps 128:gh
    leaves = [0]
    xs: dict[str, float] = {}
    edges: list[list[str]] = []
    n_leaves = sum(1 for _ in _leaves(forest)) or 1

    def place(n: Node) -> float:
        if not n.children:
            x = (leaves[0] + 0.5) * 100 / n_leaves
            leaves[0] += 1
        else:
            cx = [place(c) for c in n.children]
            x = sum(cx) / len(cx)
            edges.extend([n.agent.id, c.agent.id] for c in n.children)
        xs[n.agent.id] = x
        return x

    for r in forest:
        place(r)
    nodes = [
        {
            "id": a.id,
            "title": a.title,
            "model": a.model,
            "status": a.status,
            "glyph": GLYPHS.get(a.kind, "hub" if d == 0 else "code"),
            "x": round(xs[a.id], 1),
            "y": d * GRID_ROW,
            "url": a.url,
        }
        for a, d in flat
    ]
    return {"nodes": nodes, "edges": edges, "gw": GRID_W, "gh": gh}


def _leaves(forest: list[Node]) -> list[Node]:
    out: list[Node] = []
    for n in forest:
        if n.children:
            out.extend(_leaves(n.children))
        else:
            out.append(n)
    return out


@dataclass(frozen=True)
class Group:
    session_id: str
    title: str
    status: Status
    status_class: str
    status_var: str
    project: str
    started_text: str
    root_url: str
    forest: list[Node]
    rows: list[tuple[AgentView, int]]
    layout: dict[str, object]
    count: int


def group_status(agents: list[Agent]) -> Status:
    states = {a.status for a in agents}
    for s in ("running", "waiting", "failed"):
        if s in states:
            return s  # type: ignore[return-value]
    return "done"


def make_group(agents: list[Agent], now: float) -> Group | None:
    if not agents:
        return None
    forest = build_forest(agents, now)
    root = forest[0].agent
    st = group_status(agents)
    return Group(
        session_id=root.session_id,
        title=root.title,
        status=st,
        status_class=STATUS_CLASS[st],
        status_var=STATUS_VAR[st],
        project=project_name(agents[0].project_dir),
        started_text=root.started_text,
        root_url=root.url,
        forest=forest,
        rows=flatten(forest),
        layout=layout(forest),
        count=len(agents),
    )


@dataclass(frozen=True)
class EventView:
    seq: int
    time: str
    kind: str
    text: str
    cls: str


def event_view(e: Event) -> EventView:
    cls = {"user": "you", "error": "err", "tool": "tool"}.get(e.kind, "")
    return EventView(e.seq, clock(e.ts), e.kind, e.text, cls)


@dataclass(frozen=True)
class Project:
    dir: str
    name: str
    running: int
    sessions: int
    updated: float = 0.0


def projects_from(sessions: list[Agent], running: list[Agent]) -> list[Project]:
    """Group by project_dir, most recently active first."""
    info: dict[str, list[float | int]] = {}
    for a in sessions:
        d = info.setdefault(a.project_dir, [0.0, 0, 0])
        d[0] = max(float(d[0]), a.updated)
        d[1] = int(d[1]) + 1
    for a in running:
        d = info.setdefault(a.project_dir, [0.0, 0, 0])
        d[0] = max(float(d[0]), a.updated)
        d[2] = int(d[2]) + 1
    out = [Project(k, project_name(k), int(v[2]), int(v[1]), float(v[0])) for k, v in info.items()]
    out.sort(key=lambda p: p.updated, reverse=True)
    return out

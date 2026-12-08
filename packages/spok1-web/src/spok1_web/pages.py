"""The read-only pages: Home, Agents, Agent, the live-log stream, and the "coming soon" shells."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from spok1_web import sse
from spok1_web.auth import Csrf
from spok1_web.config import Settings
from spok1_web.db_reader import DbReader, DbSummary, start_of_today
from spok1_web.models import Agent, StoreLike
from spok1_web.viewmodels import (
    AgentView,
    Group,
    Project,
    event_view,
    make_group,
    project_name,
    projects_from,
    stream_url,
    view,
    when,
)

TEMPLATES = Path(__file__).parent / "templates"
COOKIE = "hq_p"

SOON: dict[str, tuple[str, str, str]] = {
    "inbox": (
        "Inbox",
        "Everything that needs you, in one list.",
        "Alerts and approvals arrive in a later update.",
    ),
    "reports": (
        "Reports",
        "The day report and the morning summary.",
        "Reports arrive in a later update.",
    ),
    "jobs": ("Jobs", "Schedules and reminders.", "Jobs arrive in a later update."),
    "brain": ("Brain", "What spok1 knows.", "The brain arrives in a later update."),
    "settings": (
        "Settings",
        "Notifications, machines and sign-in.",
        "Settings arrive in a later update. You can already pick a theme at the bottom of any page.",
    ),
    "ask": (
        "Ask spok1",
        "Give the manager a task.",
        "Asking spok1 from here arrives in the next update.",
    ),
}


@dataclass
class AppState:
    settings: Settings
    store: StoreLike
    db: DbReader
    csrf: Csrf
    env: Environment


def make_env(csrf: Csrf) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    cast(dict[str, Any], env.globals)["csrf_token"] = csrf.token
    return env


def register(app: FastAPI, st: AppState) -> None:
    def shell(request: Request) -> tuple[dict[str, Any], str, list[Agent], list[Agent]]:
        """Everything every page needs: projects, the current one, the alert badge."""
        sessions = st.store.sessions(limit=200)
        running = st.store.running()
        projects = projects_from(sessions, running)
        dirs = {p.dir for p in projects}
        asked = request.query_params.get("p")
        cookie = request.cookies.get(COOKIE)
        cur = (
            asked
            if asked in dirs
            else cookie
            if cookie in dirs
            else (projects[0].dir if projects else "")
        )
        proj = next((p for p in projects if p.dir == cur), Project(cur, project_name(cur), 0, 0))
        summary = st.db.summary()

        def q(path: str, **extra: str) -> str:
            params = {k: v for k, v in extra.items() if v}
            if cur and cur != (projects[0].dir if projects else ""):
                params["p"] = cur
            return path + ("?" + urlencode(params) if params else "")

        ctx: dict[str, Any] = {
            "project": proj,
            "projects": projects,
            "current": cur,
            "alerts": summary.open_alerts,
            "q": q,
            "summary_db": summary,
            "csrf_token": st.csrf.token(),
        }
        return ctx, cur, sessions, running

    def render(
        request: Request, name: str, ctx: dict[str, Any], cur: str, status: int = 200
    ) -> HTMLResponse:
        resp = HTMLResponse(st.env.get_template(name).render(**ctx), status_code=status)
        asked = request.query_params.get("p")
        if asked and asked == cur and request.cookies.get(COOKIE) != cur:
            resp.set_cookie(
                COOKIE, cur, httponly=True, samesite="strict", secure=not st.settings.dev
            )
        return resp

    def self_url(request: Request) -> str:
        q = request.url.query
        return request.url.path + ("?" + q if q else "")

    def groups_for(agents: list[Agent], now: float) -> list[Group]:
        """One group per task (a manager and its sub-agents), in the order first seen."""
        out: list[Group] = []
        seen: set[str] = set()
        for a in agents:
            if a.session_id in seen:
                continue
            seen.add(a.session_id)
            g = make_group(st.store.tree(a.session_id), now)
            if g:
                out.append(g)
        return out

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        now = time.time()
        ctx, cur, sessions, running = shell(request)
        live = [a for a in running if a.project_dir == cur]
        groups = groups_for(live, now)
        summary: DbSummary = ctx["summary_db"]
        focus: Agent | None = max(live, key=lambda a: a.updated) if live else None
        if focus is None:
            mine = [a for a in sessions if a.project_dir == cur]
            focus = mine[0] if mine else None
        events = st.store.events(focus.session_id, focus.id, -1, 500) if focus else []
        cap = st.settings.units_cap
        ctx.update(
            active="home",
            view="home",
            title="Home",
            today=long_date(now),
            units=summary.units_today,
            turns=summary.turns_today,
            cap=cap,
            filled=min(40, round(summary.units_today / cap * 40)),
            groups=groups,
            running_count=len(live),
            focus=view(focus, now) if focus else None,
            focus_stream=stream_url(focus) if focus else "",
            events=[event_view(e) for e in events[-12:]],
            last_seq=events[-1].seq if events else -1,
            jobs=[{"name": j.name, "when": when(j.next_run, now)} for j in summary.next_jobs],
            self_url=self_url(request),
        )
        return render(request, "home.html", ctx, cur)

    @app.get("/agents", response_class=HTMLResponse)
    def agents(request: Request, tab: str = "live", mode: str = "list") -> HTMLResponse:
        now = time.time()
        ctx, cur, sessions, running = shell(request)
        tab = tab if tab in ("live", "today", "history") else "live"
        mode = mode if mode in ("list", "tree") else "list"
        mine = [a for a in sessions if a.project_dir == cur]
        midnight = start_of_today(now)
        today_list = [a for a in mine if a.updated >= midnight or a.started >= midnight]
        live_list = [a for a in running if a.project_dir == cur]
        picked = {"live": live_list, "today": today_list, "history": mine}[tab]
        failed = sum(1 for a in mine if a.status == "failed")
        n_live = len({a.session_id for a in live_list})
        empty = {
            "live": "Nothing is running right now.",
            "today": "Nothing has run today.",
            "history": "No agents yet. They show up here once spok1 starts working.",
        }[tab]
        ctx.update(
            active="agents",
            view="agents",
            title="Agents",
            summary=f"{len(mine)} recent task{'' if len(mine) == 1 else 's'} · {n_live} working now · {failed} failed",
            tab=tab,
            mode=mode,
            tabs=[
                ("live", "Live now", n_live),
                ("today", "Today", len(today_list)),
                ("history", "History", len(mine)),
            ],
            groups=groups_for(picked, now),
            empty=empty,
            self_url=self_url(request),
        )
        return render(request, "agents.html", ctx, cur)

    def notfound(request: Request, what: str) -> HTMLResponse:
        ctx, cur, _s, _r = shell(request)
        ctx.update(
            active="agents", view="soon", title="Not found", heading="Not found", sub="", text=what
        )
        return render(request, "message.html", ctx, cur, status=404)

    @app.get("/agents/{session_id}/{agent_id}", response_class=HTMLResponse)
    def agent_page(
        request: Request, session_id: str, agent_id: str, tab: str = "transcript"
    ) -> HTMLResponse:
        now = time.time()
        a = st.store.agent(session_id, agent_id)
        if a is None:
            return notfound(request, "That agent isn't here. It may have been cleaned up.")
        ctx, _cur, _s, _r = shell(request)
        cur = a.project_dir
        ctx["project"] = Project(cur, project_name(cur), 0, 0)
        ctx["current"] = cur
        tab = tab if tab in ("transcript", "tools") else "transcript"
        events = st.store.events(session_id, agent_id, -1, 500)
        family = st.store.tree(session_id)
        av = view(a, now)
        parent = next((view(x, now) for x in family if x.id == a.parent_id), None)
        children = [view(x, now) for x in family if x.parent_id == a.id]
        tools: list[dict[str, str]] = []
        for e in events:
            if e.kind != "tool":
                continue
            first = e.text.strip().splitlines()[0] if e.text.strip() else ""
            head, _, rest = first.partition(" ")
            tools.append(
                {
                    "head": head or "tool",
                    "summary": rest[:120],
                    "time": event_view(e).time,
                    "text": e.text,
                }
            )
        base = f"/agents/{quote(session_id, safe='')}/{quote(agent_id, safe='')}"
        ctx.update(
            active="agents",
            view="agent",
            title=av.title,
            a=av,
            finished=a.status in ("done", "failed"),
            tab=tab,
            tabs=[("transcript", "Transcript", None), ("tools", "Tool calls", len(tools))],
            events=[event_view(e) for e in events],
            last_seq=events[-1].seq if events else -1,
            stream=base + "/stream",
            base_url=base,
            tools=tools,
            parent=parent,
            children=children,
            folder=a.project_dir or "2013",
        )
        return render(request, "agent.html", ctx, cur)

    @app.get("/agents/{session_id}/{agent_id}/stream")
    async def agent_stream(
        request: Request, session_id: str, agent_id: str, after: str | None = None
    ) -> StreamingResponse:
        start = sse.resume_point(request.headers.get("last-event-id"), after)
        gen = sse.stream(st.store, session_id, agent_id, start, request)
        return StreamingResponse(
            gen,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    @app.get("/projects", response_class=HTMLResponse)
    def projects_page(request: Request) -> HTMLResponse:
        ctx, cur, _s, _r = shell(request)
        ctx.update(active="projects", view="projects", title="Projects")
        return render(request, "projects.html", ctx, cur)

    @app.get("/more", response_class=HTMLResponse)
    def more(request: Request) -> HTMLResponse:
        ctx, cur, _s, _r = shell(request)
        ctx.update(
            active="more",
            view="more",
            title="More",
            items=[
                ("/projects", "Projects", "Switch between projects"),
                ("/jobs", "Jobs", "Schedules and reminders"),
                ("/brain", "Brain", "What spok1 knows"),
                ("/settings", "Settings", "Notifications, machines, sign-in"),
            ],
        )
        return render(request, "more.html", ctx, cur)

    def soon_route(key: str) -> None:
        heading, sub, text = SOON[key]

        @app.get(f"/{key}", response_class=HTMLResponse, name=f"soon_{key}")
        def soon(request: Request) -> HTMLResponse:
            ctx, cur, _s, _r = shell(request)
            ctx.update(active=key, view="soon", title=heading, heading=heading, sub=sub, text=text)
            return render(request, "message.html", ctx, cur)

    for key in SOON:
        soon_route(key)


def long_date(now: float) -> str:
    dt = datetime.fromtimestamp(now).astimezone()
    return f"{dt:%A} {dt.day} {dt:%B} · {dt:%H:%M}"


__all__ = ["AgentView", "AppState", "make_env", "register"]

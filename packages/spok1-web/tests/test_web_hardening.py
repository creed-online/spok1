"""Startup refusals, dev-mode proxy rejection, view-model dashes and layout, page markup."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from spok1_web.app import EXIT_CONFIG, startup_error
from spok1_web.config import Settings
from spok1_web.models import Agent
from spok1_web.viewmodels import DASH, GRID_BASE, GRID_ROW, build_forest, layout, view

from .conftest import NOW, FakeStore, mk

LOCAL = ("127.0.0.1", 50000)
Make = Callable[..., TestClient]
PKG = Path(__file__).resolve().parents[1] / "src" / "spok1_web"


def test_startup_refusals() -> None:
    assert EXIT_CONFIG == 2
    assert startup_error(Settings(owner="me@x.com")) is None
    assert startup_error(Settings(dev=True)) is None
    assert "SPOK1_WEB_OWNER" in (startup_error(Settings(owner="")) or "")
    assert "loopback" in (startup_error(Settings(owner="me@x.com", host="0.0.0.0")) or "")  # noqa: S104
    assert startup_error(Settings(owner="me@x.com", host="::1")) is None
    assert "refused" in (startup_error(Settings(owner="me@x.com", dev=True)) or "")
    # dev is the one case where a non-loopback host is allowed through
    assert startup_error(Settings(dev=True, host="0.0.0.0")) is None  # noqa: S104


def test_dev_rejects_proxied_requests(make_client: Make) -> None:
    ok = make_client(FakeStore(), dev=True, owner="", headers={}, client=LOCAL)
    assert ok.get("/").status_code == 200
    for h in ({"X-Forwarded-For": "1.2.3.4"}, {"Tailscale-User-Name": "x"}, {"Tailscale-Foo": "1"}):
        c = make_client(FakeStore(), dev=True, owner="", headers=h, client=LOCAL)
        assert c.get("/").status_code == 403, h


def test_waiting_and_zero_duration_use_en_dash() -> None:
    waiting = view(mk("w", status="waiting"), NOW)
    assert chr(0x2013) == DASH
    assert waiting.time_text == DASH != "2013"
    fresh = mk("z", status="running")
    just_started = view(replace(fresh, started=NOW, updated=NOW), NOW)  # same instant
    assert just_started.time_text == DASH


def test_no_mangled_dash_literals_in_package() -> None:
    bad = re.compile(r"""["']2013["']|["']2014["']""")
    for f in [*PKG.glob("*.py"), *PKG.glob("templates/*.html"), *PKG.glob("static/*.js")]:
        assert not bad.search(f.read_text(encoding="utf-8")), f.name


def test_layout_grid_height_and_rows() -> None:
    agents = [
        mk("m", kind="manager"),
        mk("c", parent="m", depth=1),
        mk("t", parent="c", depth=2),
    ]
    lay = layout(build_forest(agents, NOW))
    assert lay["gh"] == GRID_BASE + GRID_ROW * 2 == 84
    ys = {n["id"]: n["y"] for n in lay["nodes"]}  # type: ignore[index, union-attr]
    assert ys == {"m": 0, "c": 30, "t": 60}
    single = layout(build_forest([mk("m")], NOW))
    assert single["gh"] == 24


def _agents() -> list[Agent]:
    return [
        mk("m", kind="manager", title="Track usage"),
        mk("c", parent="m", depth=1),
        mk("d", parent="c", depth=2),
    ]


def test_stage_aspect_ratio_comes_from_layout(make_client: Make) -> None:
    t = make_client(FakeStore(_agents())).get("/agents?mode=tree").text
    assert "aspect-ratio:128/84" in t
    assert "16/7" not in t and "16/4" not in t


def test_agents_group_header_is_project_and_time(make_client: Make) -> None:
    t = make_client(FakeStore(_agents())).get("/agents").text
    head = re.search(r"<h3><span>.*?</h3>", t, re.S)
    assert head is not None
    assert "alpha" in head.group(0) and "Today" in head.group(0)
    assert "Track usage" not in head.group(0)


def test_phone_layout_markup(make_client: Make) -> None:
    c = make_client(FakeStore(_agents()))
    css = (PKG / "static" / "hq.css").read_text(encoding="utf-8")
    assert ".foot{display:none}" in css
    more = c.get("/more").text
    assert "data-pals" in more and "Theme" in more
    agent = c.get("/agents/s1/c").text
    assert agent.count("Talking") == 1 and "Talking arrives in the next update" in agent
    assert agent.index("attention") < agent.index('id="L"')  # legend above the log
    assert agent.count('class="cap"') == 0 or "arrives in the next update.</p>" not in agent

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from spok1_web.models import Agent, Event

from .conftest import FakeStore, mk

Make = Callable[..., TestClient]


def test_home_with_agents(
    make_client: Make, agents: list[Agent], events: dict[str, list[Event]]
) -> None:
    r = make_client(FakeStore(agents, events)).get("/")
    assert r.status_code == 200
    assert "Proceedings of alpha" in r.text
    assert "coder: parse_date" in r.text
    assert 'data-stream="/agents/s1/' in r.text and "/stream" in r.text
    assert "data-tree=" in r.text
    assert "data-last=" in r.text


def test_home_empty(make_client: Make) -> None:
    r = make_client(FakeStore()).get("/")
    assert r.status_code == 200
    assert "Nothing is running right now." in r.text
    assert "Nothing needs you." in r.text
    assert "Nothing scheduled." in r.text


def test_home_uses_db_numbers(make_client: Make, agents: list[Agent], tmp_path: Path) -> None:
    from .conftest import make_db

    db = tmp_path / "learning.db"
    make_db(db)
    r = make_client(FakeStore(agents), db=db).get("/")
    assert "2 alerts waiting" in r.text
    assert "Daily report" in r.text
    assert ">140<" in r.text and ">8<" in r.text


def test_agents_tabs(
    make_client: Make, agents: list[Agent], events: dict[str, list[Event]]
) -> None:
    c = make_client(FakeStore(agents, events))
    for tab in ("live", "today", "history"):
        r = c.get(f"/agents?tab={tab}")
        assert r.status_code == 200
        assert "Track usage" in r.text
    tree = c.get("/agents?tab=live&mode=tree").text
    assert "data-tree=" in tree
    assert "data-tree=" not in c.get("/agents").text


def test_agents_empty_states(make_client: Make) -> None:
    c = make_client(FakeStore())
    assert "Nothing is running right now." in c.get("/agents").text
    assert "Nothing has run today." in c.get("/agents?tab=today").text
    assert "No agents yet" in c.get("/agents?tab=history").text
    assert c.get("/agents?tab=bogus").status_code == 200


def test_agents_live_excludes_finished(make_client: Make) -> None:
    done = [mk("m", status="done", title="Old job")]
    c = make_client(FakeStore(done))
    assert "Old job" not in c.get("/agents?tab=live").text
    assert "Old job" in c.get("/agents?tab=history").text


def test_agent_page(make_client: Make, agents: list[Agent], events: dict[str, list[Event]]) -> None:
    r = make_client(FakeStore(agents, events)).get("/agents/s1/c")
    assert r.status_code == 200
    t = r.text
    assert "read the file" in t and "all green" in t
    assert 'data-last="2"' in t
    assert "Talking to agents arrives in the next update" in t
    assert "disabled" in t
    assert "Started by" in t
    assert "<form" in t and "method=" not in t.lower().split("<form")[1].split(">")[0]


def test_agent_page_tools_tab(
    make_client: Make, agents: list[Agent], events: dict[str, list[Event]]
) -> None:
    r = make_client(FakeStore(agents, events)).get("/agents/s1/c?tab=tools")
    assert "<summary>" in r.text and "pytest -q" in r.text


def test_agent_page_finished_and_empty_log(make_client: Make, agents: list[Agent]) -> None:
    r = make_client(FakeStore(agents)).get("/agents/s1/t")
    assert "This agent finished." in r.text
    assert "Nothing logged yet." in r.text


def test_agent_text_is_escaped(make_client: Make, agents: list[Agent]) -> None:
    from .conftest import ev

    r = make_client(FakeStore(agents, {"c": [ev(0, "<script>alert(1)</script>")]})).get(
        "/agents/s1/c"
    )
    assert "<script>alert(1)</script>" not in r.text
    assert "&lt;script&gt;" in r.text


def test_agent_not_found(make_client: Make) -> None:
    r = make_client(FakeStore()).get("/agents/nope/none")
    assert r.status_code == 404
    assert "Not found" in r.text


def test_coming_soon_pages(make_client: Make) -> None:
    c = make_client(FakeStore())
    for p in ("inbox", "reports", "jobs", "brain", "settings", "ask"):
        r = c.get(f"/{p}")
        assert r.status_code == 200, p
        assert "arrive" in r.text, p
    assert c.get("/more").status_code == 200


def test_projects_group_by_folder(make_client: Make) -> None:
    store = FakeStore(
        [mk("a", project="/work/alpha"), mk("b", session="s2", project="/work/beta", status="done")]
    )
    c = make_client(store)
    c.base_url = "https://testserver"  # the cookie is Secure (Tailscale serves https)
    r = c.get("/projects")
    assert "alpha" in r.text and "beta" in r.text
    home = c.get("/?p=%2Fwork%2Fbeta")
    assert "Proceedings of beta" in home.text
    assert "hq_p=" in home.headers["set-cookie"]
    # the choice sticks
    assert "Proceedings of beta" in c.get("/").text


def test_unknown_project_falls_back(make_client: Make, agents: list[Agent]) -> None:
    r = make_client(FakeStore(agents)).get("/?p=%2Fnot%2Fthere")
    assert "Proceedings of alpha" in r.text


def test_shell_has_nav_palettes_and_local_assets(make_client: Make) -> None:
    t = make_client(FakeStore()).get("/").text
    assert 'id="pals"' in t and "/static/theme.js" in t and "/static/vendor/htmx.min.js" in t
    assert 'class="tabs"' in t and 'class="rail"' in t


def test_static_assets_are_served(make_client: Make) -> None:
    c = make_client(FakeStore())
    for p in (
        "/static/hq.css",
        "/static/log.js",
        "/static/tree.js",
        "/static/theme.js",
        "/static/vendor/htmx.min.js",
        "/static/fonts/inter-latin-400-normal.woff2",
    ):
        assert c.get(p).status_code == 200, p
    css = c.get("/static/hq.css").text
    assert "googleapis" not in css and "http" not in css.replace("https://", "x")


def test_no_post_routes(make_client: Make) -> None:
    c = make_client(FakeStore())
    assert c.post("/").status_code == 405

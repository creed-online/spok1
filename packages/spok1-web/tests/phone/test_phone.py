"""Phone-viewport checks (iPhone 13, Pixel 7; light and dark) on every HQ page.

Run with `pytest -m phone packages/spok1-web`. Skipped when no Chromium is available.

Tap-target rule: every visible `a`, `button`, `[role=tab]`, `summary`, `input`, `select` and
`textarea` must be at least 44x44 CSS px, EXCEPT:
  - links displayed `inline` (text links inside a sentence; WCAG 2.5.8 exempts them),
  - the visually-hidden skip link / elements clipped to 1px,
  - `.jump` is only checked when visible.
"""

from __future__ import annotations

from typing import Any

import pytest

from ..builders import SID, append_text
from .conftest import SHOTS, Live

DEVICES = ["iPhone 13", "Pixel 7"]
PALETTES = {"light": "highlighter", "dark": "sakura"}
PAGES = {
    "home": "/",
    "agents-list": "/agents?mode=list",
    "agents-tree": "/agents?mode=tree",
    "agent": f"/agents/{SID}/aCoder",
    "projects": "/projects",
    "more": "/more",
    "inbox": "/inbox",
    "reports": "/reports",
    "jobs": "/jobs",
    "brain": "/brain",
    "settings": "/settings",
    "ask": "/ask",
}

MEASURE = """() => {
  const sel = 'a, button, [role=tab], summary, input, select, textarea';
  const small = [], skipped = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || el.closest('[hidden]')) continue;
    if (r.width <= 1 || r.height <= 1) continue;
    const label = (el.tagName + ' ' + (el.className || '') + ' ' + (el.textContent || '').trim().slice(0, 24)).trim();
    if (cs.display === 'inline' && el.tagName === 'A') { skipped.push(label); continue; }
    if (r.width < 43.5 || r.height < 43.5) small.push(label + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  const tabs = document.querySelector('nav.tabs');
  const tr = tabs.getBoundingClientRect();
  const links = [...tabs.querySelectorAll('a')].map(a => a.classList.contains('tabask') ? 'Ask' : 'x');
  const ask = tabs.querySelector('.tabask').getBoundingClientRect();
  return {
    sw: document.documentElement.scrollWidth, iw: innerWidth, ih: innerHeight,
    tab: {top: tr.top, bottom: tr.bottom, left: tr.left, right: tr.right, display: getComputedStyle(tabs).display},
    mid: links.indexOf('Ask'), n: links.length, askc: ask.left + ask.width / 2,
    small, skipped,
  };
}"""


@pytest.fixture(params=DEVICES)
def device(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(params=list(PALETTES))
def palette(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def _context(browser: Any, playwright_ctx: Any, device: str, palette: str) -> Any:
    ctx = browser.new_context(**playwright_ctx.devices[device])
    ctx.add_init_script(
        f"try {{ localStorage.setItem('hq-pal2', '{PALETTES[palette]}') }} catch (e) {{}}"
    )
    return ctx


def _watch(page: Any) -> list[str]:
    bad: list[str] = []

    def on_console(m: Any) -> None:
        if m.type == "error":
            bad.append(f"console error: {m.text}")

    page.on("console", on_console)

    def on_error(e: Any) -> None:
        bad.append(f"pageerror: {e}")

    def on_failed(r: Any) -> None:
        bad.append(f"requestfailed: {r.url}")

    page.on("pageerror", on_error)
    page.on("requestfailed", on_failed)
    return bad


@pytest.mark.parametrize("name", list(PAGES))
def test_page(
    live: Live, browser: Any, playwright_ctx: Any, device: str, palette: str, name: str
) -> None:
    ctx = _context(browser, playwright_ctx, device, palette)
    page = ctx.new_page()
    bad = _watch(page)
    page.goto(live.url + PAGES[name], wait_until="load")
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.dataset.pal") == PALETTES[palette]
    m = page.evaluate(MEASURE)
    SHOTS.mkdir(exist_ok=True)
    slug = device.replace(" ", "").lower()
    page.screenshot(path=str(SHOTS / f"{name}-{slug}-{palette}.png"), full_page=False)
    ctx.close()
    assert m["sw"] <= m["iw"], f"horizontal scroll: {m['sw']} > {m['iw']}"
    t = m["tab"]
    assert t["display"] != "none" and t["bottom"] <= m["ih"] + 0.5 and t["top"] >= 0
    assert t["left"] >= 0 and t["right"] <= m["iw"] + 0.5
    assert m["n"] == 5 and m["mid"] == 2, "Ask must be the middle tab"
    assert abs(m["askc"] - m["iw"] / 2) < 8, "Ask must sit at the centre"
    assert not m["small"], f"controls under 44x44: {m['small']}"
    assert not bad, bad


def test_sse_resume(live: Live, browser: Any, playwright_ctx: Any) -> None:
    ctx = _context(browser, playwright_ctx, "iPhone 13", "light")
    page = ctx.new_page()
    page.goto(live.url + PAGES["agent"], wait_until="load")

    def seen() -> list[str]:
        return page.evaluate(
            "[...document.querySelectorAll('[data-live] p')].map(p => p.textContent)"
        )

    def has(tag: str) -> int:
        return sum(1 for t in seen() if tag in t)

    for i in range(3):
        append_text(live.coder, f"phone-live-a{i}", 1000 + i)
    page.get_by_text("phone-live-a2").wait_for(timeout=15000)

    ctx.set_offline(True)
    page.wait_for_timeout(500)
    for i in range(3):
        append_text(live.coder, f"phone-live-b{i}", 2000 + i)
    ctx.set_offline(False)
    page.get_by_text("phone-live-b2").wait_for(timeout=20000)
    # the SSE server also survives a client-side drop of the stream
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    page.reload(wait_until="load")
    for i in range(3):
        append_text(live.coder, f"phone-live-c{i}", 3000 + i)
    page.get_by_text("phone-live-c2").wait_for(timeout=15000)
    counts = {tag: has(tag) for tag in [f"phone-live-{k}{i}" for k in "abc" for i in range(3)]}
    ctx.close()
    assert all(n == 1 for n in counts.values()), counts


@pytest.mark.parametrize("name", ["home", "agents-tree", "agent"])
def test_laptop_screens(live: Live, browser: Any, name: str) -> None:
    """Laptop sanity (1440x900): the pages render, no horizontal scroll, screenshots saved."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script("try { localStorage.setItem('hq-pal2', 'highlighter') } catch (e) {}")
    page = ctx.new_page()
    bad = _watch(page)
    page.goto(live.url + PAGES[name], wait_until="load")
    page.wait_for_timeout(500)
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=str(SHOTS / f"laptop-{name}.png"))
    sw = page.evaluate("document.documentElement.scrollWidth")
    ctx.close()
    assert sw <= 1440
    assert not bad, bad


def _inside(inner: dict[str, float], outer: dict[str, float], slack: float = 1.0) -> bool:
    return (
        inner["left"] >= outer["left"] - slack
        and inner["right"] <= outer["right"] + slack
        and inner["top"] >= outer["top"] - slack
        and inner["bottom"] <= outer["bottom"] + slack
    )


def test_laptop_tree_stays_inside_stage(live: Live, browser: Any) -> None:
    """Every label and the canvas sit inside .stage, and the stage ends above the table."""
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script("try { localStorage.setItem('hq-pal2', 'highlighter') } catch (e) {}")
    page = ctx.new_page()
    page.goto(live.url + PAGES["agents-tree"], wait_until="load")
    page.locator(".stage .sp").first.wait_for(timeout=5000)
    page.wait_for_timeout(300)
    m = page.evaluate(
        """() => {
      const r = e => { const b = e.getBoundingClientRect(); return {left: b.left, right: b.right, top: b.top, bottom: b.bottom, w: b.width, h: b.height}; };
      const st = document.querySelector('.stage');
      const cv = st.querySelector('canvas');
      const tb = document.querySelector('table.t');
      return {stage: r(st), canvas: r(cv), labels: [...st.querySelectorAll('.sp')].map(r),
              table: r(tb), cw: cv.width, ch: cv.height, ratio: st.style.aspectRatio};
    }"""
    )
    ctx.close()
    assert m["labels"], "no node labels were drawn"
    assert _inside(m["canvas"], m["stage"])
    for lab in m["labels"]:
        assert _inside(lab, m["stage"]), (lab, m["stage"])
    assert m["stage"]["bottom"] <= m["table"]["top"], "stage overlaps the agent table"
    gw, gh = (int(x) for x in m["ratio"].split("/"))
    assert abs(m["canvas"]["w"] / m["canvas"]["h"] - gw / gh) < 0.02, "canvas is stretched"
    assert abs(m["cw"] / m["ch"] - gw / gh) < 0.02


def test_phone_home_needs_you_comes_first(live: Live, browser: Any, playwright_ctx: Any) -> None:
    ctx = _context(browser, playwright_ctx, "iPhone 13", "light")
    page = ctx.new_page()
    page.goto(live.url + "/", wait_until="load")
    m = page.evaluate(
        """() => {
      const ctx = document.querySelector('.ctx').getBoundingClientRect();
      const vis = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).display !== 'none'; };
      const needs = [...document.querySelectorAll('#view h3')].find(h => h.textContent.trim().startsWith('Needs you'));
      const nt = needs.getBoundingClientRect().top;
      const others = [...document.querySelectorAll('#view h2, #view h3, #view .alist, #view .lines')]
        .filter(e => vis(e) && e !== needs && !e.contains(needs) && e.getBoundingClientRect().top >= ctx.bottom - 1);
      return {ctxBottom: ctx.bottom, nt, before: others.filter(e => e.getBoundingClientRect().top < nt).map(e => e.tagName + ' ' + e.textContent.trim().slice(0, 20)),
              foot: getComputedStyle(document.querySelector('.foot')).display};
    }"""
    )
    ctx.close()
    assert m["nt"] >= m["ctxBottom"] - 1
    assert not m["before"], f"blocks before 'Needs you': {m['before']}"
    assert m["foot"] == "none", "the footer (theme + read-only text) is hidden on phone"


def test_phone_more_has_theme_picker(live: Live, browser: Any, playwright_ctx: Any) -> None:
    ctx = _context(browser, playwright_ctx, "iPhone 13", "light")
    page = ctx.new_page()
    page.goto(live.url + "/more", wait_until="load")
    page.locator(".more-theme button").first.wait_for(timeout=3000)
    page.locator(".more-theme button[data-pp=sakura]").click()
    assert page.evaluate("document.documentElement.dataset.pal") == "sakura"
    ctx.close()


@pytest.mark.parametrize("device", DEVICES)
def test_agent_page_chat_does_not_overlap_captions(
    live: Live, browser: Any, playwright_ctx: Any, device: str
) -> None:
    ctx = _context(browser, playwright_ctx, device, "light")
    page = ctx.new_page()
    page.goto(live.url + PAGES["agent"], wait_until="load")
    page.wait_for_timeout(300)
    m = page.evaluate(
        """() => {
      const chat = document.querySelector('.chat').getBoundingClientRect();
      const input = document.querySelector('.chat input');
      const hit = [...document.querySelectorAll('.cap')].filter(e => {
        const b = e.getBoundingClientRect();
        return b.width > 0 && b.height > 0 && !(b.bottom <= chat.top || b.top >= chat.bottom || b.right <= chat.left || b.left >= chat.right);
      }).map(e => e.textContent.trim().slice(0, 30));
      return {hit, sw: input.scrollWidth, cw: input.clientWidth, caps: document.querySelectorAll('.cap').length};
    }"""
    )
    ctx.close()
    assert not m["hit"], f".chat overlaps captions: {m['hit']}"
    assert m["sw"] <= m["cw"], "chat input text overflows"

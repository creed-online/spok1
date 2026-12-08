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

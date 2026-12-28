from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from spok1_web.auth import Csrf

from .conftest import OWNER, FakeStore

Make = Callable[..., TestClient]


def test_missing_header_is_403(make_client: Make) -> None:
    c = make_client(FakeStore(), headers={})
    r = c.get("/")
    assert r.status_code == 403
    assert "Not allowed" in r.text


def test_wrong_user_is_403(make_client: Make) -> None:
    c = make_client(FakeStore(), headers={"Tailscale-User-Login": "someone@else.com"})
    assert c.get("/").status_code == 403


def test_owner_is_allowed_case_insensitive(make_client: Make) -> None:
    c = make_client(FakeStore(), headers={"Tailscale-User-Login": OWNER.upper()})
    assert c.get("/").status_code == 200


def test_every_route_is_guarded(make_client: Make) -> None:
    c = make_client(FakeStore(), headers={})
    for path in [
        "/agents",
        "/agents/s/a",
        "/agents/s/a/stream",
        "/static/hq.css",
        "/inbox",
        "/nope",
    ]:
        assert c.get(path).status_code == 403, path


def test_no_owner_configured_denies_everyone(make_client: Make) -> None:
    c = make_client(FakeStore(), owner="")
    assert c.get("/").status_code == 403


def test_dev_mode_allows_localhost_without_header(make_client: Make) -> None:
    c = make_client(FakeStore(), dev=True, client=("127.0.0.1", 1), headers={})
    assert c.get("/").status_code == 200
    c6 = make_client(FakeStore(), dev=True, client=("::1", 1), headers={})
    assert c6.get("/").status_code == 200


def test_dev_mode_still_blocks_remote(make_client: Make) -> None:
    c = make_client(FakeStore(), dev=True, client=("100.64.0.9", 1), headers={})
    assert c.get("/").status_code == 403


def test_localhost_without_dev_is_blocked(make_client: Make) -> None:
    c = make_client(FakeStore(), dev=False, client=("127.0.0.1", 1), headers={})
    assert c.get("/").status_code == 403


def test_security_headers_on_pages_and_403(make_client: Make) -> None:
    ok = make_client(FakeStore()).get("/")
    denied = make_client(FakeStore(), headers={}).get("/")
    for r in (ok, denied):
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert "script-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-content-type-options"] == "nosniff"


def test_no_remote_assets_in_pages(make_client: Make) -> None:
    html = make_client(FakeStore()).get("/").text
    assert "googleapis" not in html and "http://" not in html and "https://" not in html


def test_csrf_tokens() -> None:
    c = Csrf(secret=b"x" * 32)
    t = c.token()
    assert c.verify(t)
    assert not c.verify(None)
    assert not c.verify("abc")
    assert not c.verify(t[:-1] + ("0" if t[-1] != "0" else "1"))
    assert not Csrf(secret=b"y" * 32).verify(t)


def test_pages_carry_a_csrf_token(make_client: Make) -> None:
    c = make_client(FakeStore())
    html = c.get("/").text
    assert 'name="csrf-token"' in html

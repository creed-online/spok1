from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from spok1_web.config import load_settings
from spok1_web.db_reader import DbReader

from .conftest import make_db


def test_missing_db_is_zeros(tmp_path: Path) -> None:
    s = DbReader(tmp_path / "nope.db").summary()
    assert (s.units_today, s.turns_today, s.open_alerts, s.next_jobs) == (0, 0, 0, ())


def test_reads_today_alerts_and_jobs(tmp_path: Path) -> None:
    db = tmp_path / "l.db"
    make_db(db)
    s = DbReader(db).summary()
    assert s.units_today == 140 and s.turns_today == 8
    assert s.open_alerts == 2
    assert [j.name for j in s.next_jobs] == ["b", "Daily report", "e"]


def test_read_only(tmp_path: Path) -> None:
    db = tmp_path / "l.db"
    make_db(db)
    conn = DbReader(db)._connect()  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM alerts")
    conn.close()


def test_garbage_or_empty_db_is_zeros(tmp_path: Path) -> None:
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 50)
    assert DbReader(bad).summary().open_alerts == 0
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    assert DbReader(empty).summary().units_today == 0


def test_settings_from_env(tmp_path: Path) -> None:
    envfile = tmp_path / "web.env"
    envfile.write_text("SPOK1_WEB_OWNER=file@x.com\nSPOK1_WEB_PORT=9000\n# c\n", encoding="utf-8")
    s = load_settings(
        {
            "SPOK1_WEB_OWNER": "env@x.com",
            "SPOK1_WEB_DEV": "1",
            "SPOK1_WEB_ROOTS": "/a:/b".replace(":", __import__("os").pathsep),
        },
        envfile,
    )
    assert s.owner == "env@x.com" and s.dev and s.port == 9000
    assert [str(p) for p in s.roots] == [str(Path("/a")), str(Path("/b"))]
    d = load_settings({}, None)
    assert (
        d.host == "127.0.0.1" and d.port == 8090 and not d.dev and str(d.db).endswith("learning.db")
    )

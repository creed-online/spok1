from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from spok1_agentd import __main__ as cli
from spok1_agentd import runner, usage
from spok1_agentd.db import DB
from spok1_agentd.governor import Governor

EPISODE = """---
id: ep-one
project: perfume
outcome: success
signals:
  usage:
    turns: 41
    models:
      claude-sonnet-5-5: {turns: 30, input_tokens: 1200, output_tokens: 8000, cache_read: 900000, cache_write: 40000}
      claude-haiku-5-5: {turns: 11, input_tokens: 300, output_tokens: 900, cache_read: 0, cache_write: 0}
---
# Build the thing

body
"""


def result_json(**extra: Any) -> str:
    return json.dumps({"subtype": "success", "result": "ok", "num_turns": 4, **extra})


def test_parse_result_model_usage() -> None:
    r = runner.parse_result(
        result_json(
            usage={"input_tokens": 1, "output_tokens": 1},
            modelUsage={
                "claude-sonnet-5-5": {
                    "inputTokens": 10,
                    "outputTokens": 20,
                    "cacheReadInputTokens": 30,
                    "cacheCreationInputTokens": 40,
                    "costUSD": 0.1,
                },
                "claude-haiku-5-5": {"inputTokens": 1, "outputTokens": 2},
            },
        ),
        "",
        0,
        "sonnet",
    )
    assert (r.input_tokens, r.output_tokens, r.cache_read, r.cache_write) == (11, 22, 30, 40)
    assert r.models["claude-sonnet-5-5"]["cache_write"] == 40
    assert r.units == 4 * 3


def test_parse_result_usage_only_and_garbage() -> None:
    r = runner.parse_result(
        result_json(
            usage={
                "input_tokens": 5,
                "output_tokens": 6,
                "cache_creation_input_tokens": 7,
                "cache_read_input_tokens": 8,
            }
        ),
        "",
        0,
        "haiku",
    )
    assert (r.input_tokens, r.output_tokens, r.cache_read, r.cache_write) == (5, 6, 8, 7)
    assert r.models == {} and r.units == 4
    g = runner.parse_result(
        result_json(usage="x", modelUsage={"m": "bad", "n": {"inputTokens": "zz"}}), "", 0, "sonnet"
    )
    assert g.status == "ok" and g.input_tokens == 0 and g.models["n"]["input_tokens"] == 0
    assert runner.parse_result("[1,2]", "", 1, "sonnet").status == "failed"
    assert runner.parse_result("not json", "", 0, "sonnet").input_tokens == 0


def test_migration_on_old_schema(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute(
        "CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,"
        " project TEXT NOT NULL, started REAL NOT NULL, finished REAL, status TEXT NOT NULL,"
        " model TEXT, turns INTEGER, units INTEGER, cost_usd REAL, summary TEXT)"
    )
    c.execute("INSERT INTO runs(job_id,project,started,status) VALUES('a','p',1,'ok')")
    c.commit()
    c.close()
    for _ in range(2):  # idempotent
        db = DB(path)
        cols = {str(r["name"]) for r in db.rows("PRAGMA table_info(runs)")}
        assert set(usage_cols()) <= cols
    assert db.one("SELECT COUNT(*) AS n FROM runs")["n"] == 1  # type: ignore[index]


def usage_cols() -> list[str]:
    return [
        "input_tokens",
        "output_tokens",
        "cache_read",
        "cache_write",
        "models",
        "agent",
        "task_type",
        "session_id",
    ]


class Proc:
    returncode = 0

    def __init__(self, out: str) -> None:
        self.out = out

    def poll(self) -> int:
        return 0

    def communicate(self) -> tuple[str, str]:
        return self.out, ""


def test_governor_records_usage() -> None:
    db = DB(":memory:")
    out = result_json(
        session_id="sess-1",
        modelUsage={"claude-sonnet-5-5": {"inputTokens": 3, "outputTokens": 9}},
    )
    g = Governor(db, lambda _j: Proc(out), clock=lambda: 1000.0)
    job = {"id": "j1", "project": "p", "model": "sonnet", "agent": "coder", "type": "agent"}
    g.enqueue(job)
    g.tick({"j1": job})
    g.tick({"j1": job})
    row = db.one("SELECT * FROM runs")
    assert row is not None
    assert row["session_id"] == "sess-1"
    assert row["output_tokens"] == 9 and row["agent"] == "coder" and row["task_type"] == "agent"
    assert json.loads(row["models"])["claude-sonnet-5-5"]["input_tokens"] == 3
    tu = db.one("SELECT * FROM task_usage")
    assert tu is not None
    assert tu["ref"] == "run:1" and tu["source"] == "vm-run" and tu["task"] == "j1"
    assert tu["model"] == "claude-sonnet-5-5" and tu["units"] == 12


def brain_with(tmp_path: Path, text: str = EPISODE) -> Path:
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "ep-one.md").write_text(text, encoding="utf-8")
    return tmp_path


def test_ingest_idempotent_and_numbers(tmp_path: Path) -> None:
    db = DB(":memory:")
    brain = brain_with(tmp_path)
    assert usage.ingest_episodes(db, brain) == 1
    assert usage.ingest_episodes(db, brain) == 0
    r = db.one("SELECT * FROM task_usage")
    assert r is not None
    assert (r["task"], r["outcome"], r["model"], r["turns"]) == (
        "Build the thing",
        "success",
        "claude-sonnet-5-5",
        41,
    )
    assert r["input_tokens"] == 1500 and r["output_tokens"] == 8900
    assert r["cache_read"] == 900000 and r["cache_write"] == 40000
    assert r["units"] == 30 * 3 + 11 * 1


def test_episode_without_usage_skipped(tmp_path: Path) -> None:
    db = DB(":memory:")
    brain = brain_with(tmp_path, "---\nid: x\nsignals: {}\n---\n# T\n")
    (brain / "inbox" / "bad.md").write_text("no frontmatter", encoding="utf-8")
    assert usage.ingest_episodes(db, brain) == 0
    assert usage.ingest_episodes(db, tmp_path / "nowhere") == 0


def seeded(tmp_path: Path) -> DB:
    db = DB(":memory:")
    usage.ingest_episodes(db, brain_with(tmp_path))
    now = time.time()
    db.exec(
        "INSERT INTO task_usage(source,ref,ts,project,task,outcome,model,turns,input_tokens,"
        "output_tokens,cache_read,cache_write,units) VALUES('vm-run','run:9',?,'p','j','failed',"
        "'claude-sonnet-5-5',10,100,200,0,300,30)",
        (now,),
    )
    return db


def test_summary_and_calibration(tmp_path: Path) -> None:
    db = seeded(tmp_path)
    rows = usage.summary(db, time.time() - 3600)
    assert len(rows) == 2
    ep = next(r for r in rows if r["source"] == "episode")
    assert ep["count"] == 1 and ep["units"] == 101 and ep["units_per_success"] == 101
    assert ep["tokens"] == 1500 + 8900 + 900000 + 40000
    vm = next(r for r in rows if r["source"] == "vm-run")
    assert vm["units_per_success"] is None
    cal = usage.calibration(db, time.time() - 3600)
    # sonnet: (1500+8900+40000 + 600) / (41 + 10) turns
    assert cal["sonnet"]["tokens_per_turn"] == pytest.approx(51000 / 51)
    assert usage.summary(db, time.time() + 3600) == []
    assert "no usage" in usage.render([], {})
    text = usage.render(rows, cal)
    assert "episode" in text and "sonnet" in text


def test_cli_prints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    path = tmp_path / "l.db"
    seeded_db = DB(path)
    usage.ingest_episodes(seeded_db, brain_with(tmp_path))
    monkeypatch.setattr(
        "spok1_agentd.settings.load",
        lambda *a, **k: SimpleNamespace(db_path=path),  # type: ignore[arg-type]
    )
    assert cli.main(["usage", "--days", "36500"]) == 0
    out = capsys.readouterr().out
    assert "episode" in out and "tokens per turn" in out
    assert cli.main(["usage", "--days", "x"]) == 2


def test_parse_result_session_id() -> None:
    assert (
        runner.parse_result(result_json(session_id="abc-123"), "", 0, "sonnet").session_id
        == "abc-123"
    )
    assert runner.parse_result(result_json(), "", 0, "sonnet").session_id == ""
    assert runner.parse_result("garbage", "boom", 1, "sonnet").session_id == ""
    failed = runner.parse_result(result_json(session_id="s9", is_error=True), "", 1, "sonnet")
    assert failed.status == "failed" and failed.session_id == "s9"

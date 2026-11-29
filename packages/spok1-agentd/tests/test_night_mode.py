"""Overnight autonomy (owner decision 2026-11-29), end to end: guard → spool → agentd.

At night nothing waits on the owner: a step that needs approval is parked (the agent skips it
and carries on), and a high-risk step is approved automatically once a verified backup exists.
At the end of quiet hours ONE message lists both; `approve all` runs the parked steps.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from spok1_agentd import replies
from spok1_agentd.broker import Broker
from spok1_agentd.daemon import Daemon, allowed_job_cwd, load_autonomy
from spok1_agentd.db import DB
from spok1_agentd.settings import Settings
from spok1_guard import broker as gbroker
from spok1_guard.hook import decide

IST = ZoneInfo("Asia/Kolkata")
POLICY = '[autonomy]\ninline_code = "allow"\nnight_mode = "park"\nt3_auto = "with-backup"\n'


def anywhere(_cwd: str) -> bool:
    return True


class Poster:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, channel_id: str, content: str, **k: Any) -> dict[str, Any]:
        self.sent.append({"channel": channel_id, "content": content, **k})
        return {"id": str(len(self.sent))}

    def messages_after(self, channel_id: str, after: str | None, limit: int = 50) -> list[Any]:
        return []


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    spool, approvals = tmp_path / "spool", tmp_path / "approvals"
    spool.mkdir()
    approvals.mkdir()
    monkeypatch.setattr(gbroker, "SPOOL", str(spool))
    monkeypatch.setattr(gbroker, "APPROVALS", str(approvals))
    night = {"on": True}

    def quiet(_p: object, _n: float | None = None) -> bool:
        return bool(night["on"])

    monkeypatch.setattr("spok1_guard.policy.in_quiet_hours", quiet)
    policy = tmp_path / "guardrails.toml"
    policy.write_text(POLICY, encoding="utf-8")
    proj = tmp_path / "home" / "projects" / "sandbox"
    proj.mkdir(parents=True)
    con = sqlite3.connect(proj / "test.db")
    con.execute("create table users(id int)")
    con.commit()
    con.close()
    poster = Poster()
    b = Broker(
        DB(":memory:"),
        poster,
        "OWNER",
        "APPROVALS",
        spool=spool,
        approvals=approvals,
        backups=tmp_path / "backups",
        t3_auto="with-backup",
        is_quiet=lambda _t: night["on"],
    )
    return {
        "b": b,
        "poster": poster,
        "night": night,
        "policy": policy,
        "proj": proj,
        "home": tmp_path / "home",
    }


def call(env: dict[str, Any], cmd: str) -> tuple[Any, Any]:
    data = {"cwd": str(env["proj"]), "tool_name": "Bash", "tool_input": {"command": cmd}}
    return decide(data, env["policy"], env["home"])


def why(out: Any) -> str:
    return "" if out is None else str(out["hookSpecificOutput"]["permissionDecisionReason"])


def test_high_risk_with_backup_is_auto_approved_and_reported(env: dict[str, Any]) -> None:
    cmd = "sqlite3 test.db 'DROP TABLE users;'"
    _v, out = call(env, cmd)
    assert "automatically" in why(out)
    assert env["b"].scan() == [1]
    row = env["b"].db.one("SELECT state, backup_ok FROM approvals WHERE id=1")
    assert row["state"] == "auto" and row["backup_ok"] == 1
    assert env["poster"].sent == []  # nothing at night
    v, out2 = call(env, cmd)  # the agent's one retry
    assert out2 is None and v.rule.startswith("broker:")
    env["night"]["on"] = False
    text = env["b"].morning_report()
    assert text is not None and "Approved automatically (1)" in text and "DROP TABLE users" in text
    assert "backup ✅" in text and env["b"].morning_report() is None  # reported once


def test_high_risk_without_backup_is_parked_at_night(env: dict[str, Any]) -> None:
    _v, _out = call(env, "rm -rf /srv/old-data")
    env["b"].scan()
    assert env["b"].db.one("SELECT state FROM approvals WHERE id=1")["state"] == "parked"
    _v, out = call(env, "rm -rf /srv/old-data")
    assert "Parked" in why(out)


def test_parked_step_waits_for_the_morning_then_runs(env: dict[str, Any]) -> None:
    cmd = "git push origin main"
    _v, out = call(env, cmd)
    assert "Parked" in why(out) and "carry on" in why(out)
    env["b"].scan()
    env["night"]["on"] = False
    text = env["b"].morning_report()
    assert text is not None and "Waiting for you (1)" in text and "`approve all`" in text
    assert env["poster"].sent[-1]["mention_user"] == "OWNER"
    msg, ids = env["b"].approve_all()
    assert ids == [1] and "Approved 1" in msg
    [job] = env["b"].resume_jobs(ids, anywhere)
    assert job["cwd"] == str(env["proj"]) and json.dumps({"command": cmd}) in job["prompt"]
    v, out2 = call(env, cmd)  # the resume job runs it: allowed once
    assert out2 is None and v.rule.startswith("broker:")
    _v, out3 = call(env, cmd)
    assert out3 is not None and out3["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_daytime_high_risk_gets_a_simple_card(env: dict[str, Any]) -> None:
    env["night"]["on"] = False
    call(env, "rm -rf /srv/old-data")
    env["b"].scan()
    card = env["poster"].sent[0]["content"]
    assert "`approve 1` · `deny 1`" in card
    assert "approved" in env["b"].decide(1, "approve", [])


def test_approve_all_reply_and_cwd_rules() -> None:
    assert replies.parse("approve all") == ("approve", 0, "all")
    assert replies.parse("Approve ALL ") == ("approve", 0, "all")
    assert replies.parse("approve 3") == ("approve", 3, "")
    assert allowed_job_cwd("/home/spok1/spok1/.claude/worktrees/p6")
    assert not allowed_job_cwd("/home/spok1/../root") and not allowed_job_cwd("/etc")


def test_daemon_morning_message_and_approve_all(
    tmp_path: Path, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("spok1_agentd.daemon.allowed_job_cwd", anywhere)  # tmp isn't /home/spok1
    (tmp_path / "g.toml").write_text(POLICY, encoding="utf-8")
    assert load_autonomy(tmp_path / "g.toml")["t3_auto"] == "with-backup"
    assert load_autonomy(tmp_path / "missing.toml") == {}
    settings = Settings(
        bot_token="t",
        guild_id="g",
        owner_id="OWNER",
        brain_dir=tmp_path / "brain",
        work_dir=tmp_path / "work",
        state_dir=tmp_path / "state",
        policy_path=tmp_path / "g.toml",
    )
    clock = [datetime(2026, 11, 29, 3, 0, tzinfo=IST).timestamp()]
    started: list[dict[str, Any]] = []

    class Proc:
        returncode = 0

        def poll(self) -> int:
            return 0

        def communicate(self, timeout: int | None = None) -> tuple[str, str]:
            return json.dumps({"result": "pushed", "num_turns": 2, "subtype": "success"}), ""

    def start_job(job: dict[str, Any]) -> Proc:
        started.append(job)
        return Proc()

    d = Poster()
    daemon = Daemon(
        settings,
        DB(":memory:"),
        d,  # type: ignore[arg-type]
        clock=lambda: clock[0],
        run=lambda _a: (0, "active"),
        start_job=start_job,
    )
    assert daemon.broker.t3_auto == "with-backup"
    daemon.channels.update({"alerts": "77", "approvals": "79"})
    daemon.broker.channel = "79"
    daemon.broker.spool, daemon.broker.approvals = env["b"].spool, env["b"].approvals
    env["night"]["on"] = True
    call(env, "git push origin main")  # parked at night
    daemon.tick()
    assert not any("Overnight" in m["content"] for m in d.sent)
    clock[0] = datetime(2026, 11, 29, 7, 31, tzinfo=IST).timestamp()
    daemon.tick()
    morning = [m for m in d.sent if "Overnight approvals" in m["content"]]
    assert len(morning) == 1 and morning[0]["channel"] == "79"
    daemon.tick()
    assert len([m for m in d.sent if "Overnight approvals" in m["content"]]) == 1
    text = daemon._handle_reply(replies.Reply("approve", 0, "all", "m1", "79"))  # pyright: ignore[reportPrivateUsage]
    assert text is not None and "Approved 1" in text
    daemon.tick()
    assert started and started[0]["id"] == "resume-1" and started[0]["cwd"] == str(env["proj"])

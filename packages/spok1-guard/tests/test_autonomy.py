"""Owner decision 2026-11-29: agents must work on their own overnight.

1. False positives that stalled a night's work are fixed (command -v, loops, SQL text in code).
2. [autonomy] inline_code = "allow": code the guard read and scanned clean runs without asking.
3. [autonomy] night_mode = "park": in quiet hours a T2 step is parked (denied with a note, filed
   for the morning) instead of a prompt nobody answers.
4. [autonomy] t3_auto = "with-backup": T3 goes to the broker, which approves it once it has a
   verified backup; the agent is told to retry once, or skip and carry on.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from spok1_guard import broker, hook
from spok1_guard.paths import PathContext
from spok1_guard.policy import Policy, in_quiet_hours, load_policy
from spok1_guard.tiers import Tier
from spok1_guard.tools import classify_tool

T0, T1, T2, T3 = Tier.T0, Tier.T1, Tier.T2, Tier.T3
PROJ = "/home/u/proj"


def ctx(policy: Policy | None = None, cwd: str = PROJ) -> PathContext:
    return PathContext(
        cwd=cwd,
        home="/home/u",
        temp_dirs=["/tmp"],
        policy=policy or Policy(),
        policy_path="/etc/spok1/guardrails.toml",
        guard_dir="/opt/spok1/guard",
        managed_settings="/etc/claude-code",
    )


def allow() -> Policy:
    p = Policy()
    p.inline_code = "allow"
    return p


def bash(cmd: str, policy: Policy | None = None, cwd: str = PROJ) -> Tier:
    return classify_tool("Bash", {"command": cmd}, ctx(policy, cwd)).tier


SPLIT_SQL = 'db.exec("UPDATE runs SET finished=?, status=? " "WHERE id=?", (1, 2, 3))'


@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        ("command -v uv", T0),
        ("git remote -v; command -v pytest || echo none", T0),
        ("for f in a b; do echo $f; done", T0),
        ("for f in *.py; do ruff check $f; done", T0),
        ("for f in a b; do rm -rf /; done", T3),  # the loop body is still classified
        ("if true; then git push; fi", T2),
        ("{ ls; rm -rf ~/x; }", T3),
        ("while read l; do echo $l; done < notes.txt", T0),
    ],
)
def test_false_positives_fixed(cmd: str, expected: Tier) -> None:
    assert bash(cmd) == expected


def test_sql_text_in_code_is_not_a_destructive_update() -> None:
    code = (
        f"python3 - <<'EOF'\nfrom pathlib import Path\nPath('g.py').write_text('{SPLIT_SQL}')\nEOF"
    )
    assert bash(code) == T2  # default: inline code still asks
    assert bash(code, allow()) == T1
    real = "python3 - <<'EOF'\nimport sqlite3\nsqlite3.connect('x.db').execute('UPDATE t SET a=1')\nEOF"
    assert bash(real, allow()) == T3
    prose = "python3 -c 'print(\"we delete from the cache when it is stale\")'"
    assert bash(prose, allow()) == T1


def test_inline_code_allowed_only_when_seen_and_clean(tmp_path: Path) -> None:
    p = allow()
    assert bash("python3 -c 'print(1)'") == T2
    assert bash("python3 -c 'print(1)'", p) == T1
    assert bash("node -e 'console.log(1)'", p) == T1
    assert bash("python3 -c 'import shutil; shutil.rmtree(\"x\")'", p) == T3
    assert bash("python3 -c 'open(\".env\").read()'", p) == Tier.FORBIDDEN
    assert bash("cat gen.py | python3", p) == T2  # can't see the code
    assert bash("python3", p) == T2  # interactive
    script = tmp_path / "ok.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    cwd = str(tmp_path).replace("\\", "/")
    assert bash(f"python3 {script.name}", p, cwd) == T1
    assert bash("python3 missing.py", p, cwd) == T2
    bad = tmp_path / "bad.py"
    bad.write_text("import os\nos.remove('x')\n", encoding="utf-8")
    assert bash(f"python3 {bad.name}", p, cwd) == T3


def test_autonomy_policy_parsing(tmp_path: Path) -> None:
    f = tmp_path / "g.toml"
    f.write_text(
        'version = 1\n[autonomy]\ninline_code = "allow"\nnight_mode = "park"\n'
        't3_auto = "with-backup"\nquiet_hours = "22:00-06:00"\ntimezone = "Asia/Kolkata"\n',
        encoding="utf-8",
    )
    p = load_policy(f)
    assert (p.inline_code, p.night_mode, p.t3_auto, p.quiet_hours) == (
        "allow",
        "park",
        "with-backup",
        ("22:00", "06:00"),
    )
    f.write_text('[autonomy]\nt3_auto = "always"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="t3_auto"):
        load_policy(f)
    d = Policy()
    assert (d.inline_code, d.night_mode, d.t3_auto) == ("ask", "off", "off")


def test_quiet_hours_cross_midnight() -> None:
    ist = ZoneInfo("Asia/Kolkata")
    p = Policy()
    assert in_quiet_hours(p, datetime(2026, 11, 29, 2, 0, tzinfo=ist).timestamp())
    assert in_quiet_hours(p, datetime(2026, 11, 29, 23, 30, tzinfo=ist).timestamp())
    assert not in_quiet_hours(p, datetime(2026, 11, 29, 7, 30, tzinfo=ist).timestamp())
    assert not in_quiet_hours(p, datetime(2026, 11, 29, 14, 0, tzinfo=ist).timestamp())


# ── the hook with a broker (the VM) ────────────────────────────────────


@pytest.fixture
def vm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    spool, approvals = tmp_path / "spool", tmp_path / "approvals"
    spool.mkdir()
    approvals.mkdir()
    monkeypatch.setattr(broker, "SPOOL", str(spool))
    monkeypatch.setattr(broker, "APPROVALS", str(approvals))
    policy = tmp_path / "guardrails.toml"
    policy.write_text(
        '[autonomy]\ninline_code = "allow"\nnight_mode = "park"\nt3_auto = "with-backup"\n',
        encoding="utf-8",
    )
    night = {"on": True}

    def quiet(_p: object, _n: float | None = None) -> bool:
        return bool(night["on"])

    monkeypatch.setattr("spok1_guard.policy.in_quiet_hours", quiet)
    return {
        "spool": spool,
        "approvals": approvals,
        "policy": policy,
        "night": night,
        "home": tmp_path,
    }


def call(cmd: str) -> dict[str, Any]:
    return {"session_id": "s", "cwd": PROJ, "tool_name": "Bash", "tool_input": {"command": cmd}}


def reason(out: dict[str, Any] | None) -> tuple[str, str]:
    assert out is not None
    o = out["hookSpecificOutput"]
    return o["permissionDecision"], o["permissionDecisionReason"]


def test_t2_is_parked_at_night_and_runs_once_approved(vm: dict[str, Any]) -> None:
    v, out = hook.decide(call("git push origin main"), vm["policy"], vm["home"])
    decision, why = reason(out)
    assert v.tier == T2 and decision == "deny" and "Parked" in why and "carry on" in why
    [req] = list(vm["spool"].glob("*.json"))
    data = json.loads(req.read_text(encoding="utf-8"))
    assert data["kind"] == "parked" and data["input"] == {"command": "git push origin main"}
    # the owner approves in the morning: agentd writes the decision; it runs once
    (vm["approvals"] / req.name).write_text(
        json.dumps({"decision": "approved", "expires": 4e9}), encoding="utf-8"
    )
    vm["night"]["on"] = False
    v2, out2 = hook.decide(call("git push origin main"), vm["policy"], vm["home"])
    assert v2.tier == T1 and out2 is None
    _v3, out3 = hook.decide(call("git push origin main"), vm["policy"], vm["home"])
    assert reason(out3)[0] == "ask"  # used up; daytime → normal prompt


def test_daytime_t2_still_prompts(vm: dict[str, Any]) -> None:
    vm["night"]["on"] = False
    _v, out = hook.decide(call("git push origin main"), vm["policy"], vm["home"])
    assert reason(out)[0] == "ask"
    assert list(vm["spool"].glob("*.json")) == []


def test_t3_auto_with_backup_note_and_parked_state(vm: dict[str, Any]) -> None:
    cmd = "sqlite3 test.db 'DROP TABLE users;'"
    _v, out = hook.decide(call(cmd), vm["policy"], vm["home"])
    decision, why = reason(out)
    assert decision == "deny" and "automatically" in why and "retry this EXACT command once" in why
    [req] = list(vm["spool"].glob("*.json"))
    assert json.loads(req.read_text(encoding="utf-8"))["kind"] == "t3"
    # no backup possible at night: agentd parks it
    (vm["approvals"] / req.name).write_text(json.dumps({"decision": "parked"}), encoding="utf-8")
    _v, out2 = hook.decide(call(cmd), vm["policy"], vm["home"])
    assert "Parked" in reason(out2)[1]


def test_forbidden_is_never_parked_or_brokered(vm: dict[str, Any]) -> None:
    _v, out = hook.decide(call("cat .env"), vm["policy"], vm["home"])
    assert "FORBIDDEN" in reason(out)[1]
    assert list(vm["spool"].glob("*.json")) == []

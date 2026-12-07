"""Owner rule 2026-12-07: ask ONLY about money, directly or indirectly. Nothing else prompts.

`[autonomy] ask_only = "money"`. FORBIDDEN stays blocked. Default ("all") is unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from spok1_guard import broker, hook
from spok1_guard.money import money_reason
from spok1_guard.policy import load_policy
from spok1_guard.tiers import Tier, Verdict

PROJ = "/home/u/proj"


def call(cmd: str, tool: str = "Bash") -> dict[str, Any]:
    return {"session_id": "s", "cwd": PROJ, "tool_name": tool, "tool_input": {"command": cmd}}


def decision(out: dict[str, Any] | None) -> str:
    return "pass" if out is None else str(out["hookSpecificOutput"]["permissionDecision"])


@pytest.fixture
def laptop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(broker, "enabled", lambda: False)
    policy = tmp_path / "guardrails.toml"
    policy.write_text('[autonomy]\nask_only = "money"\n', encoding="utf-8")
    return policy


@pytest.mark.parametrize(
    "cmd",
    [
        "git push origin main",  # was T2
        "git push --force origin agent/x",  # was T3 (managed settings may still block it)
        "rm -rf /home/u/elsewhere",  # was T3
        "gh pr merge 3",
        "ssh spok1-vm uptime",
        "pnpm add left-pad",
        "some-unknown-tool --do-things",
        "git reset --hard HEAD~3",
    ],
)
def test_non_money_runs_without_asking(laptop: Path, tmp_path: Path, cmd: str) -> None:
    v, out = hook.decide(call(cmd), laptop, tmp_path)
    assert decision(out) == "allow", (cmd, v)
    assert v.tier == Tier.T1


@pytest.mark.parametrize(
    "cmd",
    [
        "az vm create -g rg -n vm2 --image Ubuntu2204",
        "az vm deallocate -g rg-spok1 -n spok1-vm",
        "aws ec2 run-instances --image-id ami-1",
        "gcloud compute instances create x",
        "terraform apply",
        "vercel deploy --prod",
        "claude -p 'summarise the repo'",
        "curl -X POST https://api.stripe.com/v1/refunds -d charge=ch_1",
        "curl -X POST https://api.razorpay.com/v1/payments/x/capture",
        "sqlite3 app.db 'DROP TABLE users'",
        "cd infra && sudo terraform destroy",
    ],
)
def test_money_is_asked(laptop: Path, tmp_path: Path, cmd: str) -> None:
    v, out = hook.decide(call(cmd), laptop, tmp_path)
    assert decision(out) == "ask", (cmd, v)
    assert "money" in v.reason


def test_forbidden_stays_blocked(laptop: Path, tmp_path: Path) -> None:
    v, out = hook.decide(call("cat .env"), laptop, tmp_path)
    assert v.tier == Tier.FORBIDDEN
    assert decision(out) == "deny"


def test_safe_actions_skip_claude_codes_own_prompt(laptop: Path, tmp_path: Path) -> None:
    for cmd in ("git status", "git commit -m x", "ls"):
        assert decision(hook.decide(call(cmd), laptop, tmp_path)[1]) == "allow"


def test_money_mcp_tool_is_asked(laptop: Path, tmp_path: Path) -> None:
    data: dict[str, Any] = {
        "cwd": PROJ,
        "tool_name": "mcp__stripe__create_refund",
        "tool_input": {},
    }
    assert decision(hook.decide(data, laptop, tmp_path)[1]) == "ask"
    data = {"cwd": PROJ, "tool_name": "mcp__claude_ai_Canva__create-design", "tool_input": {}}
    assert decision(hook.decide(data, laptop, tmp_path)[1]) == "allow"


def test_default_policy_is_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(broker, "enabled", lambda: False)
    assert decision(hook.decide(call("git push origin main"), None, tmp_path)[1]) == "ask"
    assert decision(hook.decide(call("git status"), None, tmp_path)[1]) == "pass"


def test_policy_value_validated(tmp_path: Path) -> None:
    p = tmp_path / "g.toml"
    p.write_text('[autonomy]\nask_only = "money"\n', encoding="utf-8")
    assert load_policy(p).ask_only == "money"
    p.write_text('[autonomy]\nask_only = "nothing"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_policy(p)


def test_cloud_word_in_an_argument_is_not_a_cloud_program() -> None:
    v = Verdict(Tier.T2, "x", "git.push")
    assert money_reason(v, "Bash", {"command": "git push origin agent/render-fix"}) == ""
    assert money_reason(v, "Bash", {"command": "echo hi && az group list"}) != ""


# ── the VM (broker on) ────────────────────────────────────────────────


@pytest.fixture
def vm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    spool, approvals = tmp_path / "spool", tmp_path / "approvals"
    spool.mkdir()
    approvals.mkdir()
    monkeypatch.setattr(broker, "SPOOL", str(spool))
    monkeypatch.setattr(broker, "APPROVALS", str(approvals))
    policy = tmp_path / "guardrails.toml"
    policy.write_text(
        '[autonomy]\nask_only = "money"\nnight_mode = "park"\nt3_auto = "with-backup"\n',
        encoding="utf-8",
    )
    night = {"on": False}

    def quiet(*_a: object) -> bool:
        return night["on"]

    monkeypatch.setattr("spok1_guard.policy.in_quiet_hours", quiet)
    return {"policy": policy, "home": tmp_path, "night": night, "spool": spool}


def test_vm_non_money_runs_day_and_night(vm: dict[str, Any]) -> None:
    for night in (False, True):
        vm["night"]["on"] = night
        out = hook.decide(call("git push origin main"), vm["policy"], vm["home"])[1]
        assert decision(out) == "allow"
        out = hook.decide(call("rm -rf /home/u/elsewhere"), vm["policy"], vm["home"])[1]
        assert decision(out) == "allow"
    assert not list(vm["spool"].iterdir())  # nothing filed for approval


def test_vm_money_t3_is_never_auto_approved(vm: dict[str, Any]) -> None:
    _v, out = hook.decide(call("az group delete -n rg-x"), vm["policy"], vm["home"])
    assert decision(out) == "deny"
    assert "automatically" not in str(out)
    assert "approval card" in str(out)


def test_vm_money_t2_parked_at_night(vm: dict[str, Any]) -> None:
    vm["night"]["on"] = True
    _v, out = hook.decide(call("az vm start -g rg -n vm"), vm["policy"], vm["home"])
    assert decision(out) == "deny"
    assert "Parked" in str(out)

"""The PreToolUse hook: classify the call, log it, answer Claude Code.

Decisions (PRD §6, owner decision 3a: the guard only ever makes things stricter):
  T0, T1     → no decision: Claude Code's normal permission rules apply (T1 is logged for
               the daily batch from Phase 5)
  T2         → "ask": a permission prompt with the reason (auto-denied in headless -p runs)
  T3         → "deny": needs two-key approval through the broker (Phase 5)
  FORBIDDEN  → "deny"
  guard error → exit 2 (blocks the call): it fails closed.

With `[autonomy] ask_only = "money"` (owner rule 2026-12-07) the owner is asked ONLY about
money (money.py): a money T2/T3 asks (laptop prompt; VM prompt by day, parked at night, T3 is
never auto-approved); every other T2/T3 and all T0/T1 return "allow", so neither the guard nor
Claude Code prompts. FORBIDDEN is still denied.
"""

from __future__ import annotations

import json
import os
import sys

from spok1_guard import audit
from spok1_guard._compat import TYPE_CHECKING, cast
from spok1_guard.paths import PathContext
from spok1_guard.policy import default_policy_path, load_policy
from spok1_guard.tiers import Tier, Verdict
from spok1_guard.tools import classify_tool

if TYPE_CHECKING:
    from typing import Any


def _temp_dirs(data: dict[str, Any]) -> list[str]:
    dirs = [
        d for d in (os.environ.get("TEMP"), os.environ.get("TMP"), os.environ.get("TMPDIR")) if d
    ]
    if sys.platform != "win32":
        dirs.append("/tmp")  # noqa: S108 - a scratch root for path classification only
    scratch = data.get("scratchpad_dir")
    if isinstance(scratch, str) and scratch:
        dirs.append(scratch)
    return dirs


def _managed_dir() -> str:
    if sys.platform == "win32":
        return os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "ClaudeCode")
    if sys.platform == "darwin":
        return "/Library/Application Support/ClaudeCode"
    return "/etc/claude-code"


def decide(
    data: dict[str, Any], policy_path: str | os.PathLike[str] | None, home: str | os.PathLike[str]
) -> tuple[Verdict, dict[str, Any] | None]:
    policy = load_policy(policy_path)
    guard_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    installed = "site-packages" not in guard_dir and ".venv" not in guard_dir
    ctx = PathContext(
        cwd=str(data.get("cwd") or os.getcwd()),
        home=os.fspath(home),
        temp_dirs=_temp_dirs(data),
        policy=policy,
        policy_path=os.fspath(policy_path) if policy_path else "",
        guard_dir=os.path.dirname(guard_dir) if installed else "",
        managed_settings=_managed_dir(),
    )
    tool_name = str(data.get("tool_name") or "")
    raw_input = data.get("tool_input")
    tool_input = cast("dict[str, Any]", raw_input) if isinstance(raw_input, dict) else {}
    verdict = classify_tool(tool_name, tool_input, ctx)
    if verdict.tier == Tier.T2:
        from spok1_guard import grants

        active, _problems = grants.load(grants.default_path(ctx.policy_path))
        command = str(tool_input.get("command") or tool_input.get("file_path") or "")
        verdict = grants.apply(verdict, active, ctx.n(ctx.cwd), command, ctx.n)
    money_only = policy.ask_only == "money"
    if money_only and verdict.tier in (Tier.T2, Tier.T3):
        from spok1_guard.money import money_reason

        why = money_reason(verdict, tool_name, tool_input)
        if not why:  # owner rule: only money is asked; everything else just runs (logged)
            return Verdict(
                Tier.T1, f"not money-related, runs without asking: {verdict.reason}", verdict.rule
            ), _allow()
        verdict = Verdict(verdict.tier, f"money ({why}): {verdict.reason}", verdict.rule)
    if verdict.tier not in (Tier.T2, Tier.T3):
        return verdict, (_allow() if money_only and verdict.tier <= Tier.T1 else _output(verdict))
    from spok1_guard import broker

    if not broker.enabled():  # the laptop: no broker, plain ask / deny
        if money_only:  # money is the one thing the owner is asked about: a prompt, not a block
            return verdict, _ask(verdict)
        return verdict, _output(verdict)
    h = broker.action_hash(tool_name, tool_input, ctx.n(ctx.cwd))
    state = broker.check(h)
    if state == "approved":
        return Verdict(Tier.T1, f"approved by the owner: {verdict.reason}", f"broker:{h}"), None
    if state == "denied":
        return verdict, _deny(verdict, "The owner DENIED this. Don't retry it.")
    from spok1_guard.policy import in_quiet_hours

    night = in_quiet_hours(policy)
    parked = state == "parked" or (
        verdict.tier == Tier.T2 and policy.night_mode == "park" and night
    )
    if verdict.tier == Tier.T2 and not parked:
        return verdict, _output(verdict)  # daytime: the normal permission prompt
    from spok1_guard import audit

    broker.request(
        h,
        {
            "kind": "parked" if verdict.tier == Tier.T2 else "t3",
            "tier": verdict.tier.label,
            "tool": tool_name,
            "summary": audit.summarise(tool_name, tool_input),
            "input": tool_input,
            "cwd": ctx.cwd,
            "rule": verdict.rule,
            "reason": verdict.reason,
            "agent": str(data.get("agent_type") or "main"),
            "session": str(data.get("session_id") or ""),
        },
    )
    if parked:
        return verdict, _deny(verdict, PARKED_NOTE)
    if policy.t3_auto == "with-backup" and not money_only:  # money is never auto-approved
        note = (
            f"spok1 approves this automatically (request {h[:8]}) once it has made a verified "
            "backup. Wait about 30 seconds, then retry this EXACT command once. If it's refused "
            "again, skip this step, carry on with the rest of the task, and list it in your "
            "final report under 'Waiting for the owner'."
        )
    else:
        note = (
            f"An approval card (request {h[:8]}) is going to the owner's #approvals. Tell the "
            "owner what you want to do and why, then wait. When they say it's approved, retry "
            "this EXACT command once (it's allowed for 10 minutes)."
        )
    return verdict, _deny(verdict, note)


PARKED_NOTE = (
    "Parked: the owner is asleep (quiet hours), so nothing that needs approval runs now. Don't "
    "wait and don't retry it: skip this step, carry on with the rest of the task, and list it in "
    "your final report under 'Parked for the morning'. The owner approves parked steps in the "
    "morning and spok1 then runs them."
)


def _allow() -> dict[str, Any]:
    """Skip Claude Code's own prompt: the guard has decided (managed deny rules still apply)."""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": "spok1 guard: not money-related, no approval needed",
        }
    }


def _ask(verdict: Verdict) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": f"spok1 guard · money, needs your OK: {verdict.reason}",
        }
    }


def _deny(verdict: Verdict, note: str) -> dict[str, Any]:
    label = "T3" if verdict.tier == Tier.T3 else "T2"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"spok1 guard · {label}: {verdict.reason}. {note}",
        }
    }


def _output(verdict: Verdict, broker_note: str = "") -> dict[str, Any] | None:
    if verdict.tier <= Tier.T1:
        return None
    if verdict.tier == Tier.T2:
        decision, reason = "ask", f"spok1 guard · T2 (needs approval): {verdict.reason}"
    elif verdict.tier == Tier.T3:
        decision = "deny"
        reason = f"spok1 guard · T3 (two-key): {verdict.reason}. " + (
            broker_note
            or "Not allowed through an agent: it needs approval with a confirm code, a verified "
            "backup and a dry run. Ask the owner to run it by hand."
        )
    else:
        decision = "deny"
        reason = (
            f"spok1 guard · FORBIDDEN: {verdict.reason}. This is never allowed through an agent."
        )
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    policy_path: str | None = default_policy_path()
    if "--policy" in args:
        idx = args.index("--policy")
        policy_path = args[idx + 1] if idx + 1 < len(args) else None
    home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or os.path.expanduser("~")
    try:
        raw = sys.stdin.read()
        data: object = json.loads(raw) if raw.strip() else {}
        if not isinstance(data, dict):
            raise ValueError("hook input is not a JSON object")
        payload = cast("dict[str, Any]", data)
        verdict, output = decide(payload, policy_path, home)
    except Exception as exc:  # fail closed: block the call
        sys.stderr.write(
            f"spok1 guard error, call blocked (fails closed): {type(exc).__name__}: {exc}\n"
        )
        return 2
    try:
        tool_input = payload.get("tool_input")
        audit.append(
            home,
            {
                "event": "pretooluse",
                "session": str(payload.get("session_id", ""))[:64],
                "agent": str(payload.get("agent_type") or payload.get("agent_id") or "main")[:64],
                "cwd": str(payload.get("cwd", ""))[:300],
                "tool": str(payload.get("tool_name", ""))[:100],
                "summary": audit.summarise(
                    str(payload.get("tool_name", "")),
                    cast("dict[str, Any]", tool_input) if isinstance(tool_input, dict) else {},
                ),
                "tier": verdict.tier.label,
                "rule": verdict.rule,
                "reason": audit.redact(verdict.reason)[:300],
                "decision": "pass"
                if output is None
                else output["hookSpecificOutput"]["permissionDecision"],
            },
        )
    except Exception as exc:  # logging must not block work, but must be visible
        sys.stderr.write(f"spok1 guard: audit log write failed: {exc}\n")
    if output is not None:
        sys.stdout.write(json.dumps(output))
    return 0

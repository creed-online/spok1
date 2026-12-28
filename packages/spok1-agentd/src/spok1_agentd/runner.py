"""Run agent jobs: `claude -p` as the `spok1` user, through a root-owned sudo wrapper.

agentd (user spok1d) can't run arbitrary commands as spok1: sudoers allows exactly one program,
/opt/spok1/bin/spok1-runas, which only accepts `claude-job`, `git-pull-brain` and `auth-status`.
The headless token (CLAUDE_CODE_OAUTH_TOKEN) is passed for the job only; ANTHROPIC_API_KEY never.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Any, cast

WRAPPER = "/opt/spok1/bin/spok1-runas"
WEIGHTS = {"haiku": 1, "sonnet": 3, "opus": 15, "fable": 15}
LIMIT_RE = re.compile(
    r"hit your (session|weekly|opus|sonnet)? ?limit|rate.?limit|429|usage limit", re.IGNORECASE
)


@dataclass
class JobResult:
    status: str  # ok | failed | limited
    summary: str
    turns: int = 0
    units: int = 0
    cost_usd: float = 0.0
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    models: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])
    session_id: str = ""  # Claude's session id: links the run to its transcript (HQ)


def command(agent: str | None, model: str, max_turns: int, cwd: str) -> list[str]:
    args = [
        "sudo",
        "-n",
        "--preserve-env=CLAUDE_CODE_OAUTH_TOKEN",
        "-u",
        "spok1",
        WRAPPER,
        "claude-job",
        cwd,
        model,
        str(max_turns),
    ]
    if agent:
        args.append(agent)
    return args


def start(
    agent: str | None, model: str, max_turns: int, cwd: str, prompt: str, token: str
) -> subprocess.Popen[str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
    }
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    proc = subprocess.Popen(  # noqa: S603 - fixed argv through the root-owned wrapper
        command(agent, model, max_turns, cwd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    if proc.stdin is None:  # pragma: no cover
        raise RuntimeError("no stdin pipe")
    proc.stdin.write(prompt)
    proc.stdin.close()
    proc.stdin = None  # closed: communicate() must not flush it (ValueError on Python 3.12)
    return proc


def _int(v: Any) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_write")


def parse_usage(data: dict[str, Any]) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    """Token totals and per-model breakdown from a `claude -p` JSON result. Never raises."""
    models: dict[str, dict[str, int]] = {}
    mu = data.get("modelUsage")
    if isinstance(mu, dict):
        for name, raw in cast(dict[str, Any], mu).items():
            if not isinstance(raw, dict):
                continue
            u = cast(dict[str, Any], raw)
            models[str(name)] = {
                "input_tokens": _int(u.get("inputTokens")),
                "output_tokens": _int(u.get("outputTokens")),
                "cache_read": _int(u.get("cacheReadInputTokens")),
                "cache_write": _int(u.get("cacheCreationInputTokens")),
            }
    if models:
        return {k: sum(m[k] for m in models.values()) for k in _KEYS}, models
    raw_usage = data.get("usage")
    u = cast(dict[str, Any], raw_usage) if isinstance(raw_usage, dict) else {}
    return {
        "input_tokens": _int(u.get("input_tokens")),
        "output_tokens": _int(u.get("output_tokens")),
        "cache_read": _int(u.get("cache_read_input_tokens")),
        "cache_write": _int(u.get("cache_creation_input_tokens")),
    }, {}


def parse_result(stdout: str, stderr: str, returncode: int, model: str) -> JobResult:
    text = (stdout or "").strip()
    try:
        parsed = json.loads(text.splitlines()[-1] if text else "{}")
    except ValueError:
        parsed = {}
    data = cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}
    result = str(data.get("result") or "")
    turns = _int(data.get("num_turns"))
    try:
        cost = float(data.get("total_cost_usd") or 0.0)
    except (TypeError, ValueError):
        cost = 0.0
    units = 0
    usage = data.get("modelUsage")
    if isinstance(usage, dict) and usage:
        for name in cast(dict[str, Any], usage):
            weight = next((w for k, w in WEIGHTS.items() if k in name.lower()), 15)
            units = max(units, turns * weight)
    else:
        units = turns * WEIGHTS.get(model, 15)
    tot, models = parse_usage(data)

    def make(status: str, summary: str) -> JobResult:
        return JobResult(
            status,
            summary,
            turns,
            units,
            cost,
            model,
            models=models,
            session_id=str(data.get("session_id") or ""),
            **tot,
        )

    blob = f"{result}\n{stderr}"
    if LIMIT_RE.search(blob) and (returncode != 0 or data.get("is_error")):
        return make("limited", (result or stderr).strip()[:300])
    if returncode != 0 or data.get("is_error") or str(data.get("subtype", "success")) != "success":
        why = str(data.get("subtype") or "") or f"exit {returncode}"
        return make("failed", f"{why}: {(result or stderr).strip()[:300]}")
    return make("ok", result.strip())

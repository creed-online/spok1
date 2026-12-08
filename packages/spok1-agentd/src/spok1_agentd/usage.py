"""Usage accounting (PRD 7.1): turns, tokens, model and outcome per task, in learning.db.

VM runs land here when they finish (governor); laptop tasks come in through the episode files
in brain/inbox (`signals.usage`). Everything is read-only apart from the two writers, and the
writers are idempotent (ref is UNIQUE).
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast

import yaml

from spok1_agentd.db import DB
from spok1_agentd.runner import WEIGHTS

SCHEMA = """
CREATE TABLE IF NOT EXISTS task_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, ref TEXT UNIQUE, ts REAL, project TEXT,
  task TEXT, outcome TEXT, model TEXT, turns INTEGER, input_tokens INTEGER,
  output_tokens INTEGER, cache_read INTEGER, cache_write INTEGER, units INTEGER
);
"""
SUCCESS = {"ok", "success", "succeeded", "done", "completed"}
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)


def ensure_schema(db: DB) -> None:
    db.conn.executescript(SCHEMA)


def weight(model: str) -> int:
    return next((w for k, w in WEIGHTS.items() if k in model.lower()), 15)


def family(model: str) -> str:
    return next((k for k in WEIGHTS if k in model.lower()), "other")


def _int(v: Any) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _ts(v: Any, fallback: float) -> float:
    if isinstance(v, datetime):
        return v.timestamp()
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day).timestamp()
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v).timestamp()
        except ValueError:
            return fallback
    return fallback


def _frontmatter(text: str) -> dict[str, Any]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}
    try:
        data = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return {}
    return cast(dict[str, Any], data) if isinstance(data, dict) else {}


def _dict(v: Any) -> dict[str, Any]:
    return cast(dict[str, Any], v) if isinstance(v, dict) else {}


def ingest_episodes(db: DB, brain: Path) -> int:
    """One task_usage row per episode that carries signals.usage. Returns rows added."""
    ensure_schema(db)
    added = 0
    for path in sorted((brain / "inbox").glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            fm = _frontmatter(text)
            use = _dict(_dict(fm.get("signals")).get("usage"))
            models = {str(k): _dict(v) for k, v in _dict(use.get("models")).items()}
            if not use or not models:
                continue
            ref = str(fm.get("id") or path.stem)
            title = re.search(r"^# (.+)$", text, re.M)
            tot = {
                k: sum(_int(m.get(k)) for m in models.values())
                for k in ("input_tokens", "output_tokens", "cache_read", "cache_write")
            }
            turns_by = {name: _int(m.get("turns")) for name, m in models.items()}
            top = max(turns_by, key=lambda n: turns_by[n])
            turns = _int(use.get("turns")) or sum(turns_by.values())
            units = sum(t * weight(n) for n, t in turns_by.items())
            cur = db.conn.execute(
                "INSERT OR IGNORE INTO task_usage(source,ref,ts,project,task,outcome,model,turns,"
                "input_tokens,output_tokens,cache_read,cache_write,units) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "episode",
                    ref,
                    _ts(fm.get("ts") or fm.get("date"), path.stat().st_mtime),
                    str(fm.get("project") or "global"),
                    title.group(1).strip() if title else ref,
                    str(fm.get("outcome") or "unknown"),
                    top,
                    turns,
                    tot["input_tokens"],
                    tot["output_tokens"],
                    tot["cache_read"],
                    tot["cache_write"],
                    units,
                ),
            )
            added += max(cur.rowcount, 0)
        except OSError:
            continue
    return added


def record_run(db: DB, run_id: int) -> None:
    """Copy a finished VM run into task_usage (ref 'run:<id>')."""
    ensure_schema(db)
    r = db.one("SELECT * FROM runs WHERE id=?", (run_id,))
    if r is None:
        return
    try:
        models = _dict(json.loads(r["models"] or "{}"))
    except ValueError:
        models = {}
    model = str(r["model"] or "")
    if models:
        model = max(models, key=lambda n: _int(_dict(models[n]).get("output_tokens")))
    db.conn.execute(
        "INSERT OR IGNORE INTO task_usage(source,ref,ts,project,task,outcome,model,turns,"
        "input_tokens,output_tokens,cache_read,cache_write,units) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "vm-run",
            f"run:{run_id}",
            r["finished"] or r["started"],
            r["project"],
            r["job_id"],
            r["status"],
            model,
            _int(r["turns"]),
            _int(r["input_tokens"]),
            _int(r["output_tokens"]),
            _int(r["cache_read"]),
            _int(r["cache_write"]),
            _int(r["units"]),
        ),
    )


def summary(db: DB, since: float) -> list[dict[str, Any]]:
    ensure_schema(db)
    out: list[dict[str, Any]] = []
    rows = db.rows(
        "SELECT source, model, outcome, COUNT(*) AS n, AVG(turns) AS avg_turns,"
        " SUM(input_tokens+output_tokens+cache_read+cache_write) AS tokens, SUM(units) AS units"
        " FROM task_usage WHERE ts >= ? GROUP BY source, model, outcome"
        " ORDER BY source, model, outcome",
        (since,),
    )
    for r in rows:
        ok = str(r["outcome"]).lower() in SUCCESS
        out.append(
            {
                "source": r["source"],
                "model": r["model"],
                "outcome": r["outcome"],
                "count": int(r["n"]),
                "avg_turns": float(r["avg_turns"] or 0),
                "tokens": int(r["tokens"] or 0),
                "units": int(r["units"] or 0),
                "units_per_success": (int(r["units"] or 0) / int(r["n"])) if ok else None,
            }
        )
    return out


def calibration(db: DB, since: float) -> dict[str, dict[str, float]]:
    """Observed (input+output+cache_write) tokens per turn, per model family."""
    ensure_schema(db)
    acc: dict[str, list[int]] = {}
    for r in db.rows(
        "SELECT model, turns, input_tokens+output_tokens+cache_write AS t FROM task_usage"
        " WHERE ts >= ? AND turns > 0",
        (since,),
    ):
        a = acc.setdefault(family(str(r["model"] or "")), [0, 0, 0])
        a[0] += int(r["t"] or 0)
        a[1] += int(r["turns"])
        a[2] += 1
    return {
        fam: {"tokens_per_turn": a[0] / a[1], "turns": float(a[1]), "tasks": float(a[2])}
        for fam, a in sorted(acc.items())
    }


def render(rows: list[dict[str, Any]], calib: dict[str, dict[str, float]]) -> str:
    if not rows:
        return "no usage recorded in this period"
    lines = ["source   model                 outcome    n  avg-turns   tokens  units  units/ok"]
    for r in rows:
        upk = r["units_per_success"]
        lines.append(
            f"{r['source']!s:<8} {str(r['model'])[:21]:<21} {str(r['outcome'])[:9]:<9} "
            f"{r['count']:>3} {r['avg_turns']:>10.1f} {r['tokens']:>8} {r['units']:>6} "
            f"{'-' if upk is None else f'{upk:.1f}':>9}"
        )
    if calib:
        lines.append("")
        lines.append("tokens per turn (input+output+cache_write), by model family:")
        for fam, c in calib.items():
            lines.append(
                f"  {fam}: {c['tokens_per_turn']:.0f} over {int(c['turns'])} turns"
                f" ({int(c['tasks'])} tasks; weight {WEIGHTS.get(fam, 15)})"
            )
    return "\n".join(lines)


def since_days(days: float, now: float | None = None) -> float:
    return (time.time() if now is None else now) - days * 86400

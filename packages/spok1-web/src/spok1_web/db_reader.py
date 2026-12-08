"""Read-only view of agentd's learning.db: today's usage, open alerts, next jobs."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class JobInfo:
    name: str
    next_run: float


@dataclass(frozen=True)
class DbSummary:
    units_today: int = 0
    turns_today: int = 0
    open_alerts: int = 0
    next_jobs: tuple[JobInfo, ...] = ()


def start_of_today(now: float | None = None) -> float:
    dt = datetime.fromtimestamp(now if now is not None else time.time()).astimezone()
    return dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _job_name(job_id: str, spec: str) -> str:
    try:
        data: Any = json.loads(spec)
    except ValueError:
        return job_id
    if isinstance(data, dict):
        d: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
        for key in ("name", "title", "description"):
            v = d.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return job_id


class DbReader:
    """Opens the database read-only for each call; a missing or odd database gives zeros."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        conn.row_factory = sqlite3.Row
        return conn

    def summary(self, now: float | None = None) -> DbSummary:
        if not self.path.exists():
            return DbSummary()
        t = now if now is not None else time.time()
        since = start_of_today(t)
        try:
            conn = self._connect()
        except sqlite3.Error:
            return DbSummary()
        try:
            units = turns = alerts = 0
            jobs: list[JobInfo] = []
            try:
                row = conn.execute(
                    "SELECT COALESCE(SUM(units),0) AS u, COALESCE(SUM(turns),0) AS t "
                    "FROM runs WHERE started >= ?",
                    (since,),
                ).fetchone()
                units, turns = int(row["u"]), int(row["t"])
            except sqlite3.Error:
                pass
            try:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM alerts WHERE state='open' AND priority IN ('P1','P2')"
                ).fetchone()
                alerts = int(row["c"])
            except sqlite3.Error:
                pass
            try:
                for r in conn.execute(
                    "SELECT id, spec, next_run FROM jobs WHERE enabled=1 AND done=0 "
                    "AND next_run IS NOT NULL ORDER BY next_run LIMIT 3"
                ):
                    jobs.append(
                        JobInfo(_job_name(str(r["id"]), str(r["spec"])), float(r["next_run"]))
                    )
            except sqlite3.Error:
                pass
            return DbSummary(units, turns, alerts, tuple(jobs))
        finally:
            conn.close()

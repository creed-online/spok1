"""The approval broker, agentd's side (PRD §6.2.3; simplified by owner decision 2026-11-29).

The guard (as spok1) drops a request into the spool when it won't let a step run:
  kind "t3"      a high-risk step (drop a table, delete files, force-push)
  kind "parked"  a step that needs approval, filed at night instead of prompting a sleeping owner

What agentd does with it:
  t3, t3_auto = "with-backup", backup verified  → approved automatically (the agent retries once)
  t3, no verified backup, at night              → parked for the morning
  t3, daytime (or t3_auto off)                  → a card in #approvals: `approve N` · `deny N`
  parked                                        → waits for the morning message
Every morning (end of quiet hours) ONE message lists what was auto-approved overnight and what is
waiting. `approve all` / `approve N` approves parked steps; a job then runs them, once each.
Only the owner's Discord account can approve; an agent can file a request but never decide one.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from spok1_agentd.db import DB

SPOOL = Path("/var/spool/spok1/requests")
APPROVALS = Path("/var/lib/spok1-approvals")
DECISION_TTL = 10 * 60  # an approval of a live request can be used within 10 minutes
PARKED_TTL = 12 * 3600  # an approved parked step can be run within 12 hours
REQUEST_TTL = 30 * 60  # a daytime card with no answer within 30 minutes = denied
PARKED_MAX_AGE = 36 * 3600  # parked steps nobody approved are dropped after 36 hours
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE NOT NULL, tier TEXT NOT NULL,
  tool TEXT, summary TEXT, cwd TEXT, rule TEXT, reason TEXT, agent TEXT, project TEXT,
  code TEXT NOT NULL, backup TEXT, backup_ok INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending', decided REAL, message_id TEXT
);
"""
# states: pending (card posted) · parked · auto (approved automatically) · approved · denied · expired
NEW_COLUMNS = {"kind": "TEXT", "input": "TEXT", "reported": "INTEGER NOT NULL DEFAULT 0"}

SQLITE_FILE = re.compile(r"\bsqlite3\s+(?:-\S+\s+)*([^\s\"';|&]+\.(?:db|sqlite3?|sqlite))\b")


class Poster(Protocol):
    def send(
        self, channel_id: str, content: str, *, mention_user: str | None = None
    ) -> dict[str, Any]: ...


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def project_of(cwd: str) -> str:
    m = re.search(r"/projects/([^/]+)", cwd.replace("\\", "/"))
    return m.group(1) if m else "global"


def make_backup(summary: str, cwd: str, backups: Path, approval_id: int) -> tuple[str, bool]:
    """Best-effort automatic backup before a T3 action. (description, verified)."""
    m = SQLITE_FILE.search(summary)
    if m:
        src = Path(m.group(1))
        if not src.is_absolute():
            src = Path(cwd) / src
        if src.is_file():
            backups.mkdir(parents=True, exist_ok=True)
            dest = backups / f"{approval_id}-{src.name}"
            shutil.copy2(src, dest)
            ok = dest.read_bytes()[:16] == b"SQLite format 3\x00"
            return (
                f"copied {src} → {dest} ({dest.stat().st_size} bytes, verified)"
                if ok
                else f"copied {src} → {dest} (NOT a valid SQLite file)"
            ), ok
        return f"database {src} not found, nothing to back up", True
    if re.search(r"\b(trash-put|git\s+stash)\b", summary):
        return "restorable without a backup", True
    return "no automatic backup for this kind of action", False


def never_quiet(_now: float) -> bool:
    return False


def short(text: object, n: int = 160) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


class Broker:
    def __init__(
        self,
        db: DB,
        poster: Poster | None,
        owner_id: str,
        channel: str | None,
        *,
        spool: Path = SPOOL,
        approvals: Path = APPROVALS,
        backups: Path | None = None,
        clock: Any = time.time,
        t3_auto: str = "off",
        is_quiet: Callable[[float], bool] | None = None,
    ) -> None:
        self.db = db
        self.poster = poster
        self.owner_id = owner_id
        self.channel = channel
        self.spool = spool
        self.approvals = approvals
        self.backups = backups or Path("/var/lib/spok1d/backups")
        self.clock = clock
        self.t3_auto = t3_auto
        self.is_quiet: Callable[[float], bool] = is_quiet or never_quiet
        db.conn.executescript(SCHEMA)
        have = {str(r["name"]) for r in db.rows("PRAGMA table_info(approvals)")}
        for col, decl in NEW_COLUMNS.items():
            if col not in have:
                db.conn.execute(f"ALTER TABLE approvals ADD COLUMN {col} {decl}")

    def now(self) -> float:
        return float(self.clock())

    # ── incoming requests ──────────────────────────────────────────────
    def scan(self) -> list[int]:
        """Take in new spool requests. Returns the new approval ids."""
        new: list[int] = []
        if not self.spool.is_dir():
            return new
        for path in sorted(self.spool.glob("*.json")):
            try:
                req: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            h = str(req.get("hash") or path.stem)
            if self.db.one("SELECT id FROM approvals WHERE hash=?", (h,)) is not None:
                continue
            kind = str(req.get("kind") or "t3")
            cwd = str(req.get("cwd") or "")
            aid = self.db.exec(
                "INSERT INTO approvals(hash,tier,tool,summary,cwd,rule,reason,agent,project,code,created,kind,input) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    h,
                    str(req.get("tier") or ("T2" if kind == "parked" else "T3")),
                    req.get("tool"),
                    req.get("summary"),
                    cwd,
                    req.get("rule"),
                    req.get("reason"),
                    req.get("agent"),
                    project_of(cwd),
                    new_code(),
                    self.now(),
                    kind,
                    json.dumps(req.get("input") or {}),
                ),
            )
            new.append(aid)
            if kind == "parked":
                self._set(aid, "parked")
                self.db.event(
                    "approval.parked", {"id": aid, "rule": req.get("rule")}, project_of(cwd)
                )
                continue
            backup, ok = make_backup(str(req.get("summary") or ""), cwd, self.backups, aid)
            self.db.exec(
                "UPDATE approvals SET backup=?, backup_ok=? WHERE id=?", (backup, int(ok), aid)
            )
            quiet = self.is_quiet(self.now())
            if self.t3_auto == "with-backup" and ok:
                self._set(aid, "auto")
                self._write(h, aid, "approved", DECISION_TTL)
                self.db.event(
                    "approval.auto", {"id": aid, "rule": req.get("rule")}, project_of(cwd)
                )
                if not quiet:
                    self._post(
                        f"✅ Auto-approved #{aid} (backed up first): `{short(req.get('summary'))}` · {backup}"
                    )
            elif self.t3_auto == "with-backup" and quiet:
                self._set(aid, "parked")
                self._write(h, aid, "parked", PARKED_TTL)
                self.db.event(
                    "approval.parked", {"id": aid, "rule": req.get("rule")}, project_of(cwd)
                )
            else:
                self.post_card(aid)
                self.db.event(
                    "approval.requested", {"id": aid, "rule": req.get("rule")}, project_of(cwd)
                )
        return new

    def _set(self, aid: int, state: str) -> None:
        self.db.exec("UPDATE approvals SET state=?, decided=? WHERE id=?", (state, self.now(), aid))

    def _post(self, text: str, mention: bool = False) -> str:
        if self.poster is None or not self.channel:
            return ""
        msg = self.poster.send(self.channel, text, mention_user=self.owner_id if mention else None)
        return str(msg.get("id", ""))

    def card(self, aid: int) -> str:
        r = self.db.one("SELECT * FROM approvals WHERE id=?", (aid,))
        if r is None:
            return f"(approval #{aid} not found)"
        return "\n".join(
            [
                f"🔐 **APPROVAL #{aid}: {r['tier']}** · project {r['project']} · agent {r['agent']}",
                f"Action:  `{str(r['summary'])[:600]}`",
                f"Why:     {r['reason']}",
                f"Where:   `{r['cwd']}`",
                f"Backup:  {'✅' if r['backup_ok'] else '⚠️'} {r['backup']}",
                f"Reply:   `approve {aid}` · `deny {aid}`   (no answer in 30 min = denied)",
            ]
        )

    def post_card(self, aid: int) -> None:
        mid = self._post(self.card(aid), mention=True)
        self.db.exec("UPDATE approvals SET message_id=? WHERE id=?", (mid, aid))

    # ── decisions ──────────────────────────────────────────────────────
    def _write(self, h: str, aid: int, decision: str, ttl: float) -> None:
        self.approvals.mkdir(parents=True, exist_ok=True)
        tmp = self.approvals / f"{h}.json.tmp"
        tmp.write_text(
            json.dumps(
                {
                    "id": aid,
                    "decision": decision,
                    "expires": self.now() + ttl,
                    "decided": self.now(),
                }
            ),
            encoding="utf-8",
        )
        tmp.replace(self.approvals / f"{h}.json")

    def decide(self, aid: int, verb: str, args: list[str] | None = None) -> str:
        """`approve N` / `deny N`. (A confirm code is no longer needed; one is ignored.)"""
        r = self.db.one("SELECT * FROM approvals WHERE id=?", (aid,))
        if r is None:
            return f"No approval #{aid}."
        if r["state"] not in ("pending", "parked"):
            return f"Approval #{aid} is already {r['state']}."
        if verb == "deny":
            self._set(aid, "denied")
            self._write(str(r["hash"]), aid, "denied", PARKED_TTL)
            self.db.event("approval.denied", {"id": aid}, str(r["project"]))
            return f"❌ #{aid} denied. It won't run."
        parked = r["state"] == "parked"
        self._set(aid, "approved")
        self._write(str(r["hash"]), aid, "approved", PARKED_TTL if parked else DECISION_TTL)
        self.db.event("approval.approved", {"id": aid, "parked": parked}, str(r["project"]))
        if parked:
            return f"✅ #{aid} approved. spok1 runs it now and reports back."
        return f"✅ #{aid} approved. The agent may run it once in the next 10 minutes. Tell it to go ahead."

    def approve_all(self) -> tuple[str, list[int]]:
        ids = [
            int(r["id"])
            for r in self.db.rows("SELECT id FROM approvals WHERE state='parked' ORDER BY id")
        ]
        for aid in ids:
            self.decide(aid, "approve")
        if not ids:
            return "Nothing is waiting for approval.", []
        return f"✅ Approved {len(ids)} parked step(s): " + ", ".join(
            f"#{i}" for i in ids
        ) + ". spok1 runs them now and reports back.", ids

    def resume_jobs(
        self, ids: list[int], allowed_cwd: Callable[[str], bool]
    ) -> list[dict[str, Any]]:
        """Agent jobs that run approved parked steps, one job per folder."""
        by_cwd: dict[str, list[Any]] = {}
        for aid in ids:
            r = self.db.one("SELECT * FROM approvals WHERE id=? AND state='approved'", (aid,))
            if r is not None and r["kind"] in ("parked", "t3") and allowed_cwd(str(r["cwd"])):
                by_cwd.setdefault(str(r["cwd"]), []).append(r)
        jobs: list[dict[str, Any]] = []
        for cwd, rows in by_cwd.items():
            steps = "\n".join(
                f"{n}. Tool: {r['tool']}\n   Input (use EXACTLY this): {r['input']}\n   It was parked because: {r['reason']}"
                for n, r in enumerate(rows, 1)
            )
            jobs.append(
                {
                    "id": f"resume-{rows[0]['id']}",
                    "project": str(rows[0]["project"]),
                    "type": "agent-run",
                    "agent": None,
                    "model": "sonnet",
                    "max_turns": 20,
                    "priority": "P2",
                    "cwd": cwd,
                    "prompt": (
                        "While the owner was asleep, spok1's guard parked these steps. The owner has "
                        "now approved them; each may run ONCE, exactly as written.\n\n"
                        f"{steps}\n\nRun each step with the same tool and the exact same input (don't "
                        "change a character or add flags). If a step was part of a bigger task (for "
                        "example pushing a branch so a draft PR can be opened), finish only what is "
                        "directly needed for it. Then report in at most 3 lines what ran and the result."
                    ),
                }
            )
        return jobs

    # ── the morning message ────────────────────────────────────────────
    def morning_report(self) -> str | None:
        rows = self.db.rows(
            "SELECT * FROM approvals WHERE reported=0 AND state IN ('auto','parked') ORDER BY id"
        )
        if not rows:
            return None
        auto = [r for r in rows if r["state"] == "auto"]
        parked = [r for r in rows if r["state"] == "parked"]
        lines = ["🌅 **Overnight approvals**"]
        if auto:
            lines.append(f"✅ Approved automatically ({len(auto)}), each backed up first:")
            lines += [
                f"• #{r['id']} `{short(r['summary'])}` · backup {'✅' if r['backup_ok'] else '⚠️'} {short(r['backup'], 160)}"
                for r in auto
            ]
        if parked:
            lines.append(f"⏸️ Waiting for you ({len(parked)}):")
            lines += [
                f"• #{r['id']} `{short(r['summary'])}` ({short(r['reason'], 80)})" for r in parked
            ]
            lines.append("Reply `approve all`, or `approve N` / `deny N`.")
        text = "\n".join(lines)[:1900]
        if self._post(text, mention=bool(parked)) or self.poster is None:
            for r in rows:
                self.db.exec("UPDATE approvals SET reported=1 WHERE id=?", (r["id"],))
        return text

    def expire(self) -> list[int]:
        """Deny daytime cards nobody answered in 30 minutes; drop stale parked steps; clean up."""
        out: list[int] = []
        stale = self.db.rows(
            "SELECT id, hash, project FROM approvals WHERE (state='pending' AND created < ?) OR (state='parked' AND created < ?)",
            (self.now() - REQUEST_TTL, self.now() - PARKED_MAX_AGE),
        )
        for r in stale:
            self._set(int(r["id"]), "expired")
            self._write(str(r["hash"]), int(r["id"]), "denied", DECISION_TTL)
            self.db.event("approval.expired", {"id": r["id"]}, str(r["project"]))
            out.append(int(r["id"]))
        cutoff = self.now() - 2 * 86400
        for folder in (self.spool, self.approvals):
            if folder.is_dir():
                for f in folder.iterdir():
                    try:
                        if f.stat().st_mtime < cutoff:
                            f.unlink()
                    except OSError:
                        pass
        return out

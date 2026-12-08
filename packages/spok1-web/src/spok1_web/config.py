"""Settings for spok1-web, from the environment or /etc/spok1/web.env."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENV_FILE = Path("/etc/spok1/web.env")
DEFAULT_ROOTS = "/home/spok1/.claude/projects"
DEFAULT_DB = "/var/lib/spok1d/learning.db"


@dataclass(frozen=True)
class Settings:
    owner: str = ""
    roots: tuple[Path, ...] = (Path(DEFAULT_ROOTS),)
    db: Path = Path(DEFAULT_DB)
    host: str = "127.0.0.1"
    port: int = 8090
    dev: bool = False
    units_cap: int = 4000  # the daily budget shown as the usage bar


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def read_env_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE file (systemd EnvironmentFile style). Missing file is fine."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip("\"'")
    return out


def load_settings(
    env: Mapping[str, str] | None = None, env_file: Path | None = DEFAULT_ENV_FILE
) -> Settings:
    """The process environment wins over the env file."""
    merged: dict[str, str] = read_env_file(env_file) if env_file else {}
    merged.update(os.environ if env is None else env)
    roots = tuple(
        Path(p) for p in merged.get("SPOK1_WEB_ROOTS", DEFAULT_ROOTS).split(os.pathsep) if p
    )
    try:
        port = int(merged.get("SPOK1_WEB_PORT", "8090"))
    except ValueError:
        port = 8090
    try:
        cap = int(merged.get("SPOK1_WEB_UNITS_CAP", "4000"))
    except ValueError:
        cap = 4000
    return Settings(
        owner=merged.get("SPOK1_WEB_OWNER", "").strip(),
        roots=roots or (Path(DEFAULT_ROOTS),),
        db=Path(merged.get("SPOK1_WEB_DB", DEFAULT_DB)),
        host=merged.get("SPOK1_WEB_HOST", "127.0.0.1"),
        port=port,
        dev=_truthy(merged.get("SPOK1_WEB_DEV")),
        units_cap=cap if cap > 0 else 4000,
    )

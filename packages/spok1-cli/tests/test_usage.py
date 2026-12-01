from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from spok1_cli import capture, sessions, transcript


def _line(msg_id: str, model: str, **usage: int) -> str:
    message: dict[str, Any] = {"id": msg_id, "model": model, "usage": usage, "content": []}
    return json.dumps({"type": "assistant", "isSidechain": False, "message": message})


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_usage_dedupe_synthetic_subagents_malformed(tmp_path: Path) -> None:
    main = tmp_path / "proj" / "sess1.jsonl"
    u = {
        "input_tokens": 3,
        "output_tokens": 100,
        "cache_creation_input_tokens": 50,
        "cache_read_input_tokens": 1000,
    }
    _write(
        main,
        [
            _line("m1", "claude-sonnet-5-5", **u),
            _line("m1", "claude-sonnet-5-5", **u),  # same message, second content block
            "not json {{",
            "[1, 2]",
            _line("syn", "<synthetic>", input_tokens=0, output_tokens=0),
            _line("m2", "claude-sonnet-5-5", **u),
        ],
    )
    _write(
        tmp_path / "proj" / "sess1" / "subagents" / "agent-a.jsonl",
        [_line("s1", "claude-haiku-5", input_tokens=7, output_tokens=9), _line("m1", "x", **u)],
    )
    result = transcript.usage(main)
    assert result["turns"] == 3
    assert result["models"]["claude-sonnet-5-5"] == {
        "turns": 2,
        "input_tokens": 6,
        "output_tokens": 200,
        "cache_read": 2000,
        "cache_write": 100,
    }
    assert result["models"]["claude-haiku-5"]["turns"] == 1
    assert "<synthetic>" not in result["models"]


def test_usage_missing_file(tmp_path: Path) -> None:
    assert transcript.usage(tmp_path / "nope.jsonl") == {"turns": 0, "models": {}}


def _render(usage: dict[str, Any]) -> dict[str, Any]:
    marker = sessions.Marker(session_id="abc", transcript_path="t")
    text = capture.render_episode(
        {"title": "T"},
        episode_id="e",
        machine="m",
        marker=marker,
        digest=transcript.Digest("x", 2, 2, []),
        when=datetime(2026, 11, 26, tzinfo=UTC),
        usage=usage,
    )
    front: dict[str, Any] = yaml.safe_load(text.split("---\n")[1])
    return front


def test_frontmatter_has_usage_shape() -> None:
    models = {
        "claude-sonnet-5-5": {
            "turns": 30,
            "input_tokens": 1200,
            "output_tokens": 8000,
            "cache_read": 900000,
            "cache_write": 40000,
        }
    }
    front = _render({"turns": 30, "models": models})
    assert front["signals"]["usage"] == {"turns": 30, "models": models}
    assert front["signals"]["user_turns"] == 2


def test_frontmatter_omits_usage_when_empty() -> None:
    assert "usage" not in _render({"turns": 0, "models": {}})["signals"]

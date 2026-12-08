"""Memory budget, mid-file tail, redaction patterns, rewrite detection and cache limits."""

from __future__ import annotations

import json
import os
import tracemalloc
from pathlib import Path

from spok1_web import transcripts
from spok1_web.transcripts import LONG_OMITTED, MAX_LINE, Store, redact

from .builders import SID, T0, Clock, asst, line, meta, user, write


def _text(i: int, pad: str = "") -> str:
    return asst(i, [{"type": "text", "text": f"m{i} {pad}"}], f"id{i}")


def _store(tmp_path: Path, lines: list[str], tail: str = "\n") -> tuple[Store, Path]:
    root = tmp_path / "r"
    path = root / "p" / f"{SID}.jsonl"
    write(path, lines, tail=tail)
    return Store([root], now=Clock(T0)), path


def test_tail_mid_file_across_many_windows_and_growth(tmp_path: Path) -> None:
    pad = "y" * 300
    store, path = _store(tmp_path, [_text(i, pad) for i in range(3000)], tail="\n{part")
    full = store.events(SID, SID, -1, 10_000)
    assert len(full) == 3000
    # blocks of 4 KB: the file is ~250 windows long, lines straddle block edges
    for n in (1, 7, 100, 1500):
        assert store.tail(SID, SID, n, block=4096) == full[-n:]
    with path.open("a", encoding="utf-8") as fh:  # finish the partial line and add more
        fh.write('"}\n' + "\n".join(_text(i, pad) for i in range(3000, 3010)) + "\n")
    grown = store.events(SID, SID, -1, 10_000)
    assert len(grown) == 3010
    assert store.tail(SID, SID, 25, block=4096) == grown[-25:]
    assert store.tail(SID, SID, 4000, block=4096) == grown


def test_tail_read_cap_returns_only_what_was_read(tmp_path: Path) -> None:
    store, _ = _store(tmp_path, [_text(i, "z" * 500) for i in range(2000)])
    full = store.events(SID, SID, -1, 10_000)
    got = store.tail(SID, SID, 10_000, block=4096, cap=64 * 1024)
    assert 0 < len(got) < 200 and got == full[-len(got) :]


def test_long_line_becomes_placeholder(tmp_path: Path) -> None:
    huge = "q" * (MAX_LINE + 1000)
    lines = [_text(0), _text(1, huge), _text(2), _text(3)]
    store, _ = _store(tmp_path, lines)
    ev = store.events(SID, SID, -1, 100)
    assert [e.text.split()[0] if e.text != LONG_OMITTED else e.text for e in ev] == [
        "m0",
        LONG_OMITTED,
        "m2",
        "m3",
    ]
    assert store.tail(SID, SID, 10) == ev
    assert store.tail(SID, SID, 2) == ev[-2:]
    assert store.tail(SID, SID, 10, block=64 * 1024) == ev
    # the summary skips it too and still counts the later turns
    assert store.sessions()[0].turns == 3


def test_long_first_line_placeholder(tmp_path: Path) -> None:
    store, _ = _store(tmp_path, [_text(0, "q" * (MAX_LINE + 10)), _text(1)])
    ev = store.tail(SID, SID, 10, block=64 * 1024)
    assert next(e.text for e in ev) == LONG_OMITTED and len(ev) == 2


def test_memory_budget_on_large_transcript(tmp_path: Path) -> None:
    pad = "w" * 2000
    root = tmp_path / "r"
    path = root / "p" / f"{SID}.jsonl"
    path.parent.mkdir(parents=True)
    with path.open("w", encoding="utf-8") as fh:
        for i in range(30_000):  # ~70 MB
            fh.write(_text(i, pad) + "\n")
            if i == 20_000:  # a 5 MB line in the middle
                fh.write(_text(i, "v" * (5 << 20)) + "\n")
    assert path.stat().st_size > 60 << 20
    store = Store([root], now=Clock(T0))
    tracemalloc.start()
    try:
        store.sessions()
        store.tail(SID, SID, 300)
        store.events(SID, SID, 29_000 * 1000, 500)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 40 << 20, f"peak {peak / 2**20:.1f} MB"


def test_redaction_patterns_keep_names_drop_values() -> None:
    cases = {
        '{"api_key": "abc123SECRETVALUE", "n": 1}': ("abc123SECRETVALUE", '"api_key"'),
        '{\\"db-password\\": \\"hunter2xyz\\"}': ("hunter2xyz", "db-password"),
        "export AZURE_STORAGE_KEY=Zm9vYmFyYmF6 && go": ("Zm9vYmFyYmF6", "AZURE_STORAGE_KEY="),
        "DB_CONNECTION_STRING=Server=x;Pwd=y": ("Pwd=y", "DB_CONNECTION_STRING="),
        "id AKIAABCDEFGHIJKLMNOP end": ("AKIAABCDEFGHIJKLMNOP", "id"),
        "DefaultEndpointsProtocol=https;AccountKey=QWJj+ZGVm/ghi==;x=1": ("QWJj", "AccountKey="),
        "https://blob.example/x?sv=1&sig=AbCdEf%2Fgh&se=2": ("AbCdEf", "&sig=[redacted]"),
        "postgres://admin:s3cretpw@db.host:5432/app": ("s3cretpw", "admin:[redacted]@db.host"),
    }
    for text, (secret, kept) in cases.items():
        out = redact(text)
        assert secret not in out, (text, out)
        assert kept in out, (text, out)
    assert redact("plain text, no secrets: key words and token ring") == (
        "plain text, no secrets: key words and token ring"
    )


def test_new_patterns_applied_to_event_text(tmp_path: Path) -> None:
    secret = "ZZtopSecretValue99"
    store, _ = _store(
        tmp_path,
        [
            user(0, f'cfg {{"client_secret": "{secret}"}}'),
            asst(1, [{"type": "text", "text": f"MY_API_KEY={secret} postgres://u:{secret}@h/d"}]),
        ],
    )
    blob = " ".join(e.text for e in store.events(SID, SID))
    assert secret not in blob and "client_secret" in blob and "MY_API_KEY=" in blob


def test_cwd_kind_and_model_are_cleaned(tmp_path: Path) -> None:
    secret = "ghp_ABCDEFGHIJKLMNOP1234567890"
    root = tmp_path / "r"
    proj = root / "p"
    top = line("user", 0, {"role": "user", "content": "hi"}, cwd=f"/w/{secret}")
    write(proj / f"{SID}.jsonl", [top])
    sub = proj / SID / "subagents" / "agent-aX.jsonl"
    write(sub, [line("user", 1, {"role": "user", "content": "x"}, cwd=f"/w/{secret}")])
    meta(sub, agentType=f"coder-{secret}", model=f"opus-{secret}", description="d")
    store = Store([root], now=Clock(T0))
    for a in store.tree(SID):
        assert secret not in f"{a.project_dir} {a.kind} {a.model} {a.title}", a
    assert store.tree(SID)[0].project_dir.startswith("/w/")


def test_first_prompt_is_capped(tmp_path: Path) -> None:
    store, path = _store(tmp_path, [user(0, "A" * 5000)])
    store.sessions()
    summ = store._cache[str(path)]  # pyright: ignore[reportPrivateUsage]
    assert len(summ.first_prompt or "") == 500


def test_rewritten_file_is_reparsed(tmp_path: Path) -> None:
    store, path = _store(tmp_path, [_text(i) for i in range(50)])
    assert store.sessions()[0].turns == 50
    assert len(store.events(SID, SID, -1, 1000)) == 50
    # replace with different content of a LARGER size and the same first line length class
    write(path, [user(0, "different start")] + [_text(100 + i) for i in range(80)])
    again = store.sessions()[0]
    assert again.turns == 80
    assert len(store.events(SID, SID, -1, 1000)) == 81
    assert store.tail(SID, SID, 1000)[0].text == "different start"


def test_caches_are_bounded(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setattr(transcripts, "_CACHE_MAX", 5)  # type: ignore[attr-defined]
    root = tmp_path / "r"
    for i in range(12):
        write(root / "p" / f"s{i}.jsonl", [_text(0)])
        os.utime(root / "p" / f"s{i}.jsonl", (T0 + i, T0 + i))
    store = Store([root], now=Clock(T0))
    store.sessions(limit=50)
    assert len(store._cache) <= 5 and len(store._sigs) <= 5  # pyright: ignore[reportPrivateUsage]


def test_seq_stride_is_opaque_and_increasing(tmp_path: Path) -> None:
    obj = json.loads(_text(1))
    assert obj["type"] == "assistant"
    store, _ = _store(tmp_path, [_text(i) for i in range(5)])
    seqs = [e.seq for e in store.events(SID, SID)]
    assert seqs == sorted(set(seqs)) and seqs[1] - seqs[0] >= 1000

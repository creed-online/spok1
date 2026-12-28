# spok1-web

Mission Control: the spok1 web dashboard (Tailscale-only).

Part of [spok1](../../README.md). See [docs/architecture.md](../../docs/architecture.md#14-code-packages).

## Run it locally (dev mode, read-only)

```
SPOK1_WEB_DEV=1 SPOK1_WEB_ROOTS=/path/to/transcripts SPOK1_WEB_DB=/path/to/learning.db \
  uv run --no-sync spok1-web
```

Open http://127.0.0.1:8090. Dev mode skips the Tailscale login check, but only for requests from
127.0.0.1 or ::1. Without dev mode, set `SPOK1_WEB_OWNER` to the Tailscale login allowed in.
Settings are read from the environment, then `/etc/spok1/web.env`.

## VM checks (after `vm/root-setup.sh`)

spok1d reads transcripts through an ACL. After a new Claude session has started on the VM, check
that the newest transcript is readable by spok1d (new files are created 0600, so the ACL needs a
mask that allows read):

```
sudo -u spok1d head -c1 "$(ls -t /home/spok1/.claude/projects/*/*.jsonl | head -1)"
```

No output and no error means it works. `Permission denied` means the default ACL mask is missing.

The service refuses to start (exit 2, not restarted) when `SPOK1_WEB_OWNER` is empty, or when the
host is not loopback. Dev mode refuses to start when an owner is set.

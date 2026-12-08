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

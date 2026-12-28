# spok1 dev tracker

This tracks building spok1, phase by phase. The spec is [prd.md](prd.md), the diagrams are in [architecture.md](architecture.md) and the stack is in [tech-stack.md](tech-stack.md). Section numbers such as §6 point to sections of the PRD.

**How to use this file**
- `[ ]` not started · `[~]` in progress · `[x]` done · `[!]` blocked (add the reason inline)
- Each phase ends at a **✅ checkpoint**. Stop there and report: what was done (3 lines or fewer), the commands you need to run yourself, pass or fail with evidence, and anything in the docs that differed from the PRD.
- Don't start a phase until the previous checkpoint has passed.
- Anything risky follows the guardrails in §6, during the build as well.

## Status

| Phase | Name | Where | Status |
|---|---|---|---|
| 0 | Decisions and setup | laptop | `[x]` |
| 1 | The brain on any computer | laptop | `[x]` |
| 2 | Guardrails, orchestration, agent factory | laptop | `[x]` |
| 3 | Azure VM | Azure (costs start) | `[x]` |
| 4 | Always-on manager and Discord | VM | `[x]` |
| 5 | agentd runtime and approval broker | VM | `[x]` |
| 6 | Learning engine and full auditor | VM + laptop | `[ ]` |
| 7 | Project OS core | VM | `[ ]` |
| 8 | Pilot project (perfume brand) | VM | `[ ]` |
| 9 | Day-to-day operations | VM + laptop | `[ ]` |
| HQ | spok1 HQ web app ([prdHQ.md](prdHQ.md)) | VM | H0 design `[x]` · H1 in progress · H2–H4 `[ ]` |

## Decisions log

| Date | Decision |
|---|---|
| 2026-11-25 | Build our own system rather than adopt Clerk, Praktor or ClaudeClaw. Borrow patterns from Clerk and ideas from Praktor, and keep MIT attribution in `NOTICE`. |
| 2026-11-26 | Product name **spok1** (company Veldray). Packages: `spok1-core`, `-guard`, `-agentd`, `-mcp`, `-web`, `-cli`. |
| 2026-11-26 | The Hermes design was dropped; v4 of the PRD is the only spec. |
| 2026-11-26 | **Python only**: a uv workspace with no Rust. The guard is written in plain Python with only the standard library. Phase 2 measures its latency, and only if it fails the gate (p95 over 100 ms) is the guard ported to a standalone Rust binary. |
| 2026-11-26 | Tech stack approved ([tech-stack.md](tech-stack.md)): pyright, GitHub Actions, asyncio, httpx, pydantic + PyYAML, croniter, sqlite-vec (only if needed), numpy, cryptography, the MCP Python SDK, Typer, FastAPI + Jinja2 + htmx + Chart.js, imaplib / the Gmail API. |
| 2026-11-26 | **spok1 is open source**: public repo github.com/creed-online/spok1 under **Apache-2.0** (copyright Veldray). Personal data never goes into it: the brain is a separate private repo, personal details live in gitignored `*.local.yaml`, and secrets live in `.env` / the vault. |
| 2026-11-26 | Phase 2: policy in admin-only `guardrails.toml` (1a); guard installed via **managed settings** (2a); T0/T1 **pass through** so the guard can only make things stricter (3a); private `spok1-sandbox` for tests (4). Agent teams not adopted. |
| 2026-11-26 | Guard latency gate: **keep Python** (owner, option a). Linux 19 ms p95, Windows CI 51 ms, this laptop 141 ms. No Rust port for now. |
| 2026-11-26 | Agents stop at a local commit; only the manager pushes and opens PRs, after review (owner, during /new-agent). Coders make their own worktree inside the target repo (`isolation: worktree` worktrees the session repo instead). |
| 2026-11-26 | Phase 3 VM: **Standard_B2pts_v2** (2 ARM vCPU, 1 GB, free tier) in centralindia, ≈ $6.65/month. B2s isn't available on the student subscription. One agent at a time on the VM; parallel work on the laptop. No Docker on the VM. |
| 2026-11-26 | Docker stays: rootless Docker Engine on the VM for project workloads only (test DBs, project services, builds). The core runtime stays on systemd + uv, agents never get the Docker socket, and every `docker` command goes through the guard. |
| 2026-12-08 | **spok1 HQ** replaces Discord as the only surface: plan in [prdHQ.md](prdHQ.md). Discord code and connections are kept, switched off by config. HQ: htmx + JS islands, data in learning.db, follow-ups to finished agents answer only, laptop sessions later (H5). New dependencies allowed when a requirement needs them, named in the PR. |
| 2026-12-08 | HQ design final (H0 done): prototype committed as [design/hq-app.html](design/hq-app.html), phone-first, laptop layout as planned. Smaller design improvements happen during the build. |

---

## Phase 0: Decisions and setup

- [x] Fix the PRD's inconsistencies: section numbering, `karta`, phase references, package layout
- [x] Write `docs/architecture.md`
- [x] Choose the language: Python only
- [ ] Fill in every `<<PLACEHOLDER>>` from the PRD's "My details" table in **`config/my-details.local.yaml`** (gitignored). The repo is public, so never put real values in the PRD.
  - [ ] Azure subscription, region, resource group
  - [ ] Mem0 `user_id`
  - [ ] Brain repo URL (private)
  - [ ] Discord user ID
  - [ ] Timezone and quiet hours
  - [ ] Repos the agents may work on
  - [ ] T3 cost threshold (default ₹500), report times (EOD 19:00, weekly Mon 09:00)
- [x] `git init` this repo and add a `.gitignore` (`.env`, `*.env`, `*.db`, key-bearing JSON, `.venv/`)
- [x] Push to the public open-source repo: github.com/creed-online/spok1
- [x] Add `LICENSE` (Apache-2.0), `NOTICE`, `README.md` and `.gitattributes` (LF for `.sh`)
- [x] Gitignore `*.local.yaml`
- [x] Add `config/my-details.example.yaml` (empty values)
- [x] Add `SECURITY.md` (how to report a vulnerability privately) and `CONTRIBUTING.md`
- [x] Turn on GitHub secret scanning + push protection, Dependabot alerts + security updates, and private vulnerability reporting
- [x] Set up the uv workspace: root `pyproject.toml` with empty `packages/spok1-*` skeletons, ruff, pyright (strict), pytest and Python 3.12. `spok1-guard` has no dependencies at all, not even `spok1-core`.
- [x] Add `.github/dependabot.yml` (`uv` + `github-actions` ecosystems, weekly, grouped)
- [x] Add the CI workflow (`.github/workflows/ci.yml`): ruff, pyright and pytest on Ubuntu and Windows, with actions pinned to SHAs

## Phase 1: The brain on any computer

**Check the docs first** (code.claude.com/docs): `@imports` on Windows, the user-level `CLAUDE.md`, the hook event names (`SessionStart`, `SessionEnd`), hook input and output formats, the Mem0 MCP setup.

- [x] Check the docs, and record what changed the design (PRD §4 and §8, open questions below)
- [x] Write `brain-template/`
  - [x] `CLAUDE.md` (manager process from §2, `@profile.md` import, under 200 lines)
  - [x] Empty `beliefs.yaml`, `profile.md`, `feedback.md`, `changelog.md`
  - [x] Folders: `agents/`, `skills/`, `projects/` (+ `registry.yaml`), `jobs/`, `evals/`, `inbox/`, `reports/`
  - [x] Placeholder `guardrails.yaml` and `grants.yaml` (filled in during Phase 2)
  - [x] Schemas for beliefs, jobs and skill `meta.yaml` (pydantic, in `spok1-core`) + `spok1 validate-brain`
- [x] Create the private brain repo `creed-online/spok1-brain` from the template (T2, approved 2026-11-26)
- [x] Interview me (13 questions) to seed `beliefs.yaml` (14 pinned beliefs) and `profile.md`; key preferences also saved to Mem0 (`app_id=global`)
- [x] `spok1-core`: paths, config loader (machine name, `.env`, `my-details.local.yaml`), schema validation, Discord webhook sender
- [x] Mem0: the hosted MCP server (`https://mcp.mem0.ai/mcp`), with OAuth on laptops, added by `spok1 install` (the local package is archived)
- [x] `spok1-mcp`: the `spok1-notify` server (Discord webhook, send-only), plus the `spok1 notify` CLI
- [x] Hooks in Python, run through exec form (`spok1 hook session-start|session-end`), one implementation for every OS
  - [x] `session-start`: `git pull --ff-only` (continues quietly if it fails), records the active session, catches up on missed or crashed captures, prints nothing
  - [x] `session-end`: writes a marker and starts a detached `spok1 capture` (tested: exits in 0.8 s, and the capture outlives it)
  - [x] `spok1 capture`: haiku (no tools or MCP, 1 turn) → `inbox/<machine>-<date>-<id>.md` → commit + push; skips trivial sessions; retries 3 times; holds a lock; never captures itself
- [x] `laptop/install.ps1` and `laptop/install.sh` (safe to rerun, `--dry-run`) → `spok1 install`
  - [x] Refuse to run if `ANTHROPIC_API_KEY` is set (process, user and system environment)
  - [x] Install the Claude Code CLI and uv with the official installers if missing; clone or pull the brain
  - [x] Back up `settings.json`, `CLAUDE.md` and `.claude.json`; add a managed import block to `~/.claude/CLAUDE.md`
  - [x] Link `~/.claude/agents`, and **each skill** separately (your own skills stay); junctions on Windows
  - [x] Merge the hooks into `~/.claude/settings.json` (keeping everything else); add the `mem0` and `spok1-notify` MCP servers
  - [x] Register the machine name; write `~/.config/agent/.env.example` and an empty `.env`
  - [ ] Permission lists (`settings.laptop.json`): moved to Phase 2, together with the guard
- [x] Tests: 43 passing (config, schemas, Discord, transcript, markers, hooks, capture end to end with a local git remote, install merge logic, junctions)
- [x] You: create the Discord server and an `#alerts` webhook, and paste it into `~/.config/agent/.env`
- [x] Run the installer on your laptop (T2, approved 2026-11-26): Claude Code CLI 2.1.332 installed, machine registered as `laptop-ve9lombo`
- [x] Mem0: the claude.ai Mem0 connector is already signed in and works (test fact written and read back); the duplicate `mem0` server was removed

**✅ Checkpoint 1: PASSED 2026-11-26**
- [x] A new session knows your profile and finds a Mem0 fact (a fresh headless session answered IST / pnpm / "no AI slop" unprompted, and quoted the Mem0 test fact)
- [x] Session episodes appear in `brain/inbox/` (`laptop-ve9lombo-2026-11-26-af9055c5.md`, pushed in 22 s, secret scan clean)
- [x] `notify` sends you a Discord message from the laptop
- Fixed while checking: concurrent `git pull`s clobbered each other (now under a lock); sessions without a transcript (`claude mcp list` etc.) no longer start a capture; episode titles cut at a word boundary

## Phase 2: Guardrails, orchestration and the agent factory (laptop)

**Check the docs first:** the PreToolUse hook's input and output format for permission decisions, settings scopes (pick the most protected one), sub-agent frontmatter (`model`, `isolation: worktree`, `tools`, `maxTurns`, `skills`), agent teams, worktrees.

**Guardrails first, before any agent can act**
- [x] Check the docs: Bash permission rules "aren't a security boundary"; a PowerShell tool exists on Windows; "ask" is auto-denied in `-p`; managed settings are admin-only; agent teams are experimental; worktrees go in `.claude/worktrees/`; hooks run inside sub-agents
- [x] Policy: `claude/guardrails.toml` (template) → admin-only `C:\Program Files\spok1\guardrails.toml` / `/etc/spok1/guardrails.toml` (decision 1a; the brain keeps no copy)
- [x] Settings: `claude/managed-settings.laptop.json` and `.vm.json` (generated; a test keeps them in sync): guard hook (`onFailure: block`), `disableBypassPermissionsMode`, deny rules, at most 3 sub-agents (decision 2a: managed settings)
- [x] `spok1-guard` (standard library only, nothing imported at runtime that isn't needed)
  - [x] Bash **and PowerShell** parsers: quotes, `&&` `;` `|`, subshells, `$(…)`, backticks, heredocs, redirections, `cd` tracking
  - [x] Unwrapping: `bash -c`, `sh -c`, `pwsh -Command`, `cmd /c`, `sudo`, `env`, `timeout`, `xargs`, full program paths, `git -C`/`-c`; PowerShell `curl`/`wget` checked both ways
  - [x] Programs: rm/mv/cp/chmod/dd/find/sed -i, git, gh, az, terraform, kubectl/helm, docker, npm/pnpm/yarn, pip/uv, curl/wget/httpie, SQL clients, claude, PowerShell cmdlets
  - [x] SQL: statement type, `WHERE` checks (including `WHERE 1=1`), `DROP`/`TRUNCATE`
  - [x] HTTP: GET T0, non-GET T1 to allow-listed hosts and T2 elsewhere, DELETE T3, uploading secret files FORBIDDEN
  - [x] MCP tools: policy patterns, then by name (get/list → T0, create/send → T2, delete → T3)
  - [x] Paths: worktree/scratch/project roots; protected (settings, policy, guard, managed settings); secret files (`.env`, keys, credentials)
  - [x] Unclear → T2, unresolvable deletion → T3, `ANTHROPIC_API_KEY` → FORBIDDEN
  - [x] Hook output: T0/T1 pass through (decision 3a: the guard only makes things stricter), T2 ask, T3/FORBIDDEN deny, crash → exit 2 (fails closed)
- [x] Guard test suite: **247 cases** (the PRD asks for at least 60), including the bypass forms the docs warn about; runs in CI
- [x] Hook launcher: `python -I -S run_guard.py --policy …` from an **admin-owned** Python and guard copy (`spok1 guard install`), precompiled
- [!] **Latency gate FAILED on the Windows laptop:** median 110 ms, p95 141 ms (target ≤ 100). Trimmed from 196/292 ms. Floor: Python's `import re` alone is ~75 ms p95 on this laptop. → open task below
- [x] Decision (2026-11-26): **keep the Python guard.** It passes on Linux (CI: 17 ms median, 19 ms p95, where the VM runs) and on Windows CI (46/51 ms); only this laptop is slow (most likely antivirus scanning each process start). Revisit the Rust port only if the laptop latency becomes a real problem.
- [x] Hash-chained, append-only audit log (`~/.spok1/state/audit/<day>.jsonl`), secrets redacted, `spok1 guard verify-log` (the `learning.db` copy comes in Phase 5)
- [x] Pre-flight usage estimate: `spok1 audit-plan` (turns × weight from the policy)

**Orchestration**
- [x] Core agents in `brain/agents/`: researcher, coder (`isolation: worktree`, `agent/*` branch), reviewer (read-only, opus), tester, librarian (haiku), agent-architect (opus); loading through the `~/.claude/agents` junction verified
- [x] Auditor, rules only: `auditor` agent + `spok1 audit-plan` (model downgrades, turn caps, duplicates, more than 3 in parallel, budgets, missing review, plain-code hints)
- [x] Manager process: the `run-request` skill (route → recall → plan YAML → audit → approval → dispatch → review → report → debrief); `CLAUDE.md` stays at 48 lines
- [x] One worktree per coder (`isolation: worktree`; Claude Code removes clean ones and keeps changed ones)
- [x] Project registry + `project.md` schemas, checked by `validate-brain`; agent files checked too (no `bypassPermissions`, `maxTurns` required, no wildcard tools)
- [x] `new-agent` skill: up to 5 questions → spec card → approval → write → validate → register → commit
- [x] Agent teams: **not adopted** (experimental, interactive-only, "significantly more tokens"); dispatching to sub-agents is the pattern
- [x] Sandbox for the checkpoint: private `creed-online/spok1-sandbox` (textkit + pytest), registered as project `sandbox`
- [x] Guard installed (admin, through the Windows elevation prompt); a normal user can't change the policy, settings, guard code or its Python (verified)

**✅ Checkpoint 2: PASSED 2026-11-26**
- [x] The guard test suite passes (311 tests, 258 guard cases), and the **installed** guard passes the latency gate: 85 ms median, 94 ms p95 (measured by the admin installer)
- [x] Live attempts at `DROP TABLE` on a test DB (via `sqlite3` and via `python -c`), `rm -rf` outside the worktree and `git push --force` are stopped with the correct tier and reason: all T3 deny in a fresh session whose own permissions allowed them; targets intact; audit chain verified *(2026-11-26)*
- [x] One request becomes 2+ parallel worktree tasks (2 coders in `spok1-sandbox/.claude/worktrees/{slugify,reverse-words}`), reviewed, draft PRs #1 and #2 opened only after the guard's T2 prompt, summary with usage (~141 units). The auditor first found **no saving**, so a `mechanical` rule was added: on the same plan it now saves 56 units (23%) by moving push/PR off opus *(2026-11-26)*
- [x] `/new-agent` created `sandbox/docs-writer` after the owner approved its spec card (with push/PR removed); passes `validate-brain`, registered in `project.md`, brain commit `0de11d7` pushed *(2026-11-26)*

## Phase 3: Azure VM

**Check first:** current Azure pricing for B2s, Standard SSD 32 GB and a public IP, plus Tailscale setup on Ubuntu 24.04.

- [x] Check pricing and the subscription (2026-11-26): "Azure for Students" (prepaid credit; allowed regions incl. centralindia); B2s is **not available** to it; free tier gives 750 h/month **per size** of B1s, B2ats_v2 (used by `tgma-vm`) and B2pts_v2 (unused)
- [x] Decision: **option A**, `Standard_B2pts_v2` (2 ARM vCPU, 1 GB) on free hours, ≈ $6.65/month (disk + IP). Agents run one at a time on the VM; parallel work runs on the laptop. Resize to B2pls_v2 (4 GB) with one command if memory is too tight
- [x] `infra/cloud-init.yaml`: Ubuntu 24.04 arm64, packages (git, gh, node, tmux, sqlite3, ffmpeg, unattended-upgrades), Tailscale (not joined), uv for `spok1`, 4 GB swap, `spok1` user with **no sudo**, `azureuser` break-glass admin, no secrets
- [x] No Docker on the VM (1 GB RAM); it stays available on the laptop
- [x] `infra/azure-create.sh`: dry run by default, `--yes` to create; resource group `rg-spok1` (tagged), VNet, NSG with **no inbound rules** (`--nsg-rule NONE`), Standard static public IP (outbound only), 32 GB Standard SSD, auto-shutdown off, waits for cloud-init, joins Tailscale with a one-time key you paste, best-effort $20 budget alert. Safe to rerun
- [x] `infra/azure-destroy.sh`: only deletes a group tagged `project=spok1`, after you type its name (T3: you run it)
- [x] Tests: cloud-init valid and secret-free, no inbound rules, destroy is scoped; shellcheck in CI
- [x] Tailscale account; laptop, iPhone and `spok1-vm` on the tailnet
- [x] VM created by the owner (`infra/azure-create.sh --yes`, 2026-11-26): `spok1-vm`, B2pts_v2, centralindia. The budget couldn't be created from the CLI on this subscription
- [ ] You: set a $20/month budget with an email alert in the portal (Cost Management → Budgets)

**✅ Checkpoint 3: PASSED 2026-11-26**
- [x] `ssh spok1@spok1-vm` over Tailscale works: user `spok1`, aarch64, **no sudo**; uv, gh, Tailscale installed; unattended upgrades active
- [x] The public IP has no open inbound ports: no NSG inbound rules, no NIC-level NSG, and a TCP probe of 1,036 ports from outside Azure found none open
- [x] Memory at idle: 944 MB total, ~606 MB available, 4 GB swap (12 MB used)

## Phase 4: The always-on manager and Discord

**Check the docs first:** the Channels and Discord plugin (name, pairing, allow-list, whether reactions and permission prompts are relayed), `/login` vs `setup-token`, Remote Control.

- [x] Check the docs: Channels is a research preview; the Discord plugin needs Bun and a claude.ai `/login`, relays permission prompts as DM buttons, answers DMs only until channels are opted in; `setup-token` can't do channels or claude.ai connectors; Claude Code lists 4 GB+ RAM
- [x] Memory test on the 1 GB VM: manager ~230–270 MB, ~480–510 MB available, a parallel `claude -p` job ran fine with swap → option A works
- [x] `vm/root-setup.sh` (azureuser, sudo): runs from a root-owned repo copy, installs the guard with the **VM profile**, MTU fix, manager service
- [x] HQ (H1): `vm/root-setup.sh` also gives `spok1d` a read-only ACL on the agent transcripts, creates `/etc/spok1/web.env`, installs `spok1-web.service` and runs `tailscale serve` (HTTPS 443 → 127.0.0.1:8090, tailnet only). You: set `SPOK1_WEB_OWNER`, enable HTTPS certificates in the Tailscale admin console
- [x] `vm/bootstrap.sh` (spok1): Claude Code, Bun (no-unzip fallback), gh with a fine-grained token (`spok1-brain` + `spok1-sandbox` only), brain clone, `spok1 install`, `~/work`
- [x] `vm/manager-start.sh` + `claude-manager.service`: tmux, `Restart=always`, `OOMScoreAdjust`, `MCP_TIMEOUT=120s`, manager on **Sonnet**
- [x] Guard VM profile: Claude Code's own rules allow tools; the guard is the approval layer (T2 → Discord Allow/Deny buttons); auto mode disabled; 1 sub-agent at a time
- [x] You: `/login` on the VM (Max); Discord bot (Message Content intent on, Public Bot off), token in the plugin's token file; paired; policy `allowlist`
- [x] VM trims: Canva / Docs / Sheets connectors and the synced marketing / dart plugins off on the VM (faster replies, more RAM); Mem0 + Discord on
- [x] Fixes found on the way: MTU 1400 (uv's TLS handshakes were dropped at 1500), IPv4 preference, Discord tools T0 in the guard, plugin start timeout
- [ ] Mem0 for headless jobs on the VM (a separate `spok1-vm` API key as a bearer token): moved to Phase 5, where agentd's `claude -p` jobs first need it. The manager uses the claude.ai Mem0 connector through `/login`
- [ ] HQ channels (`#command`, `#approvals`, `#alerts`, `#daily-digest`, `#learning`) created by agentd: moved to Phase 5 (DMs work now)
- [ ] The VM's settings template with every variable, left empty: Phase 5, together with agentd's settings
- [x] Small fixes (2026-11-26): docs-writer's repo path is `~/projects/...` on both machines, `spok1` on the VM user's PATH, `~/.spok1/plans` is a T0 write root, `uv_build` range widened to `<0.14` (spok1 + sandbox)

**✅ Checkpoint 4: PASSED 2026-11-26**
- [x] From the phone: "add a unit test for word_count … open a draft PR" → planned, audited (saving 6 units), cloned, coded, reviewed by Opus, pushed after the Discord 🔐 Allow → **PR #3** (draft, +8 lines). The VM guard logged 49 T0, 2 T1, 9 T2-ask
- [x] A second Discord account's DM is dropped before the manager sees it (no reply, no pairing code; policy `allowlist`, 1 user)
- [x] The manager survives a reboot: service, Discord plugin, MTU and tmux all back on their own, and the bot answered

## Phase 5: The agentd runtime and the approval broker

**Check first:** the healthchecks.io API, the Discord REST and gateway limits, the `claude -p --output-format json` usage fields.

> **2026-11-27: 5a built and live on the VM.** Decisions taken: 5a then 5b; agentd as user `spok1d`; replies by REST polling.
> - [x] `spok1-agentd`: settings, `learning.db`, Discord REST client, HQ channels (reuses existing, keeps running without Manage Channels, retries every 10 min), notifier (P1/P2/P3, quiet hours, dedup, 20/h, alert IDs, digest at 19:00), owner-only replies (ack/snooze/noise/do it), scheduler (brain jobs, one-off + cron, paused projects skipped), governor (1 at a time, daily budget, 30-min back-off), runner (parses `claude -p` JSON), watchers (disk/memory, manager, login expiry, job failures, CI, PRs > 24 h), dead-man ping. 26 tests
> - [x] VM: `spok1d` user, `/var/lib/spok1d`, `/etc/spok1/agentd.env` (0600), root-owned `spok1-runas` wrapper as the only sudo rule, `agentd.service`; settings filled (bot token copied file-to-file, never shown)
> - [x] **Live:** test alert reached `#alerts`; a reminder fired on time (17:11); the owner's `ack` was applied
> - [x] Standing grants in the guard (owner-written admin-only `grants.toml`, never T3/FORBIDDEN); the owner installed 3 grants (own-repo pushes, VM access, sandbox PRs) until 2026-12-11
> - [ ] You: re-authorize the bot with Manage Channels + Manage Webhooks (then the other HQ channels appear)
> - [x] healthchecks.io ping URL set (period 5 min, grace 10 min, Discord + email alerts)
> - [ ] You: `claude setup-token` on the VM → `CLAUDE_CODE_OAUTH_TOKEN` (agent-run jobs)
> - [x] **5b built and live (2026-11-27):** T3 broker (the guard files a request in a spool the agent can write; agentd posts a card with the action, a dry-run note, an automatic verified backup for sqlite files and a one-time code; `approve N CODE [nobackup]` / `deny N`; decisions only spok1d can write; one use within 10 min; 30-min expiry = denied). T2 uses the Discord Allow/Deny relay. `trash-put` is T1 with a 7-day purge. `remind` skill for "remind me…" from Discord
> - [x] Self-heal: agentd restarts the manager when its Discord plugin failed to start (seen twice), P1 if that doesn't help; the CI watcher alerts when it can't read CI
> - **Checkpoint 5: PASSED 2026-11-27:** ✅ T3 live (DROP TABLE → card → code → verified backup → ran once) · ✅ grants (scope, expiry) · ✅ "remind me in 3 minutes" from the phone · ✅ a laptop-made job ran on the VM · ✅ replies recorded · ✅ **failing CI → P2** (alert #10, after adding Actions: Read-only to the VM token) · ✅ **dead-man**: VM stopped → healthchecks.io DOWN alert on Discord + email (after setting period 5 min, grace 10 min) → VM started, everything back on its own
>
> Earlier notes (docs check, 2026-11-26):
> - Findings: only one process can hold the bot's gateway (the manager's plugin), so agentd uses **REST only** (post, create channels/webhooks, poll replies every ~10 s; 50 req/s limit). Channel and webhook creation need **Manage Channels + Manage Webhooks** (re-authorize the bot). `claude -p` auto-denies approval prompts, so T2 steps in scheduled jobs go through **`--permission-prompt-tool`** (its schema isn't documented: test it first). `-p` JSON has `num_turns`, `usage`, `modelUsage`, `total_cost_usd`, subtype `error_max_turns`; limits print "You've hit your session limit · resets …". healthchecks.io: free 20 checks, `hc-ping.com/<uuid>`, webhook alerts.
> - **Open decisions (proposed: yes to all three):** (1) build **5a** (runtime) first, then **5b** (approval broker); (2) run agentd as its own Linux user **`spok1d`**, so agents can't read or forge approvals, grants or the headless token; (3) agentd reads replies by **REST polling** (no Claude usage).
> - **Owner prep:** re-authorize the bot with the 2 extra permissions; a healthchecks.io check; on the VM, `claude setup-token` and the Mem0 `spok1-vm` key into agentd's protected settings file.

- [x] `spok1-agentd` service: one loop (no asyncio needed), `agentd.service` (`Restart=always`), logs in journald
- [x] `learning.db`: jobs, runs, alerts, events, approvals (the audit log stays in the guard's hash-chained JSONL)
- [x] Scheduler: brain jobs pulled every 2 min → SQLite; one-off and cron; reminder / agent-run / digest; natural language via the `remind` skill (the manager writes the job)
- [x] Notifier: P1/P2/P3, quiet hours, dedup with counts, at most 20 per hour, short alert IDs, daily digest
- [x] Reply parsing: `ack`, `snooze`, `noise`, `do it` (owner only). Reactions (✅ ❌ 🔕 🗑️) not built: text replies cover them
- [x] Built-in watchers: job failure, CI, PR waiting > 24 h, disk and memory, login expiry (10 days / 2 days), usage limit (governor), manager health, Discord bot self-heal
- [x] Governor: priority queue, **1** at a time on the 1 GB VM, daily budget, 30-min back-off on a usage limit (per-task and per-project budgets: Phase 6, with the auditor's real usage numbers)
- [x] **Approval broker**
  - [x] Approval cards with the action, reason, folder, dry-run note and backup (plain text, not embeds); T2 uses the Discord Allow/Deny relay
  - [x] `approve N CODE` / `deny N`; a reaction never approves T3. (`ask N` not built: ask the manager in the DM instead)
  - [x] T3: one-time confirm code, dry-run view, automatic verified backup (sqlite files), `nobackup` must be explicit
  - [x] Timeout after 30 min = denied; the agent retries the exact command once after approval
  - [x] Standing grants: owner-written, admin-only `grants.toml` (scope by rule, folder, command text; expiry ≤ 30 days); never T3/FORBIDDEN; revoke = delete the block
  - [ ] Credential injection for one approved command: **moved to Phase 8** (needed first by connectors)
- [ ] `spok1-core` vault (AES-256-GCM, per-project entries): **moved to Phase 8** (connector tokens)
- [x] Trash instead of `rm`: `trash-put` is T1, trash-cli with a daily 7-day purge
- [x] Dead-man switch: healthchecks.io ping every 5 min (`/fail` on errors), DOWN alert on Discord + email
- [x] `remind` skill (covers scheduling too); remember-X → Mem0, dated items → Mem0 + reminder
- [x] Tests: 34 for agentd and the broker (357 in the repo)
- [x] **Overnight autonomy (2026-11-29)**, after the agent asked for permission every ~5 min overnight:
  - [x] Guard false positives fixed: shell keywords (`for`/`do`/`done`…), `command -v`, `read`/`:`/`shift`, SQL `DELETE`/`UPDATE` with a `WHERE`
  - [x] `[autonomy]` in the policy (owner-installed from `claude/autonomy.example.toml`): `inline_code = "allow"` (scanned inline code is T1), `night_mode = "park"`, `t3_auto = "with-backup"`, quiet hours + timezone
  - [x] Night (23:00–07:30 IST): a T2 step is **parked**, the agent skips it and keeps working; T3 runs on its own after a verified backup, otherwise it is parked
  - [x] One 07:30 "🌅 Overnight approvals" message: what was auto-approved (with backup) and what's waiting; `approve all` resumes the parked steps as one job per folder
  - [x] Simpler cards: `approve N` / `deny N`, no confirm code
  - [x] VM grants (owner-installed from `claude/grants.vm.example.toml`, until 2026-12-28): push `agent/*` branches, open draft PRs; `main` pushes and merges still ask
  - [x] Verified on the VM: scripts, agent-branch push and draft PR pass; push `main` and merge ask; `.env` denied. 391 tests
  - [ ] First real overnight run (2026-11-29 night) and the 07:30 message
  - [ ] Laptop: reinstall the guard and append `[autonomy]` (owner, admin PowerShell)
  - [ ] Gap: an identical command parked again on a later night isn't re-listed until the 2-day cleanup

**✅ Checkpoint 5: PASSED 2026-11-27**
- [x] A T2 action produces a Discord card (🔐 Allow/Deny relay); deny stops it, and no answer means no
- [x] A T3 action is refused without the confirm code and a verified backup (live: sqlite table drop → card → code → backup verified → ran once)
- [x] A standing grant allows exactly its scope and expires on time (live + tests)
- [x] Remind-me-in-3-minutes from the phone arrived on time
- [x] A job created on the laptop runs on the VM
- [x] A deliberately failing CI run causes a P2 ping (alert #10)
- [x] Stopping the VM triggers the dead-man alert (Discord + email), and everything came back on start
- [x] Replies are recorded as events (`ack` live; `noise` uses the same path, tested)

## Phase 6: The learning engine and the full auditor

- [x] Signal capture from explicit, outcome and process events; laptop signals come in through `inbox/` (6a: feedback.md, inbox episodes, alert replies, job outcomes)
- [ ] Reflexion debriefs (the librarian writes an episode after each task)
- [ ] Scored retrieval: Mem0 relevance × recency decay (30-day half-life) × importance, with MMR; hybrid FTS5 + vector with RRF; reinforcement; archive after 90 days
- [x] Nightly consolidation: episodes → facts → belief candidates, dedup, contradiction flags (6a: one claude -p proposes JSON, plain code checks and applies; facts go to Mem0 once MEM0_API_KEY is wired, until then they are listed in the report)
- [x] Belief model: Beta(α, β); promote at ≥0.8 with ≥3 pieces of evidence, demote below 0.6; regenerate `profile.md` (120 lines or fewer)
- [x] Active learning: up to 3 open questions, answered with `yes N` / `no N`, expire after 3 days (ranking by uncertainty × impact: 6b)
- [ ] Skill lifecycle: candidate → trial → active (at least 0.7 after 3 uses) → rewritten (below 0.5 after 5) → retired (unused 60 days); stats in `meta.yaml`
- [ ] Diff learning: agent's version vs. your final version → style beliefs
- [ ] Evals: golden tasks harvested from real work, rubrics, an opus judge plus deterministic checks, sampled runs
- [ ] Weekly prompt evolution (GEPA-style), gated by evals
- [ ] Self-tuning watchers (precision from ack/noise/do it) and model routing (cheapest at equal success)
- [x] Auto-commit with `changelog.md`; `revert <item>` (through the fixed `brain-write` / `brain-commit` wrapper subcommands)
- [ ] Nightly "What I learned today" and the weekly growth report (§5.4 metrics) (nightly: done in 6a, held until quiet hours end; weekly: 6b)
- [x] Learning limits enforced: it can't create anything that uses usage or reaches outside the brain, and can't touch the guardrails (the wrapper only writes beliefs.yaml, profile.md and changelog.md)
- [ ] **Full auditor**
  - [ ] Usage accounting per task (turns, tokens, model, outcome)
  - [ ] Pre-flight check with haiku for plans over 20 units
  - [ ] Waste detection during runs (retry loops, re-reads, more than half the turn cap)
  - [ ] Nightly top-5 usage sources → proposals → eval gate (no drop on must-pass items, at most 2% overall)
  - [ ] 7-day live monitor with automatic rollback
  - [ ] Weekly usage report, including the auditor's own cost

**✅ Checkpoint 6**
- [ ] A laptop correction ("always use pnpm") is followed on the VM after the nightly run, with no approval, and the nightly message lists it
- [ ] The auditor's cheaper-model proposal passes the gate and is adopted; a deliberately worse proposal is rejected
- [ ] Editing an agent's PR before merging creates a style belief
- [ ] A deliberately bad prompt change is rejected by the eval gate
- [ ] `revert` works
- [ ] The first growth report and the first usage report arrive

## Phase 7: Project OS core

- [ ] Org-designer interview and starter templates (§9.0): business, software, NGO, research, event, personal
- [ ] Schemas for `project.md` and `org.yaml`, plus the agent generator (YAML → `.claude/agents/*.md`)
- [ ] `project.db` schema: tasks, metrics, hypotheses, approvals, leads
- [ ] Task board: statuses `backlog → … → done` and `blocked`, dependencies, linked artifacts, usage spent
- [ ] Work cycles and event triggers in agentd
- [ ] Cross-team routing through the manager; structured task comments and handoff notes
- [ ] Improvement-loop templates (hypothesis → experiment → measure)
- [ ] Reports: end of day, weekly (with per-agent scorecards and hire/retire recommendations), monthly, plus the twice-daily approvals digest
- [ ] Multi-project isolation (§9.10)
  - [ ] `registry.yaml` lifecycle: `new project`, `use`, `pause`, `resume`, `archive`, `restore`, `export`, `delete`
  - [ ] `project_id` on every record
  - [ ] Guard path isolation, vault tag checks, Mem0 `app_id` filter (check the Mem0 field name)
  - [ ] Discord category per project, plus the archive category
  - [ ] Fair scheduling across projects by `priority` and `usage_share`
  - [ ] Portfolio view in reports
- [ ] `spok1-cli`: `spok1 use/new/pause/resume/archive/restore/export/status/audit`
- [ ] `spok1-web` **Mission Control** (Tailscale-only): org chart, task boards, approvals inbox, KPIs, reports, usage by team

**✅ Checkpoint 7**
- [ ] A dummy project with 2 teams and 5 agents runs a full day on schedule
- [ ] A second dummy project: project B can't read A's files, memory or tokens (the guard and the vault both refuse)
- [ ] `pause`/`resume` A gives a correct summary; `archive`/`restore` A brings back an identical state
- [ ] The end-of-day report shows both projects plus the portfolio summary, on Discord and in Mission Control
- [ ] A forced weekly review produces scorecards and a hire/retire recommendation that needs approval

## Phase 8: Pilot project (perfume brand)

**Check the docs first:** each connector's official MCP server or API, the Meta Graph API requirements (Professional account linked to a Page, token lifetime).

- [ ] `spok1-core` vault: AES-256-GCM, entries tagged by project (moved here from Phase 5)
- [ ] The broker injects write/admin credentials for ONE approved command only, then removes them (moved here from Phase 5)
- [ ] `/connect` flow: prerequisites → official sign-in link → vault → read-only test → agent permission mapping (T2)
- [ ] `connectors/registry.yaml` (tool → tier → agents), enforced by the guard
- [ ] Token-expiry watcher; `disconnect <service>`
- [ ] Action limits per account; dry-run preview before any public action
- [ ] Phase 8a connectors: Instagram + Facebook Page, Canva (method 1), Google Sheets/Drive (method 1)
- [ ] Prove method 1 works under `setup-token` in `claude -p`, and that jobs still run with `/login` expired
- [ ] You: describe the brand; the org-designer builds Research, Marketing and Development first
- [ ] You: create the accounts using the agents' checklist, then `/connect` each one
- [ ] Development builds the store or landing page (every launch step needs approval)
- [ ] Phase 8b connectors: Gmail (outreach mailbox), Shopify or store, YouTube
- [ ] Sales: sending domain and mailbox, approved templates, daily cap, opt-out line, suppression list, `leads` watcher
- [ ] Add Sales, Legal and HR when the auditor shows there's room in the limits

**✅ Checkpoint 8**
- [ ] One full marketing loop: insight → experiment → content → brand and legal check → approval → API post → measurement
- [ ] The week-1 review shows KPIs and per-agent scorecards
- [ ] Sales dry run: an "interested" reply → P1 ping with a draft; `send <id>` only after confirmation; unsubscribe → suppression list
- [ ] A second template (for example, a software tool) is tested, to prove the system isn't business-specific

## Phase 9: Day-to-day operations

- [ ] `vm/backup.sh` + timer: `~/.claude` state, `learning.db` and `project.db` → Blob (Cool, 7 days)
- [ ] Audit-log JSONL shipped to Blob daily; `/audit today`
- [ ] `RUNBOOK.md`: updates, logs, restarting the manager and agentd, `/login` renewal, rotating each token, restore, a new computer, adding a project or agent, pausing all outreach, teardown
- [ ] `tests/smoke-vm.sh` and `tests/smoke-laptop.ps1`
- [ ] Test a restore from backup

**✅ Checkpoint 9**
- [ ] Both smoke tests pass
- [ ] A restore has been tested
- [ ] You've read the RUNBOOK

---

## Security checklist (all must be checked before "done")

- [ ] No inbound ports; SSH only over Tailscale
- [ ] Private Discord server; bot allows only your user ID with pairing locked; minimal bot permissions; laptops hold only webhooks; a reaction never approves T3
- [ ] Non-root user; `~/.trash` instead of `rm`
- [ ] Fine-grained GitHub token, listed repos plus the brain only, no admin or delete rights
- [ ] Allow and deny lists on every machine; `--max-turns` on every headless run; never `--dangerously-skip-permissions`
- [ ] `ANTHROPIC_API_KEY` unset everywhere; the Max token used only by the `claude` binary
- [ ] No secrets in git, the brain, Mem0 or logs; lead data stays in the project store
- [ ] Outreach: approved templates, cap, opt-out, suppression list, separate domain, approval for each new segment
- [ ] Learning: automatic, eval-gated, committed, reported, revertible; can't create anything that uses usage; can't touch the guardrails
- [ ] Guard on every tool call on every machine; suite passes; every deletion is T3; no answer means denied; only you edit `guardrails.yaml`
- [ ] Write, admin and delete credentials injected only for approved commands
- [ ] Project isolation: `project_id` everywhere, guard paths, vault scope, Mem0 filter, cross-project copies T2, project deletion T3 after an export
- [ ] Connectors: OAuth or official tokens only, in the vault, least privilege, publishing T2 and deleting T3, action limits, expiry watcher, `disconnect` tested, content treated as data
- [ ] Audit log append-only and hash-chained, shipped to Blob, `/audit today` works
- [ ] Auditor: nothing adopted without the eval gate; rollback tested; its own usage reported
- [ ] Dead-man switch tested; backups and a restore tested

## Open questions to check against the docs

These are flagged "verify" in the PRD. Record each answer here, and in the PRD if it changes the design.

- [ ] Discord channel plugin: exact name, pairing, whether it relays reactions and permission prompts
- [ ] Does Remote Control work with the VM manager's login?
- [x] `@import` syntax: `@path`, relative to the importing file; `@~/...` works; at most 4 hops; paths with spaces need `\ ` escapes; imports inside code blocks are ignored. The user file is `~/.claude/CLAUDE.md` on every OS. Imports from outside the working directory show a one-time approval dialog (user-scope files don't). Keep each CLAUDE.md under **200 lines**. *(checked 2026-11-26)*
- [x] PreToolUse output: `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow|deny|ask|defer","permissionDecisionReason":"..."}}`. Exit 2 blocks (stderr is the reason); other non-zero exits don't block unless `"onFailure": "block"`. On Windows without Git Bash, only exits 0 and 2 count. Precedence: deny > defer > ask > allow. *(checked 2026-11-26)*
- [x] Most protected settings scope: managed settings (`C:\Program Files\ClaudeCode\managed-settings.json`, `/etc/claude-code/managed-settings.json`, `/Library/Application Support/ClaudeCode/managed-settings.json`). Precedence: managed > command line > local > project > user. Permission lists merge across files; rules are checked deny → ask → allow. *(checked 2026-11-26)*
- [x] `SessionStart` (sources: startup/resume/clear/compact/fork; can add `additionalContext`) and `SessionEnd` (reasons: clear/resume/logout/prompt_input_exit/other) both exist. **SessionEnd's default timeout is 1.5 s** (60 s max per hook). *(checked 2026-11-26)*
- [x] Mem0: `app_id` is supported and stored on every memory, so it can be used for project namespaces. The local `mem0-mcp-server` was archived in Mar 2026; use the hosted server `https://mcp.mem0.ai/mcp` (OAuth, or an API key as a bearer token). *(checked 2026-11-26)*
- [x] Mem0 hosted MCP: tools add `user_id: "mem0-mcp"` automatically unless a call overrides it, and `app_id` is a parameter of `add_memory`. Decision: `mem0-mcp` is the shared user_id everywhere, with `app_id=<project>` or `global`. *(tested 2026-11-26)*
- [x] Skills: `~/.claude/skills/` already holds your own skills, so each brain skill gets its own link (the docs confirm per-skill links work). Still to check live: that Claude Code loads agents through the `~/.claude/agents` junction (Phase 1 checkpoint).
- [ ] `claude mcp login` vs `/mcp` for remote MCP sign-in
- [ ] Is agent teams stable enough to adopt?

# PRD: spok1 HQ, the web app that replaces Discord

> **Status:** v1, 2026-12-08. All decisions in §14 are made, and the design is final (H0 done, 2026-12-08). Smaller design improvements happen during the build. The build starts with H1 when the pause on spok1 development is lifted.
> **Context:** spok1 development is paused (2026-12-05) until it becomes something used every day. HQ is the proposal for that. Nothing here gets built until the owner lifts the pause.
> **Decided 2026-12-08:** Discord is dropped completely as a surface. HQ is the only place the owner reads, talks, approves and gets alerted. The Discord code and connections are **kept, switched off, not deleted**, so they can be turned back on by config if a need comes up. New dependencies are fine when a requirement needs them; each one is named in the PR that adds it.
> **Parent spec:** [prd.md](prd.md). HQ replaces the Discord surface of §1 and fulfils Mission Control (§9.5). The build tracker is [todo.md](todo.md).
> **Design reference:** the clickable prototype [design/hq-app.html](design/hq-app.html): every page, six palettes, the brain map, laptop and phone layouts. Open it in a browser; on a phone-sized window you get the phone layout.

## 1. Problem

Discord was the way to reach spok1 from anywhere. In daily use it fails at the things that matter most:

- **No agent tree.** There's no way to see who the manager started, which sub-agents are running, and which have finished.
- **No per-agent terminal.** You can't watch one agent's live output or read its transcript afterwards.
- **No way to talk to a sub-agent.** Everything goes through the manager. Once a sub-agent finishes, its context is gone, even when you need to ask it why it did something.
- **Approvals, alerts and reports are scattered** across channels, mixed with chat, and hard to act on from a phone.

The result is that spok1 costs Claude usage and Azure credits without becoming a daily tool.

## 2. Goal

One private web app, installable on a phone, where the owner can do all of the following, everything Discord did plus what it couldn't:

1. See every agent working right now, as a tree, across projects.
2. Open any agent and watch its log live, or read it afterwards.
3. Talk to any agent: the manager, a running sub-agent, or a finished one.
4. Answer the few approvals that are left (money only), and act on alerts.
5. Read the 19:00 day report and the 07:30 morning summary.
6. See and edit what the brain knows, with confirmation.
7. Switch between projects, and create or delete them.

### Success measures (checked 30 days after H3 ships)

| Measure | Target |
|---|---|
| Owner opens HQ | on at least 25 of 30 days |
| Discord used for anything | no (connections kept, switched off) |
| A P1 reaches the phone | under 30 s, 100% of the time, by HQ push |
| Time from an approval card to the owner's answer, daytime | median under 10 min |
| HQ's own Claude usage | zero; it only uses Claude when the owner sends a message |
| HQ's memory on the VM | under 150 MB resident |
| Lighthouse mobile score, every page | 90 or more for performance and accessibility |
| Open HQ from the Home Screen to a usable Home | under 1 s when cached, under 2.5 s cold on 4G |

### Non-goals

- Multiple users, teams, sharing or public access. HQ has exactly one user.
- A public URL. HQ is reachable over Tailscale only.
- Replacing the Claude Code terminal on the laptop. HQ shows laptop sessions (H5), but you keep working in the terminal.
- Editing code or files in the browser.
- Charts and KPI boards for project teams (§9.5). They come later, with Project OS (Phase 7).

## 3. Principles

In priority order. When two conflict, the earlier one wins.

1. **Easy for anyone.** Every screen answers "what's happening, and what do I need to do?" in plain words. No jargon such as T2, P3 or session id on the main screens; those live in details.
2. **Looks really good, with intent.** It follows the "Proceedings" design system (§6). It must not look like generic AI-generated UI.
3. **Phone first.** The phone is the main device (owner, 2026-12-08). Every screen is designed and tested at phone size first, and every action works one-handed. The desktop gets more space, not more features. §6.1 has the rules.
4. **Ask only about money.** This is the hard rule from 2026-12-07. The guard already enforces it (`ask_only = "money"`). HQ never adds approval prompts of its own except a confirmation before destructive actions in HQ itself (§10, §11).
5. **No new running cost.** It runs on the existing VM with no new Azure resources. Browsing HQ uses no Claude usage.
6. **The daily feature first.** Build what the owner will open every day (see and talk) before infrastructure.

## 4. Sitemap

Every page is in the prototype. **H** is the build phase it ships in (§13).

| Page | What it's for | H |
|---|---|---|
| **Projects** (the start page) | "What are you working on?" Existing projects with live counts (agents working, items needing you), Open, Delete, and a New project form. Choosing one opens its HQ. | 4 |
| **Home** | One screen for the current project. It answers "do I need to do anything?" first, then shows what's running, today's spend and usage, and the last report. It has states for normal, quiet night, VM stopped and empty. | 1 |
| **Agents** | The agent tree: manager → sub-agents → their sub-agents, with live status (working, waiting, done, failed). Filter by running, today or all. | 1 |
| **Agent** | One agent: a live transcript (attention-shaded, newest at the bottom), its task, model, usage, parent and children, files touched. It has a **Talk** box (§8). | 1 (read), 2 (talk) |
| **Task** | One request from start to finish: the plan, which agents it used, the outcome, cost, and the PR link. | 2 |
| **Inbox** | Everything that needs you, one list: money approvals, P1/P2 alerts, questions from agents. One-tap actions: approve, deny, ack, snooze, mark as noise, "do it". | 3 |
| **Approval** | One approval card in full: the exact command, what it affects, what it costs, how to undo it. T3 needs a typed code. | 3 |
| **Reports** | The 19:00 day report, the 07:30 morning summary (overnight work and parked approvals), the weekly review, and the "what spok1 learned" report. | 3 |
| **Jobs** | Schedules and reminders: "remind me at 18:00 to…" in plain words, run now, pause, delete. | 4 |
| **Brain** | What spok1 knows, as a map and a list. Teach it something, remove something, see quality checks (§10). | 4 |
| **Settings** | Theme, notifications and quiet hours, machines (VM status and Stop), Claude login status. The permission rule is read-only. | 4 |
| **Ask (⌘K / + button)** | Available from anywhere. Type a task for the manager, jump to a page, or add a reminder. | 2 |

## 5. Key flows

1. **Morning check (phone, 30 s).** Open HQ, then Home. It says "2 things need you". Tap one, then Approve. Done.
2. **Watch work.** Go to Agents, open the "coder: parse_date" row, and its live log streams in. Tap its parent to go back up the tree.
3. **Ask a finished sub-agent.** Open a done reviewer. Type "why did you flag line 40?" It replies in context (§8). The conversation is saved under that agent.
4. **P1 at night.** The VM's disk fills. A push notification arrives within 30 s, even in quiet hours. Tap it and you land on the alert with "do it" and "snooze" buttons.
5. **Teach the brain.** On the Brain page, type "Always write commit messages in present tense", choose a scope, confirm, and it appears in its area.
6. **New project.** On Projects, enter a name and folder, then Create and open. You land on an empty Home that says how to start.

## 6. Design system (decided 2026-12-07)

- **Style:** "Proceedings of spok1", a journal look. Fonts: **Instrument Serif** for headings, **Inter** for UI text, **IBM Plex Mono** for data and logs. All three are self-hosted (OFL licence).
- **Palettes:** six, chosen in Settings: Highlighter, Pico night, Game Boy, Sakura night, Ice, Matcha. **The default follows the device:** Highlighter in light mode, Sakura night in dark mode. Every colour comes from tokens (`--bg --card --ink --mute --rule --ult --ver --idle --on`). There are no hard-coded colours.
- **Agents:** professional geometric pixel-art tiles, one per agent role. Not cute sprites.
- **Transcripts:** attention shading. Older lines fade back and new lines "denoise" in. With reduced motion, lines simply appear.
- **Money approvals** appear as footnotes in reports and on Home, linked to the full card.
- **Accessibility:** WCAG AA contrast in all six palettes, touch targets of 44 px or more, full keyboard use, `prefers-reduced-motion` respected, and every 3D view has a list equivalent.

### 6.1 Phone first (the main device)

Most use is on a phone, installed to the Home Screen. Design for a 360–430 px wide screen first; at 900 px and wider the desktop layout adds the side rail and side panels.

**Layout and reach**
- A bottom tab bar sits in thumb reach: Home, Agents, **Ask (+)** in the middle, Inbox (with a badge for what needs you), Reports. Primary actions sit in the bottom third of the screen.
- A slim top bar holds the brand, the project switcher and a menu button for the less frequent pages (Jobs, Brain, Settings). Nothing floats over the content, so no button is ever covered.
- The Talk box on an agent stays pinned above the tab bar and the keyboard while you type.
- The layout respects the notch and home indicator (`viewport-fit=cover` with `env(safe-area-inset-*)`) and uses `dvh` units, so nothing jumps when the browser bars move.
- One column. No horizontal scrolling of a page; only code and log lines scroll sideways, inside their own box.

**Touch**
- Targets are 44 px or more with at least 8 px between them. Nothing depends on hover; details that are on hover on the desktop open with a tap or a long-press on the phone.
- Swipe is only a shortcut, never the only way: swipe an alert to snooze or ack. **Money approvals are never a swipe**; they open the card and need a tap on Approve (and the typed code for T3).
- Confirmations and pickers open as bottom sheets, not centred pop-ups.
- Text inputs are 16 px or larger, so iOS doesn't zoom in on focus.

**Pages on a phone**
- **Agents:** the tree is an indented list with expand and collapse, and status chips. The canvas tree is for wide screens only.
- **Agent:** the live log follows the newest line. If you scroll up it stops following and shows a "Jump to latest" pill. Lines wrap; long commands collapse to one line with tap to expand.
- **Inbox:** one card per item with the main action as a full-width button.
- **Reports:** short sections with the result first; tables turn into stacked rows.
- **Brain:** works like a maps app. The map fills the screen between the top bar and the tabs, and a sheet sits over it with three heights: peek (title only), half (the list for an area or one item) and full (adds Find, kind filters and Teach). Drag the handle or tap it to change height. The camera reframes so whatever the sheet doesn't cover stays in view. Opening an area or an item sets the sheet height by itself. Inside an area, only that area is labelled; Back and the mini-map sit at the top, clear of the sheet. On a weak phone, or with "Reduce motion" on, it opens straight to the list.
- **Battery:** the 3D map only redraws while something moves or you touch it, and stops when it's off-screen.

**Speed and connection**
- First load under 150 KB compressed, not counting fonts and three.js. three.js only loads on the Brain page.
- The service worker serves the shell instantly. Without a connection, HQ shows the last known state with an "offline" marker.
- Live streams survive the phone sleeping or switching networks: SSE reconnects and resumes from the last event id, so no log lines are lost or repeated.

**Installed app**
- It runs standalone (no browser bars), follows the phone's light or dark mode, and shows the "needs you" count as an app-icon badge (Badging API, where the phone supports it).
- Push notifications have actions where that's safe: ack and snooze for alerts. A money approval always opens the app.
- Settings has a "Send a test push" button and shows whether this phone is installed and subscribed.

## 7. Architecture

```
phone / laptop browser (PWA)
        │  HTTPS, Tailscale only (tailscale serve, *.ts.net certificate)
        ▼
spok1-web  (FastAPI + Jinja2 + htmx, one uvicorn worker, user spok1d)
  ├─ reads   learning.db (agentd's SQLite, WAL) and the run logs
  ├─ streams live logs and status over SSE
  ├─ writes  only "intents" into learning.db (send message, approve, new job, brain edit…)
  └─ sends   Web Push for P1/P2 (as a notifier Sender)
        ▲
spok1-agentd (unchanged role: scheduler, runner, broker, notifier)
  └─ runs claude -p as user spok1 through spok1-runas, under the guard
```

**Rules:**
- **HQ never runs `claude` or shell commands itself.** It writes an intent row; agentd picks it up and runs it through the existing runner, sudo wrapper and guard. This keeps one execution path, one guard and one usage governor.
- **Rendering:** server-rendered pages with htmx, plus three small JS islands: the agent tree (canvas), the live transcript (SSE) and the brain map (three.js). No SPA framework and no build step, as [tech-stack.md](tech-stack.md) decided. The prototype's markup and CSS port across almost as-is.
- **Live logs (changed 2026-12-08):** HQ reads Claude Code's own transcripts instead of a separate runner log. Every session writes `~/.claude/projects/<project>/<session>.jsonl`, and every sub-agent writes `<session>/subagents/agent-<id>.jsonl` plus a `.meta.json` (type, description, model, finished). That covers the manager, `claude -p` jobs and all sub-agents with no runner change. HQ tails them read-only (spok1d gets an ACL on the projects folder only) and streams them over SSE. The runner only records each job's `session_id` in `runs`, so a job links to its transcript.
- **Auth:** `tailscale serve` terminates HTTPS. HQ accepts only requests that carry the Tailscale identity header for the owner's login, which is configured in `*.local.yaml` and never committed. Every state-changing request also needs a CSRF token. No passwords and no sessions to steal.
- **PWA:** a manifest, icons and a service worker. The service worker caches the shell for instant open and offline "last known state". It is not used for data writes.

### Data model additions (in learning.db)

| Table | Holds |
|---|---|
| `projects` | id, name, folder, kind, created, archived |
| `sessions` | from H2: HQ-started sessions and their links (id, project, claude_session_id, task_id). In H1 the agent tree is built from the transcript files directly, so this table isn't needed yet. |
| `messages` | owner ↔ agent messages from HQ: session_id, role, text, ts, state (queued, running, answered) |
| `intents` | requests from HQ to agentd: kind, payload JSON, state, result |
| `push_subs` | Web Push subscriptions (endpoint and keys; treated as secrets, never logged) |

The existing `runs`, `jobs`, `alerts` and `events` tables stay as they are. Every new row carries `project`, as the rule in §9.10 of the PRD requires.

## 8. Talking to any agent

| Agent state | What "Talk" does |
|---|---|
| **Manager** (always on) | The message goes into the manager's queue, like `#command` did. |
| **Running sub-agent** | Queued and delivered at its next turn as a note from the owner. *Verify* how to inject into a running `claude -p` session; if it isn't possible, the message is shown as "will be delivered when it finishes" and runs as below. |
| **Finished agent (or failed)** | A new run resumes its saved conversation (`claude -p --resume <claude_session_id>`) with the owner's message, the same agent definition and the same working folder. For sub-agents spawned inside a manager session, HQ starts a new session seeded with that sub-agent's transcript (verified: `<session>/subagents/agent-<id>.jsonl`). |

- The reply shows up in that agent's transcript, marked "follow-up from you".
- Follow-ups use the agent's original model. Opus needs the usual governor check.
- A follow-up is read-mostly by default: it can answer and explain. If it wants to change files, it works like any other task, in its own worktree, and stops at a local commit.

## 9. Notifications and reports (moving off Discord)

- **Discord is off, not removed.** `discord_api.py`, `hq.py`, the Discord sender and the bot and webhook config stay in the code and on the VM. A config switch, `[surfaces] discord = false` (the default from H3), stops agentd from connecting or sending. Turning it back on needs no code change. The Discord tests keep running so the code doesn't rot.
- **Channels:** the notifier gets a `WebPushSender`, which becomes the only active sender. Priority rules, quiet hours, dedup and rate limits stay exactly as they are in `notifier.py`.
- **The `notify` tool** (the `spok1-notify` MCP server, used by laptop sessions) posts to an HQ endpoint over Tailscale instead of a Discord webhook. The endpoint uses the same priorities.
- **P1:** sent by Web Push, even in quiet hours. Because there's no second pager, delivery is guarded:
  - The phone must have HQ installed to the Home Screen; iOS only delivers push to installed web apps.
  - A daily silent test push. If a device stops confirming it, the next HQ open shows a banner, and the 07:30 summary says so.
  - Unconfirmed P1s are re-sent every 5 min, up to 3 times, until opened or acked.
  - If push proves unreliable, turning Discord back on is the fallback (one config line).
- **P2:** sent by push in the daytime and held during quiet hours. **P3:** goes to the day report only.
- **Reports:** the 19:00 day report, the 07:30 morning summary, the weekly review on Monday 09:00 and the learning report are stored as pages in HQ. The push says "Day report is ready" and links to it, so nothing long is ever sent as a message.
- **Approvals:** money only. Cards are answered in HQ only; Discord replies and reactions are no longer read. Overnight, the existing policy (auto-approve with backup, park, one morning message) is unchanged; parked items show at the top of the 07:30 summary, which is a push plus a page.
- **Talking to the manager:** `#command` is replaced by HQ's Talk box and the Ask dialog. The Discord channel plugin on the VM manager is disabled through config, not uninstalled.

## 10. The brain in HQ

- **Shows:** rules, habits, facts and skills, grouped into areas, with how sure spok1 is and where each applies (one project or everywhere), plus nightly quality checks.
- **Teach:** the owner types a sentence. spok1 restates it as a rule with a scope, and the owner confirms. It is then written the way live sessions are allowed to write: a dated line appended to `feedback.md` and an entry added to Mem0. The nightly job folds it into `beliefs.yaml`. HQ never edits `beliefs.yaml` or `profile.md` directly.
- **Remove:** the owner confirms. A tombstone entry is appended (a new file in `inbox/`) and the Mem0 memory is marked removed. The nightly job applies it. Removed items can be restored for 7 days.
- **Brain map:** the tabletop map from the prototype (areas as tiles, a guided camera at three zoom levels, a synced list). The owner rated it "not bad, needs a lot of improvement" (2026-12-08). It was signed off on 2026-12-08; §15 lists improvements to make while building it in H4.

## 11. Projects

- **Create:** a name, folder and kind. HQ creates the `projects` row and the folder if it doesn't exist. No repo, cloud resource or Discord channel is created.
- **Delete:** a confirmation where the owner types the project name. Running agents are stopped first, and the project's HQ data is archived, not dropped. An optional checkbox moves the folder to the trash with `trash-put` (restorable for 7 days). Shared "everywhere" brain items are never touched.
- **Scope:** everything in HQ (agents, inbox, reports, jobs, brain) is filtered by the current project, except P1 alerts, which always show.

## 12. Security, cost and limits

- Tailscale only, with no inbound ports, as today. The owner-identity check covers every route. CSRF protects every POST.
- HQ runs as `spok1d`, never root. It has read access to the run logs and no access to tokens. It cannot change the guardrails policy, grants or managed settings; the Settings page shows the permission rule read-only.
- Push subscription keys and any webhook URLs are treated as secrets: stored mode 600 and never logged or shown.
- Logs shown in HQ go through the same redaction as the episode capture. Secrets never reach the browser.
- **The VM has 1 GB.** One uvicorn worker, no Node at runtime, and SQLite only. The budget is under 150 MB resident and under 2% CPU when idle.
- **Cost:** no new Azure resources. Claude usage only happens when the owner sends work or a follow-up.
- **Before H2 adds POST routes:** any local process on the VM can forge the `Tailscale-User-Login` header on `127.0.0.1:8090`, so the identity check is not enough once HQ can change things. The fix is to serve HQ on a unix socket that only `tailscale serve` reaches, or to verify each request with a LocalAPI `whois` on the peer address. H1 is read-only and doesn't need it. Dev mode (`SPOK1_WEB_DEV=1`) refuses to start when an owner is set, and rejects any request that carries `X-Forwarded-For` or a `Tailscale-*` header.

### Dependencies

New dependencies are allowed whenever a requirement needs one (owner, 2026-12-08). Each one is named, with the reason, in the PR that adds it. Expected so far:

| Dependency | Why |
|---|---|
| `pywebpush` | Web Push encryption and VAPID signing. It relies on `cryptography`, which is already in the stack. |
| three.js r128, vendored as a static file | The brain map. It's served locally because HQ has no internet-facing CDN dependency. |
| htmx, vendored as a static file | Already decided in tech-stack.md; listed here because it's the first real use. |
| The three fonts, vendored | Self-hosted, so pages render offline and nothing calls out to Google Fonts. |
| Playwright (Python), dev only | Phone tests: runs every page in iPhone and Pixel emulation, checks layout and takes screenshots. |

SSE uses FastAPI's built-in `StreamingResponse`, so there's no extra package.

## 13. Build phases

Each phase ends at a ✅ checkpoint, like the main tracker. Every phase ships with tests, which must pass before it counts as done.

### H0: Design freeze (no running code)
- [x] H0.1 Brain map signed off (2026-12-08). The rest of §15 is improved during the build.
- [x] H0.2 Phone layout designed and signed off (2026-12-08), tested in iPhone emulation in light and dark. A real-phone pass happens at the H1 checkpoint.
- [x] H0.3 Answer the open decisions in §14 (2026-12-08).
- [x] H0.4 The approved prototype is in [docs/design/hq-app.html](design/hq-app.html) (2026-12-08).
- ✅ The owner approved the design and this PRD (2026-12-08): "let's finalise this, and other things we will improve on the go".

### H1: See everything (the daily feature)
- [ ] Transcript reader: builds the agent tree (sessions, sub-agents, nested sub-agents) and redacted live events from Claude Code's transcripts; the runner stores `session_id` per run.
- [ ] spok1-web: the app shell, Tailscale identity auth, the six palettes, Home, Agents tree, and Agent page with a live log over SSE (read-only).
- [ ] `tailscale serve` set up by `vm/root-setup.sh`, so it can be rerun safely.
- [ ] Tests: tree building from transcripts, log tailing and redaction, auth rejecting a missing or wrong identity, and page render smoke tests.
- [ ] Phone test suite (runs in every later phase too): Playwright in iPhone and Pixel emulation for every page in a light and a dark palette, checking there's no sideways scroll, targets are 44 px or more and the tab bar is visible; SSE resuming after a dropped connection; Lighthouse mobile at 90 or more.
- ✅ On the phone, the owner watches a real task's agent tree and live logs.

### H2: Talk to any agent
- [ ] The `intents` and `messages` tables, and agentd picking up intents.
- [ ] Talk to the manager, follow-ups to finished agents through resume, and a best-effort note to running agents.
- [ ] The Task page and the Ask dialog (⌘K / +).
- [ ] Tests: the intent life cycle, that resume uses the right session, folder and agent, that the governor is respected, and that HQ itself never spawns processes.
- ✅ The owner asks a finished reviewer a question from the phone and gets a reply in context.

### H3: Inbox, push and reports (Discord switched off)
- [ ] The Inbox and Approval pages, wired to the broker (approve, deny, typed T3 code) and to alerts (ack, snooze, noise, do it).
- [ ] The PWA manifest and service worker, `WebPushSender`, and the push opt-in on Settings.
- [ ] Reports pages for day, morning, weekly and learning.
- [ ] The `[surfaces] discord` switch (default off), the `notify` tool pointed at HQ, and the channel plugin disabled by config. No Discord code or config is deleted.
- [ ] P1 safeguards: daily test push, re-send until acked, and the "push isn't reaching you" banner.
- [ ] Tests: approval round trip through the broker, P1 sent by push in quiet hours and re-sent until acked, P2 held, a T3 approval failing without the code, nothing sent to Discord while the switch is off, and the Discord tests still passing.
- ✅ For one week, everything happens in HQ and Discord sends and receives nothing.

### H4: Projects, Brain, Jobs, Settings
- [ ] The projects table, start page, create flow, and delete flow with typed confirmation.
- [ ] Brain pages: list, teach and remove through feedback.md, Mem0 and inbox tombstones; then the map.
- [ ] Jobs from plain words, and Settings.
- [ ] Tests: project isolation in every query, the brain write path never touching protected files, and the delete flow archiving rather than dropping.
- ✅ The owner runs two projects side by side for a week using only HQ.

### H5: Later
- Laptop sessions in the tree, sent by a hook to the VM over Tailscale.
- Offline read of the last state.
- Team KPI boards, which arrive with Project OS.

## 14. Decisions

| # | Question | Recommendation |
|---|---|---|
| 1 | Rendering | **Decided 2026-12-08:** server pages + htmx + JS islands. No build step, light on a 1 GB VM, and the prototype ports directly. |
| 2 | P1 delivery | **Decided 2026-12-08:** HQ push only, with the safeguards in §9. Discord stays installed but off. |
| 3 | Where HQ data lives | **Decided 2026-12-08:** the existing learning.db. One WAL database, one backup, no cross-database joins. |
| 4 | Follow-ups to finished agents | **Decided 2026-12-08:** answer only. Changes become a normal task in a worktree. |
| 5 | Laptop sessions in v1 | **Decided 2026-12-08:** no, they come in H5. The VM is where unattended work happens. |
| 6 | Discord | **Decided 2026-12-08:** dropped completely as a surface at H3; code and connections kept, switched off. |
| 7 | New dependencies | **Decided 2026-12-08:** allowed when a requirement needs them; named in the PR. |

## 15. Brain map: improvement backlog (feeds H0.1)

The map is signed off (owner, 2026-12-08). These improvements are made during the build, not before it:

- ~~**Area labels collide** on narrow screens.~~ Fixed for phones in the prototype (2026-12-08): labels push apart, and other areas' labels hide inside an area. Still to do: dock labels to the screen edge when an area is half off-screen.
- **Fact (triangle) blocks** read as grey boxes from above. Kinds need clearer silhouettes and a top-down glyph on each block.
- **Overview framing** wastes space and the tiles are small; areas should fill the stage and scale with how many items they hold.
- **Pins and the list** need a stronger visual link: a hover line, and a matching highlight colour.
- **Add and remove** need clearer feedback: show where a new item came from, and give the 7-day restore a visible "Undo".
- **Empty, loading and "3D not available" states** need proper design, not plain text.
- **Performance budget:** 60 fps on a mid-range phone, and shadows switched off below that. (Done in the prototype: lighter shadows on phones, no redraws when idle or off-screen.)
- **Usability test:** three people who have never seen it each find a given rule and remove it, unaided, in under 60 s.

## 16. Risks

| Risk | Mitigation |
|---|---|
| Push is the only pager; iOS Web Push fails or HQ isn't installed | Daily test push, re-send until acked, a visible banner, and Discord can be switched back on in one config line (§9). |
| Live logs leak secrets | The same redaction as episode capture, a test with planted fake secrets, and HQ never reads token files. |
| The 1 GB VM runs out of memory with HQ and an agent running | One worker, streaming reads, a memory budget test in CI, and a systemd `MemoryMax=` on spok1-web. |
| Building HQ burns the usage the pause was meant to save | Small phases, H1 first, Sonnet for routine coding, and stop at every checkpoint. |
| Resuming sub-agent sessions breaks after a Claude Code update | Check the docs before H2. If resume fails, fall back to seeding a new session from the transcript. |

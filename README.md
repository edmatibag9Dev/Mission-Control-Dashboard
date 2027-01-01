# Mission Control Dashboard

One brand-styled page — and one autonomous morning watcher — covering the run health of Ed's entire
automated fleet: every Claude/Cowork scheduled routine, the personal launchd script jobs, and the
local and remote servers.

## Project Overview

Mission Control is a stdlib-only Python engine (`watch.py`) that computes run health for every
scheduled routine, launchd script job and server, writes `runs/ops-status.json`, and renders
`mission-control.html`. A read-only renderer (`morning_page.py`) turns the same data into the
one-screen `morning-page.html`, and an out-of-band launchd monitor (`fleet_watchdog.py`) checks fleet
liveness without relying on Claude. It was extracted from
 the AI-orchestration-layer repo, where it began as the BUILD-PLAN Phase 4 "attention
layer" pilot.

## Purpose

By mid-2026 the fleet had grown to ~15 scheduled AI routines, four launchd script jobs, and three
always-on servers spread across two Macs and four storage locations. The only visibility was per-run
Slack notifications — which meant a *silently missed* run (the Mac asleep at fire time, a task
stalled on a permission prompt) was invisible, because the hardest thing to notice is an absent
notification. This project replaces notification-watching with deterministic evidence: schedule math,
self-reported heartbeats, job success stamps, and live server probes, all rendered on one dashboard
and swept every morning by an agent that only interrupts when something is actually wrong.

## Features

- **Deterministic routine health** — `watch.py` computes each routine's most recent expected fire
  from its cron expression (local time) and compares it to `lastRunAt` with jitter + grace; missed
  runs are caught without any notification parsing. Newly created tasks show "Not yet run", manual
  tasks show "On-demand" — no false alarms. A task that has never run is checked back up to 62 days
  from its creation (the task directory's birth time), so a first fire that never happened shows
  MISSED instead of "Not yet run" forever.
- **Heartbeat override** — every routine's prompt carries an attention-layer footer that appends
  `{task, ts, status, note}` to `runs/heartbeat.jsonl` at end of run; a `failed`/`partial` heartbeat
  overrides an OK computed from start-time alone, so a run that started and died still surfaces.
- **launchd script-job checks** — each job is verified against its *own* success evidence: the
  tokenburn pair against the pipeline's `last-success` stamp (its watchdog is silent by design),
  others against evidence-file freshness. A job can also require its log's last line to match a
  success pattern (`ok_line` — the Open Brain wiki compile uses `compile OK`). Since 2026-09-30 the
  wiki compile, the #ops-control poller, and the Codex session-capture worker are covered; the last
  reads **Degraded** (amber) when any capture has failed delivery for over a day while the worker
  itself keeps running. Since 2026-10-24 the three earnings-put jobs are slot-aware: once a launchd
  slot plus its grace (1.5 h daily, 2 h weekly scan, 1 h report) passes with no heartbeat, the job
  reads **Missed** (Mac off or job unloaded). A `partial` heartbeat (suspected Yahoo outage, nothing
  written) reads **Partial**. Both escalate like Failed, and both are alert-only.
  Since 2026-11-05 the Mac Studio's `gainers-analysis` job is read over Tailscale from the
  `status.json` it publishes on the hub (read-only GET, 5 s timeout): **Failed** (with its `error`
  line), **Stuck** (running over 2 h), **Missed** (weekday run 1 h overdue), **Stale** (last success
  over 26 h, 74 h on Mon/weekend) and **Unreachable** all escalate; OK shows its `heartbeat` line.
- **Server probes** — local port checks (including the dashboard-hub root on :8800), and since 2026-10-25 a
  HEAD of the Studio hub's `catalog.json`, whose `Last-Modified` is the hub index job's success stamp
  (stale past 1 h). Plus a remote HTTP HEAD of the Mac Studio screener with
  `Last-Modified` freshness; an asleep remote host shows amber, never a false red.
- **OpenRouter credit** (`openrouter_usage.py`, 2027-01-01) — the prepaid credit left on OpenRouter and the spend
  per API key today, this week, this month and all time. Keys are named after the job that uses them, so this
  reads as spend per job. It turns amber when the balance drops under a level you choose, when a key has used up
  its own limit, or when the figures cannot be read; it never escalates. Shown on both pages. Off until its key
  file exists (see How to Use).
- **Grouped dashboard** — 9 purpose-group cards with health rollups (retired and one-time tasks
  live only in the collapsed section at the bottom, so they never drag a card's count down), script-jobs table, servers
  strip, global attention list, Lane-2 digest queue view, and a >26h staleness banner that exposes a
  dead watcher.
- **Morning Page** (`morning_page.py`, 2026-09-06) — a read-only one-screen summary rendered right
  after every `watch.py` run: six computed summary bullets, a today's-fires timeline (ran / due /
  missed / upcoming with a NOW marker), Needs-a-look items that link to the routine's anchor on
  Mission Control, open Lane-2 digest items plus Slack alert-channel links, a Fleet tile, Claude plan
  gauges (amber at 50%, red at 80%), and token burn by vendor (Claude vs OpenAI, yesterday and 7 days,
  stacked daily chart, 7-day API-equivalent cost). No model writes it, so it renders with the Claude
  app closed. It never writes to any source it reads. Two staleness banners: one at render time when
  `ops-status.json` is over 26 hours old (the watcher did not run), and one the browser raises itself
  when the page's own render stamp is over 26 hours behind the viewer's clock (the renderer crashed or
  no runner rebuilt it). The second re-checks whenever the tab regains focus, so a page left open on a
  phone turns red on its own.
- **Run-record shadow (2026-09-30)** — for a routine that fired and went silent, the runner agent
  fetches the scheduler's run record and `watch.py` proposes a verdict: a session that died on a
  transient server or network error is flagged restart-eligible or blocked by guard. Shadow mode
  reports only; the fleet-sentinel logs `shadow-would-restart` / `shadow-blocked` rows for Ed's review.
- **Retired vs disabled** — a disabled task whose description opens `[RETIRED ...]` reads
  **Retired** and is not flagged. Any other disabled task keeps the daily "verify this is
  intentional" flag until someone records the decision in its description.
- **Escalation-policy routing** — the daily `ops-watcher` task DMs Ed only for severity-gate issues,
  files noteworthy items to the evening digest, and stays silent on healthy days.
- **Daily summary** (`daily_summary.py`, 2026-12-30) — one #ops-control message each morning with the
  OK counts for routines, script jobs and servers, the OpenRouter credit left, and a line per problem. It is sent by the launchd
  poller, not by Claude, and says "DATA IS OLD, health unknown" when the dashboard did not refresh.

### STALLED verdict (added 2026-09-03, committed 2026-09-04)

`watch.py` marks a routine **stalled** when `lastRunAt` shows it fired but no heartbeat arrived for that fire within 2 hours (`STALL_GRACE`). `lastRunAt` proves dispatch, never completion; only a heartbeat proves completion. Stalled is alert-only: the fleet-sentinel never auto-restarts it, because the run may have finished its real work and merely failed to report. The verdict does not know *why* the heartbeat is missing — an unanswered approval prompt and a session that died on an API or network error look identical from here (see Known Limitations). Guarded on prior heartbeat history, so a routine that has never written a footer is not flagged.

## File Descriptions

| File | Role |
|---|---|
| `AGENTS.md` | Canonical agent guide — file map, data contract, invariants, verification gates. |
| `watch.py` | The engine: health computation + dashboard render (stdlib only). |
| `morning_page.py` | Read-only Morning Page renderer (stdlib only) — writes `morning-page.html` and nothing else. |
| `fleet_watchdog.py` | Out-of-band hourly liveness monitor (launchd, no Claude dependency) — alerts #ops-control (fallback #ai-briefing) on a blocked sign-in, fleet silence, or a single stale routine. A stale-sign-in warning alone no longer alerts (2026-12-30). |
| `openrouter_usage.py` | Reads OpenRouter credit and spend per key (read-only, stdlib only); run by hand it prints them. |
| `daily_summary.py` | Builds and sends the one daily #ops-control summary; run it by hand to print today's message without sending. |
| `tests/` | Stdlib unit tests, including synthetic replays of the watchdog's real outages and false alarms. |
| `slack_ops_poller.py` | Inbound #ops-control command poller (launchd, no Claude dependency) — `status`/`help`/`kick` handled directly, `rerun`/`ack` queued for the fleet-sentinel task. Phase 4b. Also triggers the daily summary. |
| `com.edmatibag.slack-ops-poller.plist` | launchd job for the poller (3-min interval; install instructions in the file header). |
| `SCHEDULE.md` | How the daily sweep is scheduled and its runtime prerequisites. |
| `OPS-RUNBOOK.md` | Operator runbook: the detect/repair/command system in one picture, the five Slack commands, incident playbooks by failure class, and the full rebuild appendix. |
| `samples/sample.hosts.local.json` | Shape of `runs/hosts.local.json`: tailnet hostnames for the Studio probes and hub links (gitignored). |
| `samples/sample.openrouter.local.json` | Shape of `runs/openrouter.local.json`: the low-credit warning level (gitignored). |
| `samples/` | Scrubbed samples of the gitignored runtime data. |
| `CONTRIBUTING.md` | Commit format + README standards (canonical copy). |
| `CHANGELOG.md` | Dated log of notable changes. |
| `mission-control.html` | Generated dashboard (gitignored — rebuilt every run). |
| `morning-page.html` | Generated Morning Page (gitignored — rebuilt after every `watch.py` run). |
| `runs/morning-page.local.json` | Gitignored Slack workspace + channel ids for the Morning Page's channel links (sample in `samples/`). |
| `runs/daily-summary-state.json` | Gitignored record of whether today's summary went out. |
| `runs/` | Runtime data: snapshot, heartbeats, ops-status + dated history (gitignored). |

## How to Use

Open `mission-control.html` in any browser — it regenerates every morning via the `ops-watcher`
scheduled task (~8:04 AM). To refresh on demand:

```bash
cd ~/Documents/Claude/Projects/Mission-Control-Dashboard
# 1. write a fresh list_scheduled_tasks JSON array to runs/scheduled-tasks-snapshot.json
# 2. then:
python3 watch.py
```

The printed summary (ROUTINES / SCRIPT-JOBS / SERVERS / DIGEST / ESCALATE-CANDIDATE) is the same
interface the watcher agent reads.

To see today's #ops-control summary without sending it: `python3 daily_summary.py`.

Open `morning-page.html` for the one-screen morning view. It is regenerated by the same runners
right after `watch.py` (ops-watcher 8:04 AM; fleet-sentinel 9 AM and 8 PM sweeps — the 8 PM pass
carries that day's token-burn numbers). To refresh on demand:

```bash
cd ~/Documents/Claude/Projects/Mission-Control-Dashboard && python3 morning_page.py
```

Open it through the dashboard hub, not from this folder: the hub stages every dashboard under its
own slug directory (`<root>/morning-page/`, `<root>/mission-control/`, `<root>/command-center/`,
`<root>/token-burn/`), and since 2026-10-25 the page's links to Mission Control, the Command Center
and Token Burn are relative hub paths (`../mission-control/mission-control.html` and so on). They
resolve on `https://<STUDIO_TAILNET_HOST>/morning-page/morning-page.html` (hub), on
the MacBook origin `https://<MACBOOK_TAILNET_HOST>/morning-page/morning-page.html`,
and from the staged root on disk (`/Users/Shared/dashboards/morning-page/morning-page.html`). Opened
straight from this repo folder, those three links have no sibling directory to point at and 404; the
server links (AI Briefing, Earnings Put Screener, Open Brain review) work either way. Needs-a-look
items jump to `../mission-control/mission-control.html#<task-id>`; Slack channel rows open the
channel in the Slack app when `runs/morning-page.local.json` holds the channel ids (copy
`samples/sample.morning-page.local.json` and fill it in). Group membership, launchd jobs, and servers
are configured in the constants at the top of `watch.py`.

### OpenRouter credit (optional, one-time setup)

Jobs' own keys cannot read the balance or other keys' spend, so this needs a separate read-only key.

1. On OpenRouter, open Settings, then Management API Keys, then New key. Set an expiration. Under Access level
   choose **Custom**, set **Billing** and **API keys** to **Read Only**, and leave the rest at None.
2. Leave the new key on screen. In Terminal (not in an AI chat), run this first; then copy the key, paste it at the
   prompt and press Return. Nothing is shown as you paste, and the key stays out of your shell history:

   ```bash
   mkdir -p ~/.config/claude-alerts && (umask 077; printf 'Paste the key, then Return: '; read -rs K; printf %s "$K" > ~/.config/claude-alerts/openrouter_management_key; echo)
   ```

3. Copy `samples/sample.openrouter.local.json` to `runs/openrouter.local.json` and set `warn_below_usd`.
4. Check it: `python3 openrouter_usage.py` prints the balance and spend, and writes nothing. The pages pick it up
   on the next `watch.py` run.

To turn it off, delete the key file, and delete the key on OpenRouter.

### Update / refresh

Edit constants in `watch.py` (`GROUPS`, `SCRIPT_JOBS_STATIC`, `SERVERS`) to change coverage; run the
AGENTS.md verification gates before committing. For the Morning Page, edit the constants at the top of
`morning_page.py`: `NAMES` (timeline short names), `FOLD` (multi-fire routines collapsed to chosen
hours), `TIMELINE_LAUNCHD`, `SOURCE_LINKS`, `ALERT_CHANNELS`; channel ids go in the gitignored
`runs/morning-page.local.json`. Add a dated CHANGELOG entry and refresh this README
on every `feat`/`fix`/`data` commit. Runtime data and the rendered dashboard are never committed —
update `samples/` instead when a shape changes.

## Data Sources

- `runs/scheduled-tasks-snapshot.json` — the shared scheduled-task registry (`~/.claude/scheduled-tasks`),
  snapshotted by the watcher each run.
- `runs/heartbeat.jsonl` — appended by each routine's attention-layer footer.
- `runs/task-runs-snapshot.json` — scheduler run records (`list_task_runs`) for the tasks watch.py
  names on `RUN-RECORD-CANDIDATES:`, written by the runner agent; ignored after 1 hour.
- `~/Documents/Claude/Projects/AI-orchestration-layer/runs/digest.jsonl` — the Lane-2 queue (owned by
  ESCALATION-POLICY.md there; read-only view here).
- launchd evidence: `~/Library/Logs/tokenburn/last-success`, `~/Open-Brain/.digest.log`,
  `~/Open-Brain/.wiki-compile.log` (last line must read `compile OK`), `runs/ops-poller-state.json`
  (rewritten only after a successful Slack read), `~/.codex/session-capture/logs/worker.log` and
  `adapter.jsonl` (delivery attempt counters), heartbeat rows for the three earnings-put launchd jobs (`earnings-put-weekly-scan`, `-daily-scan`, `-weekly-report`, since 2026-09-10), the earnings
  screener's `_launchd_scan.log`, and the Studio's `<hub>/gainers-analysis/status.json` (hub URL from
  `runs/hosts.local.json`).
- Morning Page only (all read-only): `~/Documents/Claude/Projects/Token Burn Dashboard/daily-burn.json`
  (tokens by source per day; Claude = Cowork + Claude Code, OpenAI = Codex exact + ChatGPT estimated,
  cache excluded), `sessions.json` (API-equivalent cost, Anthropic models only), `chatgpt-export-meta.json`
  (how far the manual ChatGPT export reaches), the `USAGE_SUMMARY` block inside
  `~/Documents/Claude/claude-token-dashboard.html` (plan limits scraped by the 6:10 PM task), and
  `AI-orchestration-layer/runs/repair.jsonl` + `ops-commands.jsonl` (restarts, queued Slack commands).
  Token data is a day behind in the morning render; the 8 PM render catches up.
- OpenRouter management API (https://openrouter.ai/docs/guides/overview/auth/fine-grained-management-keys) —
  `GET /api/v1/credits` (credit bought and used) and `GET /api/v1/keys` (spend per key). Needs a read-only
  management key. Two calls per `watch.py` run, 8 s timeout, one retry.
- Servers: localhost port 8800 (hub root), `https://<STUDIO_TAILNET_HOST>:8444/index.html` (screener) and the
  dashboard-hub catalog `https://<STUDIO_TAILNET_HOST>/catalog.json` (stale past 1 h).

## Known Limitations

- Scheduled tasks run only while the Claude app is open; a missed fire runs at next launch.
- The Mac Studio probe requires both machines on the same LAN — away from home it reads amber
  "Unreachable".
- Session-scoped Cowork task state and cloud routines are not enumerable via any tool.
- Heartbeat coverage starts from each routine's first post-footer run.
- A manual earnings-put run writes no heartbeat by design, so a failed or missed scheduled run keeps
  its red verdict until the next scheduled run reports, even after a manual rerun repaired the output.
- STALLED cannot name its cause. `watch.py` sees dispatch (`lastRunAt`) and completion (heartbeat)
  but not the scheduler's run record, so a run parked on an approval prompt and a session killed by
  an API or network error look the same. On 2026-09-29 both stalled routines were actually API
  deaths.
- The dashboard refreshes only when a runner calls `watch.py` (8:04 AM, 9 AM, 8 PM), so between
  sweeps it can show a routine as stalled or missed after it has since run cleanly.
- Morning Page: OpenAI cost shows `n/a` because `sessions.json` carries no Codex or ChatGPT cost rows
  (its pricing table is Anthropic-only).
- Morning Page: Slack per-channel alert counts are Phase 2 — the ops bot is only in #ops-control, so
  channel rows show the link and "not read yet". Digest items are not linked (they live in a local log).
- Morning Page: plan limits are parsed out of the Command Center HTML, so a moved or renamed block
  breaks the tile. A limit the Command Center could not read arrives as the string `n/a`; the gauge
  shows `n/a` with an empty bar (since 2026-10-25; before, the render crashed on it).
- Morning Page: the dashboard links assume the hub's sibling-slug layout, so the page opened from
  this repo folder has dead Mission Control / Command Center / Token Burn links.
- Morning Page: the page-staleness banner trusts the viewing device's clock. A device with a wrong
  clock shows it early or late; it never affects the rendered figures.

- OpenRouter: spend is per key, not per job. Two jobs on one key share a row, and a job's first run on a new key
  starts a new row.
- OpenRouter: days, weeks and months follow UTC, so "today" starts at 5 PM the day before in Phoenix.
- OpenRouter: the figures are as of the last `watch.py` run. Spend by deleted keys appears only in the "Not tied
  to a listed key" row, and keys in another OpenRouter workspace may be missing from the list.
- OpenRouter: tested against a fake server that follows the published format, not the live service.
- Daily summary: one message a day is final. If the morning check lands after a "data is old" message,
  the good news waits for the next morning.
- Daily summary: it shows the state at the morning check; later failures reach Slack through ops-watcher,
  fleet-sentinel and the watchdog as before.
- Watchdog: an outage that logs only sign-in warnings is reported after about 3 quiet daytime hours, not
  within the hour; a failed session start still alerts at the next hourly check.
- Watchdog tests use synthetic logs built from the documented incidents, not the real Claude log.

## Workarounds

- **Claude app closed at fire time:** the staleness banner on the dashboard is the tell that the
  watcher itself did not run.
- **Mac Studio off-LAN:** no workaround. By design the amber "Unreachable" is not an escalation.
- **Non-enumerable task state:** the fleet was consolidated into the shared registry on 2026-07-28
  precisely to close that gap.
- **Heartbeat coverage gaps:** heartbeat absence is treated as neutral, never as failure.
- **STALLED cause unknown:** the detail text lists both causes and points at the task's run history.
- **Stale between sweeps:** refresh on demand with `python3 watch.py` (see How to Use).
- **OpenRouter spend per job:** give each job its own key, named after the job.
- **OpenRouter key expired:** the page says "rejected the key"; repeat the one-time setup with a new key.
- **OpenAI cost `n/a`:** no workaround in this repo; adding that belongs to the Token Burn Dashboard
  repo.
- **Slack per-channel counts:** no workaround until Phase 2; channel rows still link to the channel.
- **Plan-limits parse break:** no workaround. The tile says "unavailable" and the run report prints
  `gaps: plan-limits`, so the break is visible.

## Build Notes

Single-file Python (3.9+, stdlib only — no venv, no requirements). All rendering is inline HTML/CSS
with Ed's Teal-Sage brand tokens embedded (Fraunces/Inter/IBM Plex Mono via Google Fonts; light +
dark via `prefers-color-scheme`; status colors from the semantic palette, never brand teal). Every
network probe carries a timeout and the script always exits 0 — interpretation belongs to the watcher
agent, arithmetic to the script. Escalation semantics come from the AI-orchestration-layer's
ESCALATION-POLICY.md four-lane contract.

---
*Last updated: 2027-01-01*

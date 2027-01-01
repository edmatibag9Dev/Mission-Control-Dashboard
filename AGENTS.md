# AGENTS.md — guide for AI agents working in this repo
> Standard: REPO-STANDARD 2026-10-09 · Commits, README and staging: CONTRIBUTING.md

This file is the canonical entry point for any AI agent (Claude Code, Cowork, Codex, etc.) asked to
**use, reference, extend, or rebuild** this project. Read it before acting.

## What this repo is

Mission Control Dashboard: the health-monitoring layer for Ed's automated fleet — every Cowork/Claude
scheduled routine, the personal launchd script jobs, and the local/remote servers — rendered as one
brand-styled HTML dashboard and swept every morning by the `ops-watcher` scheduled task. Extracted
2026-07-28 from the AI-orchestration-layer repo (its BUILD-PLAN Phase 4 "attention layer").

Design in one line: **deterministic evidence beats notification-watching — health is computed from
cron-vs-lastRun math, self-reported heartbeats, job success stamps, and server probes, never from
noticing an absent Slack ping.**

## File map

| Path | Committed? | Purpose |
|---|---|---|
| `AGENTS.md` | yes | This guide. |
| `README.md` | yes | Human quickstart. |
| `llms.txt` | yes | Machine-readable index. |
| `watch.py` | yes | The whole engine: routine health calc, launchd checks, server probes, dashboard render. |
| `morning_page.py` | yes | **Read-only** one-screen Morning Page renderer: bullet summary, today's fires timeline, needs-a-look, alerts, fleet, Claude plan limits, token burn by vendor (+7-day cost). Reads `ops-status.json`, the snapshot, heartbeats, the digest queue, the Token Burn JSON files, and the Command Center's `USAGE_SUMMARY`; writes only `morning-page.html`. |
| `fleet_watchdog.py` | yes | **Out-of-band** liveness monitor run by launchd, NOT by Claude. Judges routine health from work artifacts + the Claude app log; never from `lastRunAt`. See `WATCHDOG.md`. |
| `openrouter_usage.py` | yes | OpenRouter credit left and spend per API key (read-only). Called by `watch.py` only; run by hand it prints the same block. |
| `daily_summary.py` | yes | The one daily #ops-control message, sent by `slack_ops_poller.py` each morning. Reads `ops-status.json`; never re-judges a status. |
| `WATCHDOG.md` | yes | Why the fleet watchdog exists (the 2026-08-19 outage), how it detects, and how to operate/test it. |
| `runs/daily-summary-state.json` | **no (gitignored)** | Whether today's summary went out. |
| `tests/` | yes | Stdlib unit tests for the summary and the watchdog. Watchdog: synthetic replays of the Aug 19 and Dec 6 outages and the Dec 23-30 false alarms. |
| `runs/watchdog-state.json` | **no (gitignored)** | Fleet-watchdog dedup state + awake-tick ledger. |
| `SCHEDULE.md` | yes | How the daily ops-watcher sweep is scheduled + prerequisites. |
| `CONTRIBUTING.md` | yes | Commit format + README standards (canonical copy). |
| `CHANGELOG.md` | yes | Dated change log. |
| `samples/` | yes | Scrubbed samples of the gitignored runtime data so the repo previews. |
| `mission-control.html` | **no (gitignored)** | Generated dashboard — rebuilt by every run; never hand-edit. |
| `morning-page.html` | **no (gitignored)** | Generated Morning Page — rebuilt after every `watch.py` run; never hand-edit. |
| `runs/hosts.local.json` | **no (gitignored)** | Tailnet hostnames: `studio_host`, `hub_url`, `screener_url`. Read by `watch.py` (SERVERS) and `morning_page.py` (SOURCE_LINKS). Without it the probes fall back to `eds-mac-studio.local` and the hub links to `localhost:8800`. Sample in `samples/`. |
| `runs/morning-page.local.json` | **no (gitignored)** | Slack workspace + channel ids for the Morning Page's channel links. Sample in `samples/`. |
| `runs/openrouter.local.json` | **no (gitignored)** | `warn_below_usd`: the OpenRouter balance at which Mission Control says LOW. Never holds the key. Sample in `samples/`. |
| `CONFIG.local.md` | **no (gitignored)** | Real values for placeholders in committed docs (`<SLACK_WORKSPACE>`, `<SLACK_CHANNEL_ID>`, `<SLACK_USER_ID>` in OPS-RUNBOOK.md). |
| `runs/` | **no (gitignored)** | Runtime data: task snapshot, heartbeats, ops-status, dated history archives. |

External dependencies (read, never owned here):
- `~/Documents/Claude/Projects/AI-orchestration-layer/ESCALATION-POLICY.md` — the four decision lanes
  the watcher routes by.
- `~/Documents/Claude/Projects/AI-orchestration-layer/runs/digest.jsonl` — the Lane-2 queue.
  **Owned by the escalation policy / evening-digest task; this repo only reads it** (the watcher agent
  may append rows per the policy, never edit or deliver).
- launchd evidence files (`~/Library/Logs/tokenburn/last-success`, `~/Open-Brain/.digest.log`,
  earnings screener `_launchd_scan.log`) and server ports/URLs configured at the top of `watch.py`.
  Since 2026-09-10 a script job may also name a `heartbeat` task: the earnings-put launchd jobs
  self-report to `runs/heartbeat.jsonl` on every exit path, and that row wins over file mtime.
  Since 2026-10-24 those three are slot-aware (`cron` + `grace_h`): a passed slot with no heartbeat
  reads `missed`, and a `partial` heartbeat (suspected Yahoo outage, nothing written) reads
  `partial`. Both are in `BAD_JOB`, so they set ESCALATE-CANDIDATE like `failed`.
- `<HUB_URL>/gainers-analysis/status.json` (2026-11-05) — the Mac Studio's `gainers-analysis` launchd
  job, read over Tailscale by `check_gainers_analysis()`. Fields and health rules are owned by
  `projects/gainers-analysis/MONITORING.md` in `edmatibag9Dev/rob-booker-chat-api`. Read-only GET,
  5 s timeout. Its `stuck` and `unreachable` are in `BAD_JOB` (Ed asked for both to alert).

- OpenRouter management API (2027-01-01): `GET /api/v1/credits` and `GET /api/v1/keys`, with the key in
  `~/.config/claude-alerts/openrouter_management_key` (chmod 600, owner-provisioned). No key file = off.

## The data contract

Three JSONL/JSON shapes every consumer depends on:

**`runs/heartbeat.jsonl`** — appended by every routine's attention-layer footer at end of run:
```json
{"task": "daily-ai-morning-briefing", "ts": "2026-07-28T08:43:00-07:00", "status": "ok", "note": "edition #42 published"}
```
`status` ∈ `ok | partial | failed`. A `failed`/`partial` heartbeat covering the last expected fire
**overrides** an OK computed from `lastRunAt`.

**`runs/scheduled-tasks-snapshot.json`** — verbatim `list_scheduled_tasks` output written by the
watcher agent before each engine run (array of `{taskId, description, schedule, cronExpression?,
fireAt?, enabled, nextRunAt?, lastRunAt?, jitterSeconds}`).

**`runs/task-runs-snapshot.json`** (shadow week, 2026-09-30) — written by the runner agent only for the
tasks on watch.py's `RUN-RECORD-CANDIDATES:` line, then watch.py runs once more:
```json
{"written_at": "2026-09-30T20:19:00-07:00", "runs": {"rockwell-daily-capture": [<list_task_runs runs, verbatim>]}}
```
Ignored when older than 1h. A matched `failed` record with a transient error yields a `tasks[].shadow`
proposal (`class`, `restart_eligible`, `blocked_by`, `session_id`, `summary`). While `SHADOW = True` the
routine's `status` is never changed — the proposal is report-only.

**`runs/ops-status.json`** — the engine's output: `{generated_at, tasks[], script_jobs[], servers[],
openrouter, digest, summary}`. A dated copy lands in `runs/history/ops-status-<date>.json` per run (history-strip
data). `openrouter` is `{status: off|ok|low|unreadable, detail, balance, used, warn_below, unlisted, keys[]}`;
`keys[]` is `{name, disabled, day, week, month, total, last_used, limit_left}` in dollars, UTC periods.

Invariants an agent must preserve:
1. `heartbeat.jsonl` and `digest.jsonl` are **append-only** — never rewrite, reorder, or delete rows.
2. Heartbeat **absence is neutral** — never treat a missing heartbeat as failure. One exception
   (2026-10-24): a script job that carries `cron` + `grace_h` writes a heartbeat on every exit path,
   so no heartbeat of any status since its last slot plus grace is `missed`. Alert-only — nothing
   restarts launchd jobs.
3. Routine statuses come only from `watch.py`'s computation — agents never hand-assign health.
4. `mission-control.html` is generated — edits go in `render_html()`, never the artifact.
7. `morning_page.py` is read-only over every source and writes only `morning-page.html`. It must never
   write to `ops-status.json`, `mission-control.html`, the token dashboards, or any routine's output —
   the routines keep producing their own HTML, alerts, and summaries untouched (Ed, 2026-09-06).
8. Slack channel ids live only in `runs/morning-page.local.json` (gitignored); the committed script
   carries channel *names* only.
5. The tokenburn pair's health keys off the **last-success stamp**, never watchdog log mtime
   (the watchdog is silent by design when healthy).
6. Remote-server `unreachable` is amber and never escalates alone; reachable-but-stale content is red.
   Exception: the `gainers-analysis @ eds-mac-studio` script job escalates on `unreachable` — a job
   read only over the network has no other evidence (2026-11-05).
9. `retired` (disabled + description opens `[RETIRED`) and job `degraded` are amber/grey states that
   never escalate alone. `degraded` means the job runs but some work items are not landing.
10. The STALLED detail must not assert a single cause unless a matched scheduler run record proves it
    (2026-09-29: two "approval prompt" stalls were API deaths). A `succeeded` record is never proof
    of work — the 2026-09-20 briefing run was "succeeded" after 6 seconds.
12. `daily_summary.py` posts at most once a day and never shows data over 2 hours old as health. Its trigger
    stays outside Claude (the launchd poller): from `watch.py` or a routine prompt it would go silent in
    the very outage it has to report. A status it does not know is listed as broken, never dropped.
11. `SHADOW` in watch.py flips to False only on Ed's explicit approval after the shadow review. Until
    then a shadow proposal must never change a routine's `status`.
13. OpenRouter credit is amber at worst (also in the daily summary) and never sets ESCALATE-CANDIDATE. `openrouter_usage.py` only ever sends
    GET, never follows a redirect, and copies named fields only: the API's `label` field holds part of a real
    key. The management key never appears in output, logs, `runs/`, a commit or a chat.

## How it works

Pipeline — native Mac runtime.

1. The `ops-watcher` scheduled task (daily ~8:04 AM, `~/.claude/scheduled-tasks/ops-watcher/SKILL.md`)
   snapshots `list_scheduled_tasks` into `runs/`.
2. `python3 watch.py` computes, in local time: per-routine health (cron prev-fire vs `lastRunAt`,
   jitter + 45-min grace; heartbeat override; not-yet-run and on-demand handling), launchd job health
   (stamp/evidence-file freshness), server health (local port connect, remote HTTP HEAD with
   Last-Modified freshness), and digest-queue aging — then writes `ops-status.json` + dated archive
   and renders `mission-control.html` (8 purpose-group cards, script-jobs table, servers strip,
   attention list, >26h staleness banner).
3. The watcher agent routes the printed summary per the escalation policy: urgent → one Slack DM to
   Ed; noteworthy → Lane-2 digest rows; healthy → dashboard only. Separately, the poller posts the one
   daily summary after 8:15 AM (`daily_summary.py`), healthy or not.
4. `python3 morning_page.py` (same runners, right after `watch.py`: ops-watcher 8:04 AM, fleet-sentinel
   9 AM and 8 PM sweeps) renders `morning-page.html` from the files step 2 just wrote plus the Token
   Burn JSON and the Command Center's `USAGE_SUMMARY` block. Summary bullets are computed from the
   numbers — no model in the loop — so the page renders even when the Claude app is closed.

## How to extend

- **New routine group / regroup:** edit `GROUPS` in `watch.py`.
- **New launchd job:** add to `SCRIPT_JOBS_STATIC` (evidence file and/or `heartbeat` task name +
  `max_age_h`; a heartbeat job that reports on every exit path should also get its launchd `cron`
  and a `grace_h` that covers its worst-case run, so a skipped fire reads `missed`); jobs with bespoke logic (like the tokenburn stamp pair) get a block in
  `check_script_jobs()`. Mirror it in `fleet_watchdog.py` `ROUTINES` (cron + evidence) and in
  `morning_page.py` `TIMELINE_LAUNCHD`.
- **New server:** add to `SERVERS` (`kind: "port"` local, `kind: "http"` with `max_age_h` + `remote`).
- **New status:** add to `BADGE` and, if it affects escalation, to `BAD_*` tuples. Add healthy or amber
  ones to `SECTIONS` in `daily_summary.py` too; otherwise the summary lists them as broken.
- **Layout:** all HTML/CSS lives in `render_html()`; brand tokens are inlined per Ed's brand guide.
- **Digest queue view:** one list item per open row, newest first. `digest_headline()` (first sentence,
  90-char cap, "source YYYY-MM-DD:" prefix stripped) is the title; `digest_bullets_html()` turns the
  rest of the text into the "Details" bullet list. Rows render best when `text` opens with one short
  sentence that states the finding.
- **Morning Page:** timeline short names in `NAMES`, folded multi-fire routines in `FOLD`, launchd
  timeline cells in `TIMELINE_LAUNCHD`, footer links in `SOURCE_LINKS`, channel names in
  `ALERT_CHANNELS` (ids in the local config). Layout lives in `render()` of `morning_page.py`.

> ⛔ `watch.py` must stay dependency-free (stdlib only) and must never hang: every network probe
> carries a timeout, and the script always exits 0 — the watcher agent interprets the summary.

## Privacy — hard rules

- Never commit `runs/` contents or `mission-control.html` — they embed real schedules, run times, and
  finding texts. Samples in `samples/` are the committed stand-ins.
- No emails, Slack IDs, tokens, or keys in committed files. Home paths and LAN hostnames
  (`eds-mac-studio.local`) are acceptable per the repo standard.
- OpenRouter key names, balances and spend are private: they exist only in `runs/` and the rendered pages. Docs,
  tests and samples use made-up names and amounts.
- Digest item texts pass through the dashboard — they may reference other projects; that is why the
  rendered HTML stays gitignored.
- Tailnet hostnames (`*.ts.net`) never appear in committed files; they live in `runs/hosts.local.json`. Docs use `<STUDIO_TAILNET_HOST>` / `<MACBOOK_TAILNET_HOST>`.

## Verification gates

Run before declaring a change done:

1. `python3 watch.py` exits 0 and prints ROUTINES / SCRIPT-JOBS / SERVERS / DIGEST / ESCALATE lines (plus OPENROUTER once its key file exists).
2. `runs/ops-status.json` parses and `summary` counts match the printed lines.
3. `mission-control.html` opens with no missing sections (groups, script jobs, servers, digest, retired).
3b. `python3 morning_page.py` exits 0, prints a MORNING-PAGE line with no unexpected `gaps:`, and
   `morning-page.html` opens with summary, timeline, needs-a-look, alerts, fleet, plan, burn, links.
4. A synthetic failed heartbeat for a routine that ran flips it to FAILED and sets
   ESCALATE-CANDIDATE: YES (then remove the synthetic row).
5. `git status --short` shows no `runs/` or `mission-control.html` entries staged.
6. Scrub grep (`grep -rniE "@gmail|xoxb-|\bsk-[a-z0-9]{8,}|api[_-]key\s*[:=]" --exclude-dir=.git .`)
   matches nothing committed.
7. Staged named paths only, and `git diff --cached --name-status --diff-filter=D` prints nothing — staging rules: [CONTRIBUTING.md → What to Stage](CONTRIBUTING.md#what-to-stage--never-commit-blindly).
7b. `/usr/bin/python3 -m unittest discover -s tests` passes (about 30 seconds; sends nothing).
8. `python3 ~/.claude/skills/repo-standard/scripts/repo-check.py .` reports no FAIL lines.

## ⚠ `lastRunAt` IS NOT A LIVENESS SIGNAL

Learned the hard way on **2026-08-19**, when a stale Claude OAuth session
(`session_stale_relogin`) killed all 15 scheduled routines for 11 days without a single alert.

`lastRunAt` from `list_scheduled_tasks` is stamped when a dispatch is **cleared as stale**, not
only when a run succeeds. During the outage every task reported a recent `lastRunAt` and
`enabled: true` while none had executed in days — `daily-ai-morning-briefing`'s
`lastRunAt: 2026-08-30T15:00:48Z` was *exactly* its "Cleared stale pending dispatch" moment.

**Any tooling that treats `lastRunAt` as proof of life will report a dead fleet as healthy.**
The real signals are `runs/heartbeat.jsonl` (routines self-report at end of run), each routine's
own output artifacts, and `~/Library/Logs/fleet-watchdog/last-ok`.

`watch.py` still reads `lastRunAt` for scheduling arithmetic, which is fine — but it cross-checks
heartbeats, and `fleet_watchdog.py` never reads it at all.

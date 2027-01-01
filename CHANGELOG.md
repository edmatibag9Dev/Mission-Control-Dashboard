# Changelog

All notable changes to Mission Control Dashboard are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); dates are America/Los_Angeles.
Gitignored data/output files are never committed.

## [2027-01-01] — OpenRouter credit and spend per job

Credit ran short on 2026-12-29 and the AI briefing lost its quality score; no page showed the balance or which job
was spending it.

### Added
- **`openrouter_usage.py`** — reads the credit left and the spend per API key with two read-only calls. Amber under
  a balance Ed chooses, when a key is at its own limit, or when the figures cannot be read. Off until
  `~/.config/claude-alerts/openrouter_management_key` exists.
- **`watch.py`** — an `openrouter` block in `ops-status.json`, a tile and a section on Mission Control, a line under
  Needs attention when amber, and an `OPENROUTER:` line for the runner. It never sets ESCALATE-CANDIDATE.
- **`morning_page.py`** — a summary bullet, a tile, and a Needs-a-look row when amber. Still no network calls.
- **`daily_summary.py`** — the #ops-control message carries the credit left every day, and a "to watch" line when it
  is low or unreadable. No key names, except a key that is at its own limit.
- **`tests/test_openrouter_usage.py`**, **`samples/sample.openrouter.local.json`**.

### Security
- The key needs Billing and API keys at Read Only and nothing else. It is never printed or stored, redirects are
  refused, and the API's partly masked key label is dropped.


## [2026-12-30] — One daily summary in #ops-control

### Added
- **`daily_summary.py`** — one message each morning after 8:15 AM: OK counts for routines, script jobs and
  servers, then a line per problem. Data over 2 hours old is reported as "DATA IS OLD, health unknown", with
  no counts. At most one message a day.
- **`tests/test_daily_summary.py`** — timing, once-a-day, stale and corrupt data, offline and late-wake cases.

### Changed
- **Healthy days are no longer fully silent.** Ed asked for a daily report because he cannot open the dashboard
  every day; SCHEDULE.md and AGENTS.md now say so.
- **`slack_ops_poller.py`** — triggers the summary (its launchd job needs no Claude), and uses the Mac's own
  clock instead of the `TZ` in the plist.


## [2026-12-30] — Watchdog stops calling a healthy fleet blocked

### Fixed
- **`fleet_watchdog.py`** — a stale-sign-in warning (`AUTH_WARN`) alerts only when the fleet has also gone
  quiet. One log line used to be enough: 21 false "blocked" alerts from 2026-12-23 to 12-30.
- **`fleet_watchdog.py`** — ignores an inherited `TZ` and accepts a run up to 90 minutes before its slot.
  A pinned `America/Los_Angeles` put the watchdog an hour behind the Mac after 2026-11-01, so 9-14 of 18
  healthy routines read stale.
- **`fleet_watchdog.py`** — `AUTH_BLOCKED` needs a failed start newer than the last good one.
- **`fleet_watchdog.py`** — one routine failing alone is reported. It used to be filed as backlog as soon as
  any other routine started.

### Changed
- Outage length in the Recovered message counts from the last sign of life, not the first log warning.
- 12 hours of awake silence now alerts even when sign-in looks fine.

### Added
- **`tests/`** — synthetic replays of Aug 19, Dec 6 and Dec 23-30, plus single-routine and Mac-asleep cases.


## [2026-11-05] — Mac Studio gainers-analysis job in Script jobs

### Added
- **`watch.py`** — `check_gainers_analysis()` reads the Studio's `<hub>/gainers-analysis/status.json` over
  Tailscale (read-only GET, 5 s timeout) and shows it as `gainers-analysis @ eds-mac-studio`. Health rules
  follow the job's MONITORING.md: failed (shows `error`), stuck (running > 2 h), missed (`next_scheduled`
  > 1 h past), stale (`last_success` > 26 h; 74 h on Monday and, by assumption, the weekend), unreachable.
  OK shows the `heartbeat` line. A run still under 2 h reads In window.
- **`watch.py`** — new `stuck` badge; `stuck` and `unreachable` join `BAD_JOB`, so they set
  ESCALATE-CANDIDATE. No other job produces either status.
- **`morning_page.py`** — a timeline cell for the weekday 18:30 run.


## [2026-10-25] — Tailnet hostnames move out of the public repo

### Changed
- **`watch.py`**, **`morning_page.py`** — the Studio hostname, hub URL and screener URL come from
  `runs/hosts.local.json` (gitignored; `samples/sample.hosts.local.json` shows the shape). Without the
  file, probes fall back to `eds-mac-studio.local` and hub links to `localhost:8800`.
- README, CHANGELOG and AGENTS use `<STUDIO_TAILNET_HOST>` / `<MACBOOK_TAILNET_HOST>` placeholders. The
  two earlier commits that carried the name remain in history; this removes it from the tree going forward.

## [2026-10-25] — Old dashboard servers retired

### Removed
- **`watch.py`** — the `:8765` (AI Briefing) and `:8787` (Open Brain review) port probes; both servers are
  retired and the pages are served from the dashboard hub root, which is probed via `:8800` and the Studio
  `catalog.json`.

### Changed
- **`watch.py`** — the Studio screener probe is `https://<STUDIO_TAILNET_HOST>:8444/index.html`
  (tailscale serve in front of the Ruby server).
- **`morning_page.py`** — AI Briefing and Open Brain review footer links point at the hub.

## [2026-10-25] — Mission Control watches the dashboard hub

### Added
- **`watch.py`** — `dashboards-sync` launchd job in `SCRIPT_JOBS_STATIC` (evidence
  `~/Library/Logs/dashboard-hub/sync.log`, `ok_line` `pushed=True`, 1 h), plus two server probes:
  local port 8800 (hub root on this Mac) and `https://<STUDIO_TAILNET_HOST>/catalog.json`
  (remote, `max_age_h` 1 — the Studio index job rebuilds it every 15 min). Nothing reported a dead hub
  before this.
- **`fleet_watchdog.py`** — `dashboards-sync` mirrored in `ROUTINES` (`*/10 * * * *`, 30 min grace,
  `sync.log` mtime) so the out-of-band watchdog sees it too.
- **`morning_page.py`** — "Dashboard Hub" footer link.

### Changed
- The Studio screener probe uses the tailnet name instead of `.local`, so it also resolves away from the
  home LAN. Not mirrored in `TIMELINE_LAUNCHD`: a 10-minute job has no place on a daily-fires timeline.

## [2026-10-25] — Morning Page links work over the dashboard hub

### Changed
- **`morning_page.py`** — the Mission Control, Claude Token Command Center and Token Burn links
  (footer, and every Needs-a-look `#anchor` link) are relative hub paths
  (`../mission-control/mission-control.html`, `../command-center/claude-token-dashboard.html`,
  `../token-burn/token-burn-dashboard.html`) instead of absolute `file:///Users/edmatibag/...` URLs.
  The dashboard-hub (2026-10-25) serves every page under its own slug directory as siblings, so the
  links resolve on the hub (`https://<STUDIO_TAILNET_HOST>/`), on the MacBook
  origin, and from the staged root on disk. A `file://` href did nothing from a phone or an agent
  reading the page over HTTPS. `watch.py` already had no `file://` links.

### Added
- **`morning_page.py`** — a page-level staleness banner. The browser compares the render stamp
  embedded in the page with its own clock and, past 26 hours (`STALE_AFTER`), shows a red banner
  with the render time and age ("27 hours", "5 days") and the rebuild command. It re-checks when the
  tab regains focus. Motivation: the render had been failing since 2026-10-24 and nothing on the page
  said so; the existing banner only covers a stale `ops-status.json`, not a stale page.

### Fixed
- **`morning_page.py`** — the plan-limits tile no longer crashes the render when the Command
  Center reports a limit as the string `n/a` (its 2026-10-24 export did, for the Fable weekly bar;
  `morning-page.html` had not been rebuilt since 2026-10-20). Gauges coerce the value to 0 and
  print `n/a`.

### Documentation
- **`README.md`** — how to open the page (through the hub, not from this folder), the new link
  behaviour, and the two limitations above.

## [2026-10-24] — Missed and partial earnings-put launchd runs

### Added
- **`watch.py`** — the three earnings-put launchd jobs carry their launchd `cron` and a `grace_h`
  (daily scan 1.5 h, weekly scan 2 h, weekly report 1 h). When the latest slot plus grace has passed
  and no heartbeat of any status exists since that slot, the job reads `missed` (Mac off or launchd
  job unloaded). Before, age alone kept the previous Friday's ok heartbeat green until about Saturday
  noon, so the Friday 20:00 sweep saw nothing. Found after the 2026-10-23 weekly-scan preflight failure.
- **`watch.py`** — a `partial` heartbeat (the screener's suspected Yahoo outage: empty screen,
  nothing written) now reads `partial` instead of OK.

### Changed
- **`watch.py`** — `BAD_JOB` adds `missed` and `partial`, so both set ESCALATE-CANDIDATE like
  `failed` (Ed, 2026-10-24). They stay alert-only: no component restarts launchd jobs.
- **`AGENTS.md`**, **`README.md`**, **`llms.txt`** — document the slot rule and the one exception to
  "heartbeat absence is neutral".


## [2026-10-10] — Compact digest queue

### Changed
- **`watch.py`** — the Digest queue section is a compact list instead of a five-column table. Each
  item shows a severity pill, a one-line headline (first sentence, capped at 90 characters, with the
  "source YYYY-MM-DD:" prefix removed), one meta line (category · source · filed date), and its age.
  The full text sits behind a collapsed "Details" toggle as a bullet list, one sentence per bullet;
  an all-caps lead-in such as "WHY IT MATTERS:" is bolded. Items sort newest first (severity breaks ties).
  Age turns amber at day 12 and red at day 14.
- **`watch.py`** — "Needs attention" digest-aging lines use the same headline instead of a raw
  140-character cut.

## [2026-10-10] — Public repo attributes to the GitHub handle

### Changed
- **`watch.py`** — the dashboard's `<title>` reads "Mission Control — edmatibag9Dev" instead of the
  owner's full name (repo standard §8: public repos attribute to the GitHub handle). Takes effect on
  the next dashboard rebuild.
- **`OPS-RUNBOOK.md`** — the Slack workspace name is now `<SLACK_WORKSPACE>`; the real name lives in
  the gitignored `CONFIG.local.md`.
- **`AGENTS.md`** — file map lists `CONFIG.local.md`.
- **`OPS-RUNBOOK.md`** — the #ops-control channel ID and the owner's Slack member ID are now
  `<SLACK_CHANNEL_ID>` / `<SLACK_USER_ID>` (real values in `CONFIG.local.md`). Flagged by the new
  repo-check Slack-ID check. The runtime reads its IDs from `~/.config/claude-alerts/`, not this doc.
## [2026-10-10] — Maintenance review label

### Changed
- **`morning_page.py`** — the `skills-inventory-review` timeline label reads "Maintenance review". The routine is now titled Monthly Maintenance Review and also sweeps repos and Claude release notes; its task ID, and so the heartbeat key, is unchanged.

## [2026-10-09] — Conform to repo standard 2026-10-09

### Changed
- **`AGENTS.md`** — added the `Standard: REPO-STANDARD 2026-10-09` stamp on line 2; renamed
  "How it works (pipeline — native Mac runtime)" to `## How it works` (the runtime note moved into
  the section body); added a staging gate and a final `repo-check.py` gate; replaced the pasted
  "What to Stage — Never Commit Blindly" block (a verbatim copy of `CONTRIBUTING.md`) with a link.
- **`README.md`** — split "Overview / Purpose" into `## Project Overview` (new, derived from the
  file map) and `## Purpose`; renamed "Files" to `## File Descriptions`; split "Known Limitations /
  Workarounds" into `## Known Limitations` and `## Workarounds`; folded "Update / Refresh
  Instructions" into How to Use as `### Update / refresh`; moved the "STALLED verdict" subsection,
  which sat after the `Last updated` line, under Features; `Last updated` set to 2026-10-09.
- **`.gitignore`** — added `.env`, `.env.*`, `!.env.example`, `.venv/`, `node_modules/` and
  `*.bak*` (the last also hides the untracked `watch.py.bak-*` backup).

## [2026-09-30] — Run-record reclassification, shadow week

### Added
- **`watch.py`**: shadow-mode reclassification of stalled routines from the scheduler's run records
  (Ed approved the shadow week 2026-09-30; spec: AI-orchestration-layer SPEC-self-healing-loop.md,
  Phase 4b amendment). A routine that fired and wrote no heartbeat for 20 minutes is printed on
  `RUN-RECORD-CANDIDATES:`; the runner agent snapshots `list_task_runs` into
  `runs/task-runs-snapshot.json` and reruns watch.py. A matched record produces a proposal: `failed`
  + transient error → FAILED/transient-api, credentials errors → never restartable, `running` →
  parked, `succeeded` → unreported. Guards 8 (poller state < 15 min old = network up) and 9 (died
  within 2 minutes, or on the empty `RERUN_SAFE` list) decide `restart_eligible`.
- **`SHADOW = True`**: proposals are printed as `[SHADOW]` lines and stored in `tasks[].shadow`, and
  appended to the STALLED detail — the routine's `status` never changes, so the fleet-sentinel's
  restart rule cannot act on them. First live proposal: rockwell-daily-capture's 9/29 run, ENOTFOUND
  after 12 minutes → transient-api, blocked by guard 9 (partial work).

## [2026-09-30] — Page accuracy fixes and three uncovered launchd jobs

### Fixed
- **`watch.py`**: the STALLED detail no longer asserts "Suspect an unanswered approval prompt".
  On 2026-09-29 both stalled routines (action-item-triage, rockwell-daily-capture) had died on an
  API 500 and a DNS failure; the scheduler's run records said "failed". The detail now names both
  possible causes and points at the task's run history.
- **`watch.py`**: the stale banner told the reader to run `python3 ops/watch.py`; the script lives
  at the repo root.
- **`watch.py`**: rockwell-daily-capture (new "Rockwell" card), fleet-sentinel and
  skills-inventory-review (now "Ops & System") no longer fall into "Other".
- **`watch.py`**: retired and one-time tasks no longer appear inside group cards, so the Earnings
  Puts card reads 1/1 instead of 1/5. They stay listed in the collapsed "One-time & retired"
  section. A disabled task that is not marked retired stays in its card and is counted separately
  ("· 1 disabled").

### Added
- **`watch.py`**: `retired` status — a disabled task whose description opens `[RETIRED ...]` is no
  longer flagged "verify this is intentional" every day (four earnings-put tasks).
- **`watch.py`**: coverage for three launchd jobs that had none — `openbrain.wiki-compile`
  (last log line must match `compile OK`), `slack-ops-poller` (state-file freshness, 6h), and
  `openbrain.codex-session-capture` (worker freshness plus a stuck-delivery check). New `degraded`
  job status (amber, Lane 2) for the last: on first run it found 3 captures that have failed
  delivery ~6,000 times since 2026-09-06 while the worker looked healthy.
- **`morning_page.py`**: understands `retired` and `degraded`; the wiki compile joins the timeline.

### Security
- **`samples/skill-footer-backups-2026-08-30/evening-digest.SKILL.md.pre-2026-08-30`**: the owner's
  email address replaced with `<OWNER-EMAIL>` (flagged by the 2026-09-02 public-repo PII scope
  review). Removed at HEAD only — earlier commits still contain it.

## [2026-09-13] — Missed first runs; taxes routine grouped

### Fixed
- **`watch.py`**: a recurring task that has never run can now be MISSED. Before, `lastRunAt: null`
  always read "new" — so a routine whose first fire never happened stayed "Not yet run"
  indefinitely, and a monthly one read "ok" once that fire left the 9-day lookback. A never-run task
  is now checked back up to 62 days; a fire after the task's creation that has passed jitter + grace
  with no run is MISSED. Creation time is the task directory's macOS birth time
  (`list_scheduled_tasks` exposes none); a fire before creation never counts. With no birth time
  the task stays "new"/"pending" as before.

### Changed
- **`watch.py`**: `taxes-2026-monthly-receipt-capture` (monthly, day 7, 9:00 AM) joins the
  "Personal" group instead of landing in "Other". Its SKILL.md gained a heartbeat footer the same
  day, so it can self-report failed/partial and becomes eligible for the STALLED verdict after its
  first reported run.

## [2026-09-10] — Earnings put screener v2.0 coverage

### Changed
- **`watch.py`**: script jobs may carry a `heartbeat` task name; the freshest of heartbeat row and
  evidence-file mtime is the activity time, and a `failed` heartbeat marks the job failed. Used for
  the three earnings-put launchd jobs (`earnings-put-weekly-scan` Fri 12:00, `earnings-put-daily-scan`
  weekdays 06:45, `earnings-put-weekly-report` Fri 14:00), which self-report on every exit path —
  including the season-off SKIP — and share one log file, so mtime alone could not tell them apart.
  The stale "Sunday 6:00 PM (py)" entry is gone. "Earnings Puts" group now leads with the one live
  Claude task, `earnings-put-trade-capture`, and lists the four retired tasks (all disabled). Server
  probe targets `index.html` (the screener's one page; `latest.html` redirects there).
- **`fleet_watchdog.py`**: `ROUTINES` swaps the retired `earnings-put-am-recheck` and
  `earnings-put-pxo-capture` for `earnings-put-daily-scan`, `earnings-put-weekly-report` and
  `earnings-put-trade-capture`; the weekly scan keeps its id but is now the launchd job (heartbeat +
  weak log mtime). Without this the watchdog would have flagged the two retired tasks stale within a day.
- **`morning_page.py`**: timeline cells for the three launchd jobs; retired task names marked; screener
  link → `index.html`.

## [2026-09-06] — Morning Page

### Added
- **`morning_page.py`** — a read-only, stdlib-only renderer that writes one file, `morning-page.html`:
  a one-screen morning summary over Mission Control, the Claude Token Command Center, and the Token
  Burn Dashboard. Sections: verdict line, six computed summary bullets, today's-fires timeline (every
  routine and launchd job firing today with ran / due / missed / upcoming state and a NOW marker),
  Needs a look (Broken / Degraded / Heads-up items linking to the routine's anchor on Mission Control),
  Alerts to review (open Lane-2 digest items + Slack alert-channel links), Fleet tile, Claude plan
  gauges (amber ≥50%, red ≥80%), token burn by vendor with a 7-day stacked chart and a 7-day
  API-equivalent cost column, and an Open-the-source footer. No model in the loop: the bullets are
  computed from the numbers, so the page renders with the Claude app closed.
- Anchor ids on Mission Control: every routine row (`id="<taskId>"`) and the attention, jobs,
  servers, and digest sections — targets for the Morning Page's links.
- `samples/sample.morning-page.local.json` — shape of the gitignored Slack workspace/channel-id
  config the Morning Page reads for its channel links.
- Runner hooks (runtime SKILL.md masters, Lane-3 change approved by Ed 2026-09-06): `ops-watcher`
  step 3 and `fleet-sentinel` sweep hours run `python3 morning_page.py` right after `watch.py`.

### Constraint (Ed, 2026-09-06)
- Every routine keeps producing its own HTML, alerts, and summaries untouched. The Morning Page only
  reads: `ops-status.json`, the task snapshot, `heartbeat.jsonl`, the digest queue, `daily-burn.json`,
  `sessions.json`, `chatgpt-export-meta.json`, and the `USAGE_SUMMARY` block in the Command Center.

### Known gaps
- OpenAI cost shows `n/a`: `sessions.json` carries no Codex or ChatGPT cost rows (pricing there is
  Anthropic-only). Adding those belongs to the Token Burn Dashboard repo, not here.
- Slack per-channel alert counts are Phase 2 — the ops bot is only in #ops-control today. Rows show
  the channel link and "not read yet".

## [2026-09-04]

### Added
- **STALLED verdict in `watch.py`** — a routine whose `lastRunAt` shows a fire but with no heartbeat for that fire after 2 h (`STALL_GRACE`) is marked `stalled` (red badge, sorted with missed/failed). Motivated by 2026-09-02: longboard, mastermind, and rockwell hung on a uv + macOS TCC prompt and scored "ok" because `lastRunAt` was set. Guarded on prior heartbeat history so footer-less routines cannot false-alarm.
- `saltwater-multiday-refresh` added to the "Personal" routine group.

## [2026-08-31c] — Stale-snapshot guard, found by the first 20:00 sweep

The sentinel's first evening sweep ran `watch.py` against the 08:05 snapshot and got 8 false
MISSED verdicts; guard 2 (skip-if-landed) correctly blocked all 8 restarts, and the sentinel
diagnosed the cause itself and escalated. No routine was actually missed.

### Fixed
- **`watch.py` refuses a snapshot older than 3h** with an explicit refresh instruction —
  false verdicts become a loud error instead. Runners must refresh
  `runs/scheduled-tasks-snapshot.json` immediately before invoking the engine.
- **fleet-sentinel Step 3** (runtime SKILL + ORCH backup) now refreshes the snapshot via
  `list_scheduled_tasks` before running `watch.py` — same as ops-watcher Step 1.
- Regenerated tonight's poisoned artifacts from a fresh snapshot: `ops-status.json`,
  `mission-control.html`, and the dated `history/ops-status-2026-08-31.json` now carry the
  true verdicts (15 OK, 0 missed).
- OPS-RUNBOOK §3.5 documents the false-MISSED-wave signature; §3.4 records the verified
  chrome-scrape fix path (6:10 PM run succeeded with Chrome + extension open).

## [2026-08-31b] — OPS-RUNBOOK.md

### Added
- **`OPS-RUNBOOK.md`** — the operator document for the whole loop, written the day it went
  live: system diagram, the five #ops-control commands with expected latencies and the guard
  refusals, incident playbooks per failure class (auth outage → remote desktop; scrape
  failure → Chrome + extension; dead launchd job → `kick`), and a rebuild appendix capturing
  every pitfall hit during the live build (scope reinstall, private-channel scopes + invite,
  smart-quoted tokens, TCC bash-wrapper requirement, permission prestaging).
- README file table row pointing to it; AI-orchestration-layer README cross-links it.

## [2026-08-31] — Phase 4b: Slack remote control (#ops-control)

Approved by Ed 2026-08-31 after the 8/19–8/30 outage, in which he was out of office with no
way to trigger anything on this Mac. Contract: AI-orchestration-layer
`SPEC-self-healing-loop.md` Phase 4b.

### Added
- **`slack_ops_poller.py`** + `com.edmatibag.slack-ops-poller.plist` — 3-minute launchd poller
  (no Claude dependency) reading #ops-control for commands from Ed's user ID only. Strict
  closed grammar: `status`/`help` answered directly, `kick` runs `launchctl kickstart` on
  whitelisted `com.ed.*`/`com.edmatibag.*` labels, `rerun`/`ack` are queued to
  `ORCH/runs/ops-commands.jsonl` for the hourly `fleet-sentinel` scheduled task. No free-text
  execution path by design. Not armed until `ops-bot_token` + `ops-user_id` secrets exist.

### Changed
- **`fleet_watchdog.py` alert channel:** `ops-control` when its webhook secret exists,
  fallback `ai-briefing` — the flip can never silence the watchdog.
- **`SCHEDULE.md`** documents the ops-watcher/fleet-sentinel split: the watcher surfaces,
  the sentinel repairs (Class-1, capped, dedupe-guarded); neither does the other's job.

## [2026-08-30c] — Recovery detection, found by the actual recovery

Ed re-authenticated at 11:39 and `action-item-triage` ran successfully at 12:17 — the first
`Confirmed task run for:` in the log since 2026-08-19 04:10. Watching the watchdog handle that
exposed three defects, all now fixed.

### Fixed
- **The recovery line was counted as a failure.** `[oauth] clearing latched session_stale_relogin
  failures` contains the failure string, so `RE_STALE` matched the fix itself. Recovery and
  not-a-failure patterns are now tested before `RE_STALE`.
- **Recovery took ~20h to register.** Failure counts are windowed over 24h, so after a genuine fix
  the window still held the pre-fix failures and the verdict stayed `AUTH_BLOCKED`. A recovery
  marker newer than the newest failure is now decisive and overrides the counts.
- **The post-recovery message read as a second incident.** With auth fixed, 12 routines still
  carried fires missed *during* the outage, and the generic stale message announced them as
  "12 routines stale — no auth failure found". Fires due before the auth-recovery moment are now
  classified `backlog`: they never alert and clear when the routine next runs.

### Changed
- Recovery is detected **only** from `[CCDScheduledTasks] Confirmed task run for:`. `clearing
  latched ...` was tried first and rejected on evidence: the app clears the latch periodically and
  re-latches on the next failure, so it was the newest event for windows of up to **8.5 hours during
  the outage** (2026-08-26 19:38:33 → next failure 511 min later). Using it would have fired a false
  all-clear mid-outage. `Confirmed task run for:` appeared **zero** times across the 11 days.
- Recovery message now reports the **original** cause (`opened_verdict`, preserved at incident open
  rather than overwritten), lists only heartbeats *after* the recovery moment as "confirmed running",
  and states the backlog explicitly as expected rather than as a fault.

### Verified
- All six windows where a `clearing latched` line was newest still return `AUTH_BLOCKED`.
- The 2026-08-19 replay gate and the pre-incident control are unchanged.

## [2026-08-30b] — Heartbeat footers for the two routines that had none

### Added
- `rockwell-daily-capture` and `evening-digest` SKILL.md files gained attention-layer footers with
  heartbeat emission. These were the only two of 15 routines emitting no heartbeat at all, so during
  the 2026-08-19 outage their liveness could only be inferred from file mtimes — and for
  `evening-digest` that proxy is the weakest in the fleet, since other routines append to the same
  `digest.jsonl` and can make it look fresh while the job has not run in weeks.
- `evening-digest`'s footer is **adapted, not boilerplate**, for two hazards specific to it:
  (a) it owns the queue it files into, and duty 5 rewrites `digest.jsonl` atomically from a copy read
  at duty 1 — so a Lane-2 row appended before that rewrite is destroyed by its own move; the footer
  requires appending only afterward. (b) duties 1 and 4 both say "stop", which would have skipped the
  heartbeat on an empty queue or a failed delivery; the footer explicitly overrides both, since an
  empty queue is a healthy run and must still heartbeat `ok` or a quiet day is indistinguishable from
  a dead routine.

### Changed
- `fleet_watchdog.py` ROUTINES now lists `HB` first for both tasks, with the mtime proxies **retained
  as fallback** — neither can emit a heartbeat until it runs again, which is blocked on the auth fix,
  and `assess()` takes the freshest source so the proxy carries them until the first real heartbeat
  lands. Dropping the proxies now would blind the watchdog during the exact outage it was built for.

### Fixed
- Both footers specify the **colon form** of the UTC offset, generated with
  `/usr/bin/python3 -c "...astimezone().replace(microsecond=0).isoformat()"`. BSD `date '+%z'` emits
  `-0700` and macOS has no `%:z`; that is the source of the format drift that made 72 of 223 existing
  heartbeat rows unparseable by strict `fromisoformat`. New writes will be canonical.

## [2026-08-30] — Fleet watchdog: out-of-band monitoring after the 11-day auth outage

### Context
On 2026-08-19 07:08:16 the Claude Desktop OAuth session went stale (`session_stale_relogin`,
"sessionKey is valid but too old for the requested scope expansion"). Every unattended session
failed to start and all 15 scheduled routines died for 11 days with zero alerts. The app latched
the failure and never retried. 95 dispatches, 92 stale-clears, 0 successful scheduled sessions.

### Added
- `fleet_watchdog.py` — out-of-band liveness monitor on launchd (`com.edmatibag.fleet-watchdog`,
  hourly). No Claude session, no Claude auth, no MCP calls. Three independent detection layers
  (per-routine staleness from work artifacts, fleet-wide heartbeat silence, and a Claude-log grep
  that names the auth cause). Awake-tick ledger suppresses false alarms while the Mac is off;
  cold-start guard prevents alerting before any awake history exists. Dedup keyed on
  `(kind, auth_verdict, stale_set)` — measured at 7 sends across 271 ticks on the real outage
  window, vs 264 hourly repeats.
- `WATCHDOG.md` — rationale, detection design, TCC constraint, operate/test instructions, and the
  replay acceptance gate.
- Reciprocal check in `ops-watcher` SKILL.md step 2: flags if the watchdog's `last-ok` stamp is
  older than 3h, so launchd watches Claude *and* Claude watches launchd.

### Fixed
- **`watch.py` `parse_iso` crashed under `/usr/bin/python3` (3.9.6)** on 72 of 223 real
  `heartbeat.jsonl` rows (`-0700`-style offsets; 3.9's `fromisoformat` is strict). It survived only
  because the interactive PATH resolves to a newer python — any launchd invocation would have died
  on the first such row. Now tolerant and non-raising.

### Documented
- **`lastRunAt` is not a liveness signal** (AGENTS.md). It is stamped by the stale-dispatch timeout,
  so a dead fleet reports recent timestamps and `enabled: true`.
- **TCC:** the plist must invoke `/bin/bash`, not `/usr/bin/python3` directly — Full Disk Access
  attaches to the responsible process, and python invoked directly cannot read `~/Documents` or
  `~/Library/Logs/Claude`. Verified with a launchd probe.

### Known gaps (recorded, not hidden)
- `rockwell-daily-capture` and `evening-digest` emit no heartbeat footer; both fall back to
  file-mtime proxies until their SKILL.md files gain one.
- A Mac powered off for days is covered by neither layer; a Mac Studio–side LAN check would.

## [2026-07-28] — Initial release: extracted from AI-orchestration-layer

### Added
- `watch.py` — the V2 engine, extracted from AI-orchestration-layer `ops/watch.py` (built 7/27–7/28
  as the BUILD-PLAN Phase 4 attention-layer pilot there): deterministic routine health (cron
  prev-fire vs lastRunAt in local time, jitter + 45-min grace), heartbeat override (failed/partial
  self-reports beat start-time OK), not-yet-run/on-demand handling, launchd script-job checks
  (tokenburn pair keyed to the `last-success` stamp; evidence-file freshness for the rest), local
  port probes + remote Mac Studio HTTP probe with Last-Modified freshness, 8 purpose-group dashboard
  cards, >26h staleness banner, and dated `runs/history/` archives.
- Standard file set per REPO-STANDARD.md: AGENTS.md (data contract + invariants + verification
  gates), README, llms.txt, SCHEDULE.md, CONTRIBUTING.md (canonical copy), samples/ of all
  gitignored runtime shapes.
- Boundary kept clean on extraction: `digest.jsonl` (the Lane-2 queue) stays owned by
  AI-orchestration-layer's ESCALATION-POLICY.md — this repo reads it cross-repo; watcher-owned data
  (snapshot, heartbeats, ops-status, history) moved here. All 13 routine footers and the ops-watcher
  task prompt repointed the same day.

### Provenance
- Prior history of the engine (pilot, heartbeat channel, registry consolidation, V2 build) lives in
  AI-orchestration-layer's CHANGELOG entries 2026-07-27 through 2026-07-28b.

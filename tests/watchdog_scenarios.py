"""Synthetic logs, heartbeats and an hourly replay driver for fleet_watchdog.py.

Ed's real Claude log and heartbeat file are not in the repo, so each scenario rebuilds the
documented pattern of an incident. All fleet times are Mac-local (UTC-7, no DST).
"""
import functools
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

MAC = timezone(timedelta(hours=-7))
PT_WINTER = timezone(timedelta(hours=-8))
STALE = "[error] oauth authorize: short-circuiting fresh /authorize on latched session_stale_relogin"
FIRST = "[error] oauth authorize rejected with session_stale_relogin; sessionKey is valid but too old"
CLEARING = "[info] clearing latched session_stale_relogin failures"
CONFIRM = "[info] [CCDScheduledTasks] Confirmed task run for: %s"
CANNOT = "[error] Cannot start session local_x: Sign in again to continue"
CLEARED = "[warn] [CCDScheduledTasks] Cleared stale pending dispatch for: %s"

# Claude tasks on the fleet's clock: (task, cron, minutes until it reports)
CLAUDE = [
    ("fleet-sentinel", "12 6-21 * * *", 5), ("substack-inbox-watcher", "0 4 * * *", 2),
    ("daily-ai-morning-briefing", "45 7 * * *", 14), ("ops-watcher", "0 8 * * *", 6),
    ("weekly-brain-review", "0 8 * * 0", 10), ("saltwater-multiday-refresh", "15 8 * * 0", 9),
    ("weekly-saltwater-fishing-report", "0 9 * * 5", 15), ("action-item-triage", "15 12 * * *", 8),
    ("earnings-put-trade-capture", "0 14 * * 1-5", 5), ("longboard-daily-capture", "0 18 * * *", 9),
    ("claude-token-dashboard-update", "10 18 * * *", 5), ("mastermind-daily-capture", "30 18 * * 1-5", 6),
    ("rockwell-daily-capture", "45 18 * * *", 5), ("evening-digest", "5 19 * * *", 6),
    ("token-dashboard-sentinel", "20 20 * * *", 2),
]
LAUNCHD = [("earnings-put-daily-scan", "45 6 * * 1-5", 2), ("earnings-put-weekly-scan", "0 12 * * 5", 9),
           ("earnings-put-weekly-report", "0 14 * * 5", 3)]


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=MAC)


def fires(W, jobs, start, end):
    """(time, task, minutes) for every slot in [start, end), in time order."""
    out, t = [], start
    while t < end:
        for task, cron, dur in jobs:
            if W.cron_matches(cron, t):
                out.append((t, task, dur))
        t += timedelta(minutes=1)
    return out


class Scenario:
    def __init__(self, W, start, end, dead=(), skip=lambda task, t: False):
        """dead: list of (from, to) when no Claude session starts. skip: one task's own failures."""
        self.start, self.end, self.log, self.hb = start, end, [], []
        self.dead = dead
        for t, task, dur in fires(W, CLAUDE, start, end):
            if any(a <= t < b for a, b in dead) or skip(task, t):
                continue
            self.log.append((t + timedelta(seconds=20), CONFIRM % task))
            self.hb.append((t + timedelta(minutes=dur), task))
        for t, task, dur in fires(W, LAUNCHD, start, end):
            self.hb.append((t + timedelta(minutes=dur), task))

    def line(self, t, text):
        self.log.append((t, text))


def replay(W, sc, tick_from, tick_to, watchdog_tz=MAC, minute=32, awake=lambda t: True, state=None):
    """Run the real main() once an hour. Returns [(tick, first line, full text)] of what it would send."""
    sent, tick = [], [None]
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "log").mkdir()
        (d / "log" / "main.log").write_text("".join(
            "%s %s\n" % (t.strftime("%Y-%m-%d %H:%M:%S"), x) for t, x in sorted(sc.log)))
        (d / "hb.jsonl").write_text("".join(
            json.dumps({"task": k, "ts": t.isoformat(), "status": "ok"}) + "\n" for t, k in sorted(sc.hb)))

        if state is not None:
            (d / "state.json").write_text(json.dumps(state))

        def mtime(path):
            """Shared evidence files, as of the current tick."""
            name = str(path)
            who = {"sync.log": None, "ops-status.json": {"ops-watcher", "fleet-sentinel"},
                   "scan.log": {x[0] for x in LAUNCHD},
                   "digest.jsonl": {"evening-digest", "ops-watcher"}}
            for key, tasks in who.items():
                if key in name:
                    if tasks is None:
                        return tick[0] - timedelta(minutes=4)
                    seen = [t for t, k in sc.hb if k in tasks and t <= tick[0]]
                    return max(seen).astimezone(W.LOCAL_TZ) if seen else None
            return None

        def send(msg, dry, logf):
            sent.append((tick[0].astimezone(MAC), msg.split("\n")[0], msg))
            return True, "alert-sent"

        # cron_matches is pure and called for the same minutes every tick; memoizing only saves time
        cron = functools.lru_cache(maxsize=None)(W.cron_matches)
        with mock.patch.multiple(W, cron_matches=cron, LOCAL_TZ=watchdog_tz, mtime_of=mtime, send_slack=send,
                                 claude_running=lambda: True, LOGDIR=d, LAST_OK=d / "last-ok",
                                 DELIVERY_FAILING=d / "failing"), \
                open(os.devnull, "w") as quiet, mock.patch("sys.stdout", quiet):
            t = tick_from.replace(minute=minute)
            while t < tick_to:
                if awake(t):
                    tick[0] = t.astimezone(watchdog_tz)
                    with mock.patch.object(sys, "argv", [
                            "fleet_watchdog.py", "--now", tick[0].isoformat(), "--state", str(d / "state.json"),
                            "--heartbeat", str(d / "hb.jsonl"), "--logdir", str(d / "log")]):
                        W.main()
                t += timedelta(hours=1)
    return sent


# Blocked -> Recovered alert ticks actually posted in Slack, Dec 23-30 2026 (Mac-local hour of each tick).
DEC_WARN_WINDOWS = [
    ("2026-12-23 19:20", "2026-12-23 20:12"), ("2026-12-23 21:20", "2026-12-24 07:12"),
    ("2026-12-24 09:20", "2026-12-24 14:12"), ("2026-12-24 16:20", "2026-12-24 21:12"),
    ("2026-12-25 06:20", "2026-12-25 07:12"), ("2026-12-25 09:20", "2026-12-25 14:12"),
    ("2026-12-25 16:20", "2026-12-25 19:12"), ("2026-12-25 21:20", "2026-12-26 08:12"),
    ("2026-12-27 08:20", "2026-12-27 12:12"), ("2026-12-27 13:20", "2026-12-27 19:12"),
    ("2026-12-27 20:20", "2026-12-28 07:12"), ("2026-12-28 08:20", "2026-12-28 13:12"),
    ("2026-12-28 14:20", "2026-12-28 15:12"), ("2026-12-28 16:20", "2026-12-28 21:12"),
    ("2026-12-29 04:20", "2026-12-29 15:12"), ("2026-12-29 16:20", "2026-12-29 20:15"),
    ("2026-12-29 23:20", "2026-12-30 04:00"), ("2026-12-30 06:20", "2026-12-30 08:30"),
]


def december(W):
    """Every routine runs on time; the sign-in warning keeps landing after good starts."""
    sc = Scenario(W, at("2026-12-10 00:00"), at("2026-12-30 08:30"))
    starts = [t for t, x in sc.log]
    for a, b in DEC_WARN_WINDOWS:
        a, b = at(a), at(b)
        sc.line(a, STALE)
        for t in starts:
            if a <= t < b:
                sc.line(t + timedelta(seconds=30), STALE)
    return sc


def august(W, fixed="2026-08-30 12:17"):
    """2026-08-19 07:08:16 to 2026-08-30 12:17:21: every start fails, dispatch dropped 13 min later.

    `fixed` shortens the outage so the unit tests stay quick."""
    a, b = at("2026-08-19 07:08"), at(fixed)
    sc = Scenario(W, at("2026-08-05 00:00"), b + timedelta(hours=12), dead=[(a, b)])
    sc.line(a + timedelta(seconds=16), FIRST)
    for t, task, _ in fires(W, CLAUDE, a, b):
        sc.line(t + timedelta(seconds=5), STALE)
        sc.line(t + timedelta(seconds=6), CANNOT)
        sc.line(t + timedelta(minutes=13), CLEARED % task)
    t = a + timedelta(hours=9)
    while t < b:                       # the app clears the latch now and then; proves nothing
        sc.line(t, CLEARING)
        t += timedelta(hours=26)
    sc.line(b + timedelta(seconds=21), CONFIRM % "action-item-triage")
    return sc


def december_6(W):
    """2026-12-06, a real outage: last report 1:17 PM, warnings only, zero failed starts logged."""
    a, b = at("2026-12-06 14:00"), at("2026-12-07 07:45")
    sc = Scenario(W, at("2026-11-20 00:00"), at("2026-12-08 00:00"), dead=[(a, b)])
    sc.line(at("2026-12-06 14:00"), FIRST)
    t = at("2026-12-06 14:30")
    while t < b:
        sc.line(t, STALE)
        t += timedelta(hours=1)
    return sc

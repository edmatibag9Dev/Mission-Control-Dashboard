#!/usr/bin/env python3
"""One short Mission Control message a day in #ops-control: routines, script jobs, servers, OpenRouter credit.

WHY  Ed cannot open the dashboard daily (2026-12-30), and his job monitor reads Slack only.
     This is the one deliberate exception to "healthy days are silent": a message every
     morning means NO message is itself a warning sign.

WHO  slack_ops_poller.py calls maybe_post() on each 3-minute tick. The poller runs under
     launchd with no Claude dependency, so this still speaks up when Claude, and with it
     ops-watcher, is dead. Do not move it into watch.py or the ops-watcher prompt: both die
     in the outage this has to report.

WHAT Reads runs/ops-status.json (written by watch.py; statuses are shown as computed, never
     re-judged). Data older than MAX_AGE is never shown as health: the message then says the
     data is old and gives no counts.

ONCE A DAY  runs/daily-summary-state.json is written BEFORE the send. If Slack's answer is
     lost, the day counts as sent: a missing message is safer than one every 3 minutes.
     A send that plainly failed is retried every 15 minutes, 4 times at most.

TRY IT  python3 daily_summary.py     prints the message; sends nothing, writes nothing.
Stdlib only, Python 3.9.
"""
import json
import re
import subprocess
from datetime import datetime, time, timedelta
from pathlib import Path

from openrouter_usage import usd

ROOT = Path(__file__).resolve().parent
STATUS_PATH = ROOT / "runs/ops-status.json"
STATE_PATH = ROOT / "runs/daily-summary-state.json"
SLACK_ALERT = Path.home() / ".claude/lib/slack_alert.py"
CHANNEL = "ops-control"

NOT_BEFORE = time(8, 15)             # ops-watcher fires ~8:04 AM and refreshes the file by ~8:08
FIRST_DAY_CUTOFF = time(9, 15)       # installed later in the day: start tomorrow, not with an "old data" alarm
WAIT_FOR_DATA = timedelta(minutes=30)  # then say the data is old; still ahead of a 9:12 AM reader
TICK_GAP = timedelta(minutes=5)      # a longer gap between ticks = the Mac slept; start the wait again
MAX_AGE = timedelta(hours=2)
RETRY_EVERY = timedelta(minutes=15)   # after a send that failed (Mac offline)
MAX_TRIES = 4
MAX_LINES = 10
MAX_DETAIL = 140
TAG = "*[mission-control] Daily summary*"

# (section in ops-status.json, id field, label, healthy statuses, amber statuses)
# Anything not named here, new statuses included, is listed as broken.
SECTIONS = [
    ("tasks", "taskId", "Routines", ("ok", "pending", "new", "manual", "done", "retired", "scheduled"),
     ("partial", "off", "note")),
    ("script_jobs", "id", "Script jobs", ("ok", "pending"), ("degraded",)),
    ("servers", "id", "Servers", ("up",), ("unreachable",)),
]
NOT_COUNTED = ("manual", "done", "retired", "off", "scheduled")   # not expected to run


def clock(dt):
    return dt.strftime("%a %b %-d, %-I:%M %p")


def clean(text):
    text = " ".join(str(text or "").split())
    if len(text) > MAX_DETAIL:
        text = text[:MAX_DETAIL].rsplit(" ", 1)[0] + "…"
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def load_status(path, now):
    """(data, generated_at, reason). data is None when the file cannot be trusted as current."""
    try:
        data = json.loads(Path(path).read_text())
        stamp = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(data["generated_at"]).replace("Z", "+00:00"))
        made = datetime.fromisoformat(stamp).astimezone(now.tzinfo)
        for key, ident, *_ in SECTIONS:
            if not data[key]:
                raise ValueError("no %s in the file" % key)
            for row in data[key]:
                row[ident], row["status"]
    except FileNotFoundError:
        return None, None, "the status file is missing"
    except Exception as e:
        return None, None, "the status file is unreadable (%s)" % type(e).__name__
    if now - made > MAX_AGE:
        hours = (now - made).total_seconds() / 3600
        return None, made, "last updated %s, %s ago" % (
            clock(made), "%.0f days" % (hours / 24) if hours >= 48 else "%.0f h" % hours)
    return data, made, None


def render(data, made, reason, now):
    if data is None:
        return "\n".join([
            "%s — %s: *DATA IS OLD, health unknown*" % (TAG, now.strftime("%a %b %-d")),
            "The dashboard has no current data: %s." % reason,
            "The morning check (`ops-watcher`) did not finish. Check that Claude Desktop is open and signed in.",
        ])
    broken, amber, counts = [], [], []
    for key, ident, label, healthy, warn in SECTIONS:
        rows = data[key]
        due = [r for r in rows if r["status"] not in NOT_COUNTED]
        good = sum(1 for r in due if r["status"] in healthy)
        counts.append("%s %d/%d OK" % (label, good, len(due)))
        for r in rows:
            if r["status"] not in healthy:
                (amber if r["status"] in warn else broken).append(
                    "• `%s` %s: %s" % (clean(r[ident]), clean(r["status"]).upper(), clean(r.get("detail"))))
    # OpenRouter credit is never "broken": amber when low or unreadable, silent until it is set up.
    credit = data.get("openrouter") or {}
    if credit.get("status") in ("ok", "low", "unreadable"):
        if credit.get("balance") is not None:
            counts.append("OpenRouter %s left" % clean(usd(credit["balance"])))
        if credit["status"] != "ok":
            amber.insert(0, "• OpenRouter credit %s: %s" % (credit["status"].upper(), clean(credit.get("detail"))))
    if broken:
        head = "*%d broken*" % len(broken) + (", %d to watch" % len(amber) if amber else "")
    else:
        head = "nothing broken, %d to watch" % len(amber) if amber else "all OK"
    lines = ["%s — %s: %s" % (TAG, now.strftime("%a %b %-d"), head),
             "%s · checked %s" % (" · ".join(counts), made.strftime("%-I:%M %p %Z").strip())]
    items = broken + amber
    lines += items[:MAX_LINES]
    if len(items) > MAX_LINES:
        lines.append("+%d more on the dashboard" % (len(items) - MAX_LINES))
    return "\n".join(lines)


def _load_state(path):
    try:
        st = json.loads(Path(path).read_text())
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(path, st):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(path)


def send_slack(text):
    """True = delivered, False = not delivered, None = no way to know.

    Same route as fleet_watchdog.py. slack_alert.py ALWAYS exits 0, so only the literal
    `alert-sent` on stdout counts as delivered.
    """
    try:
        p = subprocess.run(["/usr/bin/python3", str(SLACK_ALERT), CHANNEL, "-"],
                           input=text, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None, "timed out"
    except OSError as e:
        return False, type(e).__name__
    out = (p.stdout or "").strip()
    return out.startswith("alert-sent"), out[:120] or "no output"


def _when(st, key):
    try:
        return datetime.fromisoformat(st[key])
    except (KeyError, ValueError, TypeError):
        return None


def maybe_post(log, now=None, send=send_slack, status_path=STATUS_PATH, state_path=STATE_PATH):
    """Post today's summary if it is due. Called every 3 minutes; sends at most one a day."""
    now = now or datetime.now().astimezone()
    today = now.strftime("%Y-%m-%d")
    if now.time() < NOT_BEFORE:
        return
    if not Path(state_path).exists() and now.time() > FIRST_DAY_CUTOFF:
        _save_state(state_path, {"date": today, "result": "skipped-first-day"})
        return
    st = _load_state(state_path)
    if st.get("date") != today:
        st = {"date": today, "tries": 0}
    if st.get("result") in ("sent", "unconfirmed", "sending", "gave-up", "skipped-first-day"):
        return
    last_try = _when(st, "last_try")
    if last_try and now - last_try < RETRY_EVERY:
        return
    data, made, reason = load_status(status_path, now)
    if data is None:
        # Give a late morning check time to land before calling the data old.
        since, last_tick = _when(st, "waiting_since"), _when(st, "last_tick")
        if since is None or last_tick is None or now - last_tick > TICK_GAP + RETRY_EVERY:
            since = now
        st.update(waiting_since=since.isoformat(), last_tick=now.isoformat())
        if now - since < WAIT_FOR_DATA:
            _save_state(state_path, st)
            return
    text = render(data, made, reason, now)
    st.update(result="sending", tries=st["tries"] + 1, last_try=now.isoformat(),
              data="current" if data else "old")
    _save_state(state_path, st)                  # before the send, so it can never go out twice
    sent, detail = send(text)
    st["result"] = "sent" if sent else "unconfirmed" if sent is None else \
        "gave-up" if st["tries"] >= MAX_TRIES else "retry"
    _save_state(state_path, st)
    log("daily summary: %s (%s)" % (st["result"], detail))


if __name__ == "__main__":
    _now = datetime.now().astimezone()
    print(render(*load_status(STATUS_PATH, _now), now=_now))

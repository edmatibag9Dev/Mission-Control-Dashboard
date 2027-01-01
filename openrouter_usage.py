#!/usr/bin/env python3
"""OpenRouter credit left, and spend per API key, for Mission Control.

WHY  On 2026-12-29 the AI briefing lost its quality score because OpenRouter credit ran short, and
     nothing showed the balance or which job was spending it. Ed names each key after the job that
     uses it, so spend per key reads as spend per job (two jobs sharing a key share a row).

WHAT collect() makes two read-only GETs and returns one block. watch.py stores it under "openrouter"
     in runs/ops-status.json; both pages read it from there, so only watch.py touches the network.
       GET /api/v1/credits   credit bought and used, whole account
       GET /api/v1/keys      spend per key: this UTC day, week (Mon-Sun), month, all time
     Docs: https://openrouter.ai/docs/guides/overview/auth/fine-grained-management-keys

KEY  Jobs' own keys cannot read either route. This needs a separate management key, created by Ed with
     access level Custom and two grants: Billing = Read Only, API keys = Read Only. That key cannot
     run models, buy credit, or create, change or delete keys. It lives only in KEY_FILE (chmod 600).
     It is never printed, logged or stored, and a redirect is refused so it goes to one host only.

OPTIONAL  No key file = status "off" and nothing is shown. The warning level is Ed's to choose, in
     runs/openrouter.local.json (sample in samples/). Without one the balance is shown with no warning.

TRY IT  python3 openrouter_usage.py     prints the block as text; writes and sends nothing.
Stdlib only, Python 3.9. Never raises, never blocks for more than about 40 seconds.
"""
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEY_FILE = Path.home() / ".config/claude-alerts/openrouter_management_key"
CONFIG = ROOT / "runs" / "openrouter.local.json"
API = "https://openrouter.ai/api/v1"
TIMEOUT_S = 8
RETRY_AFTER_S = 2
PAGE = 100                 # keys per page, fixed by OpenRouter
MAX_PAGES = 5
GRANT = {"/credits": "Billing", "/keys": "API keys"}


class ReadError(Exception):
    """Message is safe to show: it never holds the key or a response body."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None        # urllib would resend the Authorization header to the new host


_OPEN = urllib.request.build_opener(_NoRedirect).open


def read_key(path):
    """The key, or None when it is not set up. Raises ReadError when the file is there but unusable."""
    path = Path(path)
    try:
        if path.stat().st_mode & 0o077:
            raise ReadError(f"the key file is open to other accounts on this Mac (run: chmod 600 {path})")
        text = path.read_text().strip().strip("'\"‘’“”")
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ReadError(f"the key file cannot be read ({type(e).__name__})")
    if not re.fullmatch(r"[\x21-\x7e]+", text):
        raise ReadError("the key file is empty or holds something other than a key")
    return text


def get(route, key, query="", opener=None):
    """The "data" value of one GET. One retry, only for faults that can clear by themselves."""
    req = urllib.request.Request(API + route + query, headers={
        "Authorization": "Bearer " + key, "Accept": "application/json",
        "User-Agent": "mission-control-dashboard"})
    problem = ""
    for attempt in (1, 2):
        try:
            with (opener or _OPEN)(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read(4_000_000))["data"]
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise ReadError("OpenRouter rejected the key: expired, deleted or mistyped")
            if e.code == 403:
                raise ReadError(f"the key may not read this: it must be a management key with "
                                f"{GRANT[route]} set to Read Only")
            problem = f"OpenRouter answered {e.code}"
            if e.code != 429 and e.code < 500:
                break
        except (KeyError, TypeError, ValueError):
            raise ReadError("OpenRouter's answer was not in the documented format")
        except Exception as e:      # DNS, TLS, timeout, dropped connection
            problem = f"no answer from OpenRouter ({type(e).__name__})"
        if attempt == 1:
            time.sleep(RETRY_AFTER_S)
    raise ReadError(problem)


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReadError("OpenRouter's answer was not in the documented format")
    return round(float(value), 6)


def read_keys(key, opener=None):
    """Every key's name and spend. Copies named fields only: `label` holds part of the real key."""
    rows, seen = [], set()
    for page in range(MAX_PAGES):
        data = get("/keys", key, f"?include_disabled=true&offset={page * PAGE}", opener)
        if not isinstance(data, list):
            raise ReadError("OpenRouter's answer was not in the documented format")
        try:
            fresh = [k for k in data if k["hash"] not in seen]
            seen.update(k["hash"] for k in fresh)
            rows += [{"name": str(k["name"])[:60] or "(no name)", "disabled": k.get("disabled") is True,
                      "day": number(k["usage_daily"]), "week": number(k["usage_weekly"]),
                      "month": number(k["usage_monthly"]), "total": number(k["usage"]),
                      "last_used": k.get("last_used_at"),
                      "limit_left": None if k.get("limit_remaining") is None else number(k["limit_remaining"])}
                     for k in fresh]
        except (KeyError, TypeError):
            raise ReadError("OpenRouter's answer was not in the documented format")
        if len(data) < PAGE or not fresh:
            break
    return sorted(rows, key=lambda r: (-r["month"], -r["total"], r["name"].lower()))


def warn_level(path):
    """Ed's warning level in dollars, or None when he has not set one."""
    try:
        value = json.loads(Path(path).read_text())["warn_below_usd"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        raise ReadError(f"{Path(path).name} is not valid, so no warning level is in force")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ReadError(f"{Path(path).name} is not valid, so no warning level is in force")
    return float(value)


def collect(now, opener=None, key_file=KEY_FILE, config=CONFIG):
    """The "openrouter" block. status: off | ok | low | unreadable. Never raises."""
    out = {"status": "off", "detail": "not set up", "checked_at": now.isoformat(), "balance": None,
           "used": None, "warn_below": None, "keys": [], "unlisted": None}
    try:
        key = read_key(key_file)
        if key is None:
            return out
    except ReadError as e:
        out.update(status="unreadable", detail=str(e))
        return out
    problems, low = [], []
    try:
        out["warn_below"] = warn_level(config)
    except ReadError as e:
        problems.append(str(e))
    try:
        data = get("/credits", key, opener=opener)
        if not isinstance(data, dict):
            raise ReadError("OpenRouter's answer was not in the documented format")
        out["used"] = number(data.get("total_usage"))
        out["balance"] = round(number(data.get("total_credits")) - out["used"], 6)
    except ReadError as e:
        problems.append(f"balance not read: {e}")
    try:
        out["keys"] = read_keys(key, opener)
        if out["used"] is not None:
            out["unlisted"] = round(out["used"] - sum(k["total"] for k in out["keys"]), 6)
    except ReadError as e:
        problems.append(f"spend per job not read: {e}")
    if out["balance"] is not None and out["balance"] < (out["warn_below"] or 0.005):
        low.append(f"{usd(out['balance'])} left"
                   + (f", under your {usd(out['warn_below'])} warning level" if out["warn_below"] else ""))
    low += [f"key {k['name']} has used up its own spending limit" for k in out["keys"]
            if k["limit_left"] is not None and k["limit_left"] <= 0 and not k["disabled"]]
    out["status"] = "low" if low else "unreadable" if problems else "ok"
    out["detail"] = "; ".join(low + problems) or f"{usd(out['balance'])} left" + (
        "" if out["warn_below"] is not None else "; no warning level set")
    return out


def usd(value):
    if value is None:
        return "—"
    if 0 < value < 0.005:
        return "<$0.01"
    return ("-" if value <= -0.005 else "") + f"${abs(value):,.2f}"


def day_start(now):
    """Local time at which OpenRouter's current day (UTC) began."""
    utc = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return utc.astimezone(now.tzinfo).strftime("%a %-I:%M %p")


def last_used(value, now):
    try:
        return datetime.fromisoformat(re.sub(r"(\.\d+)?Z$", "+00:00", value)).astimezone(now.tzinfo).strftime("%b %-d")
    except (TypeError, ValueError):
        return "—"


# ---------------------------------------------------------------- shared by both pages

CSS = """
.ortable{overflow-x:auto}.ortable table{border-collapse:collapse;width:100%;font-size:13px}
.ortable th{font-size:11px;font-weight:600;color:var(--muted);text-align:right;padding:6px 0 6px 14px;border-bottom:1px solid var(--border);white-space:nowrap}
.ortable td{padding:7px 0 7px 14px;text-align:right;border-bottom:1px solid var(--border);white-space:nowrap;font-family:"IBM Plex Mono",monospace;font-variant-numeric:tabular-nums}
.ortable th:first-child,.ortable td:first-child{text-align:left;padding-left:0;font-family:inherit}
.ortable tr:last-child td{border-bottom:0}.ornote{color:var(--muted);font-size:12px;margin:8px 0 0}
"""


def table_html(block, now):
    """Spend per key, plus what the total holds beyond the listed keys. All names are escaped."""
    limits = any(k["limit_left"] is not None for k in block["keys"])
    head = ["Job (key name)", "Today", "This week", "This month", "All time", "Last used"]
    rows = [[k["name"] + (" (disabled)" if k["disabled"] else ""), usd(k["day"]), usd(k["week"]),
             usd(k["month"]), usd(k["total"]), last_used(k["last_used"], now)]
            + ([usd(k["limit_left"])] if limits else []) for k in block["keys"]]
    if block["keys"] and (block["unlisted"] or 0) >= 0.01:
        rows.append(["Not tied to a listed key", "—", "—", "—", usd(block["unlisted"]), "—"] + (["—"] if limits else []))
    if not rows:
        return '<p class="ornote">No spend per job to show.</p>'
    head += ["Key limit left"] if limits else []
    return ('<div class="ortable"><table><thead><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>"
            + f'<p class="ornote">OpenRouter counts in UTC: "today" began {day_start(now)} here, and weeks start on '
              "Monday. Jobs that share a key share a row.</p>")


if __name__ == "__main__":
    _now = datetime.now().astimezone()
    _b = collect(_now)
    print(f"OpenRouter: {_b['status']} ({_b['detail']})")
    for _k in _b["keys"]:
        print(f"  {_k['name']}{' (disabled)' if _k['disabled'] else ''}: today {usd(_k['day'])}, week {usd(_k['week'])}, "
              f"month {usd(_k['month'])}, all time {usd(_k['total'])}, last used {last_used(_k['last_used'], _now)}")
    if (_b["unlisted"] or 0) >= 0.01:
        print(f"  not tied to a listed key: {usd(_b['unlisted'])}")

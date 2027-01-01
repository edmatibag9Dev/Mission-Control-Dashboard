"""python3 -m unittest discover -s tests   (stdlib only; sends nothing, touches no real file)"""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import daily_summary as D             # noqa: E402
import slack_ops_poller as P          # noqa: E402
import watch                          # noqa: E402

MST = timezone(timedelta(hours=-7), "MST")


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=MST)


def status(made, routine="ok", job="ok", server="up"):
    return {"generated_at": made.isoformat(),
            "tasks": [{"taskId": "daily-ai-morning-briefing", "status": "ok", "detail": "ran"},
                      {"taskId": "evening-digest", "status": routine, "detail": "expected Tue 7:05 PM"},
                      {"taskId": "old-task", "status": "retired", "detail": ""}],
            "script_jobs": [{"id": "dashboards-sync", "status": job, "detail": "last line pushed=False <x> & y"}],
            "servers": [{"id": "dashboards-server", "status": server, "detail": "port"}]}


class Day(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.status, self.state = Path(self.dir.name) / "s.json", Path(self.dir.name) / "st.json"
        self.sent, self.log = [], []

    def tick(self, now, answer=True):
        def send(text):
            self.sent.append((now, text))
            return answer, "test"
        D.maybe_post(self.log.append, now, send, self.status, self.state)

    def run_day(self, start, end, write_at=None, data=None, skip=lambda t: False):
        t = start
        while t <= end:
            if write_at and t >= write_at:
                self.status.write_text(json.dumps(data or status(write_at)))
                write_at = None
            if not skip(t):
                self.tick(t)
            t += timedelta(minutes=3)

    def test_healthy_day_posts_once_before_the_monitor(self):
        self.run_day(at("2026-12-31 00:00"), at("2026-12-31 23:57"), at("2026-12-31 08:06"))
        self.assertEqual(len(self.sent), 1)
        when, text = self.sent[0]
        self.assertEqual(when, at("2026-12-31 08:15"))
        self.assertIn("all OK", text)
        self.assertIn("Routines 2/2 OK · Script jobs 1/1 OK · Servers 1/1 OK · checked 8:06 AM MST", text)

    def test_one_a_day_for_three_days(self):
        for day in (29, 30, 31):
            self.run_day(at("2026-12-%d 00:00" % day), at("2026-12-%d 23:57" % day), at("2026-12-%d 08:06" % day))
        self.assertEqual([w.day for w, _ in self.sent], [29, 30, 31])

    def test_installed_in_the_afternoon_starts_tomorrow(self):
        self.status.write_text(json.dumps(status(at("2026-12-30 10:17"))))
        self.run_day(at("2026-12-30 14:00"), at("2026-12-30 23:57"))
        self.assertEqual(self.sent, [])
        self.run_day(at("2026-12-31 00:00"), at("2026-12-31 23:57"), at("2026-12-31 08:06"))
        self.assertEqual([w for w, _ in self.sent], [at("2026-12-31 08:15")])

    def test_problems_are_named_and_escaped(self):
        made = at("2026-12-31 08:06")
        self.status.write_text(json.dumps(status(made, "missed", "failed", "unreachable")))
        self.tick(at("2026-12-31 08:15"))
        text = self.sent[0][1]
        self.assertIn("*2 broken*, 1 to watch", text)
        self.assertIn("`evening-digest` MISSED", text)
        self.assertIn("`dashboards-sync` FAILED: last line pushed=False &lt;x&gt; &amp; y", text)
        self.assertIn("`dashboards-server` UNREACHABLE", text)

    def test_openrouter_credit(self):
        made = at("2026-12-31 08:06")

        def text(**block):
            return D.render(dict(status(made), openrouter=block), made, None, made)
        self.assertIn("all OK\n", text(status="ok", balance=9.874, detail="x"))
        self.assertIn(" · OpenRouter $9.87 left · checked 8:06 AM MST", text(status="ok", balance=9.874, detail="x"))
        low = text(status="low", balance=1.2, detail="$1.20 left, under your $3.00 warning level")
        self.assertIn("nothing broken, 1 to watch", low)
        self.assertIn("• OpenRouter credit LOW: $1.20 left, under your $3.00 warning level", low)
        unread = text(status="unreadable", balance=None, detail="OpenRouter rejected the key")
        self.assertIn("• OpenRouter credit UNREADABLE: OpenRouter rejected the key", unread)
        self.assertNotIn("— left", unread)
        for off in ({}, {"status": "off"}):
            self.assertNotIn("OpenRouter", text(**off))

    def test_low_credit_is_listed_even_on_a_bad_day(self):
        made = at("2026-12-31 08:06")
        data = dict(status(made), openrouter={"status": "low", "balance": 0, "detail": "$0.00 left"})
        data["tasks"] = [{"taskId": "t%d" % i, "status": "missed", "detail": "x"} for i in range(40)]
        self.assertIn("OpenRouter $0.00 left", D.render(data, made, None, made))

    def test_dead_watcher_reads_as_unknown_not_healthy(self):
        self.status.write_text(json.dumps(status(at("2026-12-30 21:17"))))
        self.run_day(at("2026-12-31 00:00"), at("2026-12-31 23:57"))
        self.assertEqual(len(self.sent), 1)
        when, text = self.sent[0]
        self.assertEqual(when, at("2026-12-31 08:45"))
        self.assertIn("DATA IS OLD, health unknown", text)
        self.assertIn("Wed Dec 30, 9:17 PM, 11 h ago", text)
        self.assertNotIn("OK", text)

    def test_missing_corrupt_or_empty_file_is_unknown(self):
        now = at("2026-12-31 09:00")
        empty = dict(status(now), servers=[])
        for body in (None, "{", "[]", json.dumps(empty), json.dumps(dict(status(now), generated_at="x"))):
            if body is not None:
                self.status.write_text(body)
            data, made, reason = D.load_status(self.status, now)
            self.assertIsNone(data)
            self.assertIn("health unknown", D.render(data, made, reason, now))

    def test_mac_waking_late_waits_for_the_check(self):
        self.status.write_text(json.dumps(status(at("2026-12-30 21:17"))))
        self.run_day(at("2026-12-31 08:00"), at("2026-12-31 13:00"), at("2026-12-31 11:12"),
                     skip=lambda t: at("2026-12-31 08:20") < t < at("2026-12-31 11:00"))
        self.assertEqual(len(self.sent), 1)
        self.assertIn("all OK", self.sent[0][1])

    def test_offline_retries_every_15_minutes_then_stops_once_delivered(self):
        self.status.write_text(json.dumps(status(at("2026-12-31 08:06"))))
        t = at("2026-12-31 08:15")
        while t < at("2026-12-31 12:00"):
            self.tick(t, answer=t >= at("2026-12-31 08:40"))
            t += timedelta(minutes=3)
        self.assertEqual([w.strftime("%H:%M") for w, _ in self.sent], ["08:15", "08:30", "08:45"])

    def test_gives_up_after_four_tries(self):
        self.status.write_text(json.dumps(status(at("2026-12-31 08:06"))))
        t = at("2026-12-31 08:15")
        while t < at("2026-12-31 23:00"):
            self.tick(t, answer=False)
            t += timedelta(minutes=3)
        self.assertEqual(len(self.sent), D.MAX_TRIES)
        self.assertIn("gave-up", self.log[-1])

    def test_lost_answer_is_never_sent_twice(self):
        self.status.write_text(json.dumps(status(at("2026-12-31 08:06"))))
        self.tick(at("2026-12-31 08:15"), answer=None)
        self.tick(at("2026-12-31 08:45"))
        self.assertEqual(len(self.sent), 1)

    def test_exit_0_without_alert_sent_is_not_delivered(self):
        for out, want in (("alert-sent ok", True), ("webhook error 403", False), ("", False)):
            done = subprocess.CompletedProcess([], 0, stdout=out, stderr="")
            with mock.patch.object(D.subprocess, "run", return_value=done):
                self.assertIs(D.send_slack("x")[0], want)
        with mock.patch.object(D.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 60)):
            self.assertIsNone(D.send_slack("x")[0])


class Contracts(unittest.TestCase):
    def test_agrees_with_watch_py_on_what_is_bad(self):
        bad = dict(zip(("tasks", "script_jobs", "servers"), (watch.BAD_ROUTINE, watch.BAD_JOB, watch.BAD_SERVER)))
        warn = dict(zip(("tasks", "script_jobs"), (watch.WARN_ROUTINE, watch.WARN_JOB)))
        for key, _, _, healthy, amber in D.SECTIONS:
            self.assertFalse(set(bad[key]) & (set(healthy) | set(amber)), key)
            if key in warn:
                self.assertEqual(set(warn[key]), set(amber))

    def test_long_list_is_capped(self):
        made = at("2026-12-31 08:06")
        data = status(made)
        data["tasks"] = [{"taskId": "t%d" % i, "status": "missed", "detail": "x " * 300} for i in range(40)]
        text = D.render(data, made, None, made)
        self.assertIn("+30 more", text)
        self.assertLess(len(text), 3000)

    def test_a_summary_crash_does_not_stop_the_poller(self):
        with mock.patch.object(D, "maybe_post", side_effect=RuntimeError("boom")), \
                mock.patch.object(P, "log") as log:
            P.post_daily_summary()
        self.assertIn("boom", log.call_args[0][0])

    def test_poller_calls_it_even_when_not_armed(self):
        with mock.patch.object(D, "maybe_post") as post, mock.patch.object(P, "log"), \
                mock.patch.object(P, "read_secret", lambda n: None):
            self.assertEqual(P.main(), 0)
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()

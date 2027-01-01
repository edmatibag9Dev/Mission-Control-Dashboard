"""python3 -m unittest tests.test_openrouter_usage   (stdlib only; talks to a fake OpenRouter on this machine)

The fake answers in the format OpenRouter documents. It is not proof that the live service matches.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import morning_page                   # noqa: E402
import openrouter_usage as U          # noqa: E402
import watch                          # noqa: E402

NOW = datetime(2027, 1, 1, 8, 4, tzinfo=timezone(timedelta(hours=-7), "MST"))
GOOD = "fake-management-key"
LABEL = "fake-label-with-part-of-a-key"


def key(name, day=0.0, week=0.0, month=0.0, total=0.0, **more):
    return dict({"hash": "h-" + name, "name": name, "label": LABEL, "disabled": False, "limit": None,
                 "limit_remaining": None, "usage": total, "usage_daily": day, "usage_weekly": week,
                 "usage_monthly": month, "last_used_at": "2027-01-01T15:01:22.123Z",
                 "creator_user_id": "user_fake"}, **more)


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        srv, url = self.server, urlparse(self.path)
        srv.seen.append((self.command, self.path, self.headers.get("Authorization")))
        route = url.path.replace("/api/v1", "")
        code, body = srv.reply.get(route, (404, {}))
        if callable(body):
            body = body(int(parse_qs(url.query).get("offset", ["0"])[0]))
        if self.headers.get("Authorization") != "Bearer " + GOOD:
            code, body = 401, {"error": {"message": "no " + str(self.headers.get("Authorization"))}}
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        if code == 302:
            self.send_header("Location", srv.elsewhere)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def serve(case):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    srv.seen, srv.reply, srv.elsewhere = [], {}, ""
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    case.addCleanup(srv.server_close)
    case.addCleanup(srv.shutdown)
    return srv


class Collect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.key_file, self.config = Path(tmp.name) / "key", Path(tmp.name) / "openrouter.local.json"
        self.write_key(GOOD)
        self.srv = serve(self)
        for name, value in (("API", "http://127.0.0.1:%d/api/v1" % self.srv.server_port), ("RETRY_AFTER_S", 0)):
            p = mock.patch.object(U, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.answer(20, 10.5, [key("brain", 0, .1, .1, 4), key("briefing", .03, .2, .9, 5.5)])

    def write_key(self, text, mode=0o600):
        self.key_file.write_text(text)
        os.chmod(self.key_file, mode)

    def answer(self, bought, used, keys):
        self.srv.reply = {"/credits": (200, {"data": {"total_credits": bought, "total_usage": used}}),
                          "/keys": (200, {"data": keys})}

    def run_it(self):
        out = U.collect(NOW, key_file=self.key_file, config=self.config)
        self.assertNotIn(GOOD, json.dumps(out))
        self.assertNotIn(LABEL, json.dumps(out))
        return out

    def test_balance_and_spend_per_key(self):
        out = self.run_it()
        self.assertEqual((out["status"], out["balance"], out["unlisted"]), ("ok", 9.5, 1.0))
        self.assertEqual([k["name"] for k in out["keys"]], ["briefing", "brain"])
        self.assertEqual(out["detail"], "$9.50 left; no warning level set")
        self.assertEqual({m for m, _, _ in self.srv.seen}, {"GET"})

    def test_only_named_fields_are_stored(self):
        self.assertEqual(set(self.run_it()["keys"][0]),
                         {"name", "disabled", "day", "week", "month", "total", "last_used", "limit_left"})

    def test_not_set_up_makes_no_request(self):
        self.key_file.unlink()
        self.assertEqual(self.run_it()["status"], "off")
        self.assertEqual(self.srv.seen, [])

    def test_warning_level(self):
        for level, want in ((9.51, "low"), (9.5, "ok"), (3, "ok"), (0, "ok")):
            self.config.write_text(json.dumps({"warn_below_usd": level}))
            self.assertEqual(self.run_it()["status"], want, level)
        self.config.write_text('{"warn_below_usd": 12}')
        self.assertEqual(self.run_it()["detail"], "$9.50 left, under your $12.00 warning level")

    def test_bad_warning_level_is_reported_not_ignored(self):
        for text in ("{", '{"warn_below_usd": "3"}', '{"warn_below_usd": true}', "{}", "[]"):
            self.config.write_text(text)
            out = self.run_it()
            self.assertEqual((out["status"], out["balance"]), ("unreadable", 9.5), text)

    def test_empty_account_is_low_without_a_level(self):
        for used in (20, 20.3):
            self.answer(20, used, [])
            self.assertEqual(self.run_it()["status"], "low")

    def test_key_at_its_own_limit_is_low_unless_disabled(self):
        self.answer(20, 1, [key("capped", limit=5, limit_remaining=0)])
        self.assertIn("capped", self.run_it()["detail"])
        self.answer(20, 1, [key("capped", limit=5, limit_remaining=0, disabled=True)])
        self.assertEqual(self.run_it()["status"], "ok")

    def test_more_than_one_page(self):
        keys = [key("k%03d" % i, total=1) for i in range(230)]
        self.answer(500, 230, [])
        self.srv.reply["/keys"] = (200, lambda off: {"data": keys[off:off + 100]})
        out = self.run_it()
        self.assertEqual((len(out["keys"]), out["unlisted"]), (230, 0))

    def test_server_that_ignores_offset_does_not_loop_or_double_count(self):
        keys = [key("k%03d" % i, total=1) for i in range(100)]
        self.answer(500, 100, keys)
        self.assertEqual(len(self.run_it()["keys"]), 100)
        self.assertEqual(len(self.srv.seen), 3)

    def test_missing_grants_name_the_grant(self):
        self.srv.reply["/keys"] = (403, {})
        out = self.run_it()
        self.assertEqual((out["status"], out["balance"]), ("unreadable", 9.5))
        self.assertIn("API keys set to Read Only", out["detail"])
        self.answer(20, 1, [key("a")])
        self.srv.reply["/credits"] = (403, {})
        out = self.run_it()
        self.assertIn("Billing set to Read Only", out["detail"])
        self.assertEqual((out["balance"], out["unlisted"], len(out["keys"])), (None, None, 1))

    def test_rejected_key(self):
        self.write_key("fake-old-key")
        out = self.run_it()
        self.assertEqual(out["status"], "unreadable")
        self.assertIn("expired, deleted or mistyped", out["detail"])
        self.assertNotIn("fake-old-key", json.dumps(out))

    def test_server_errors_retry_once(self):
        self.srv.reply = {"/credits": (500, {}), "/keys": (429, {})}
        self.assertEqual(self.run_it()["status"], "unreadable")
        self.assertEqual(len(self.srv.seen), 4)

    def test_unexpected_answers_never_raise(self):
        for body in (b"<html>", b"", {}, {"data": None}, {"data": "x"}, {"data": [1]}, {"data": [{}]}, [],
                     {"data": {"total_credits": "20", "total_usage": None}}):
            self.srv.reply = {"/credits": (200, body), "/keys": (200, body)}
            out = self.run_it()
            self.assertEqual((out["status"], out["balance"]), ("unreadable", None), body)

    def test_offline(self):
        with mock.patch.object(U, "API", "http://127.0.0.1:1/api/v1"):
            self.assertIn("no answer from OpenRouter", self.run_it()["detail"])

    def test_redirect_never_carries_the_key_elsewhere(self):
        other = serve(self)
        self.srv.elsewhere = "http://127.0.0.1:%d/steal" % other.server_port
        self.srv.reply = {"/credits": (302, {}), "/keys": (302, {})}
        self.assertEqual(self.run_it()["status"], "unreadable")
        self.assertEqual(other.seen, [])

    def test_key_file_problems(self):
        self.write_key(GOOD, 0o644)
        self.assertIn("chmod 600", self.run_it()["detail"])
        for text in ("", "two words", "line\nline"):
            self.write_key(text)
            self.assertIn("other than a key", self.run_it()["detail"])
        self.assertEqual(self.srv.seen, [])
        self.write_key("“" + GOOD + "”\n")
        self.assertEqual(self.run_it()["status"], "ok")


class Pages(unittest.TestCase):
    BLOCK = {"status": "low", "detail": "$1.20 left, under your $3.00 warning level", "balance": 1.2, "used": 20,
             "warn_below": 3.0, "unlisted": 1.01, "checked_at": NOW.isoformat(),
             "keys": [{"name": "<b>briefing</b>", "disabled": False, "day": .001, "week": .2, "month": .9, "total": 5.5,
                       "last_used": "2027-01-01T15:01:22.123Z", "limit_left": None}]}

    def test_table(self):
        html = U.table_html(self.BLOCK, NOW)
        for want in ("&lt;b&gt;briefing", "&lt;$0.01", "$0.90", "Jan 1", "Not tied to a listed key",
                     "$1.01", "began Thu 5:00 PM here"):
            self.assertIn(want, html)
        self.assertNotIn("<b>briefing", html)
        self.assertNotIn("Key limit left", html)

    def test_mission_control(self):
        html = watch.render_html([], [], {}, [], [], NOW, self.BLOCK)
        self.assertIn('id="openrouter"', html)
        self.assertIn("<strong>OpenRouter credit</strong> — $1.20 left", html)
        for off in (None, {"status": "off"}):
            html = watch.render_html([], [], {}, [], [], NOW, off)
            self.assertNotIn("OpenRouter", html)

    def morning(self, block):
        status = json.loads((ROOT / "samples/sample.ops-status.json").read_text())
        status.pop("openrouter")
        if block:
            status["openrouter"] = block
        return morning_page.render({
            "now": NOW, "status": status, "usage": None, "burn": morning_page.burn_window([], NOW), "cost_claude": 0,
            "burn_mtime": None, "chatgpt_meta": None, "cfg": None, "slots": [], "hb_last": None, "hb_after": {},
            "restarts_today": 0, "queued": 0})

    def test_morning_page(self):
        html = self.morning(self.BLOCK)
        self.assertIn("OpenRouter credit low", html)
        self.assertIn("1 thing worth a look.", html)
        self.assertIn("All clear.", self.morning(dict(self.BLOCK, status="ok")))
        for off in (None, {"status": "off"}):       # None: a status file written before this change
            self.assertNotIn("OpenRouter credit", self.morning(off))


if __name__ == "__main__":
    unittest.main()

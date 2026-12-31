"""python3 -m unittest discover -s tests   (stdlib only; sends nothing, touches no real file)"""
import os
import subprocess
import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import fleet_watchdog as W            # noqa: E402
import watchdog_scenarios as S        # noqa: E402


def heads(sent):
    return [(t.strftime("%m-%d %H"), h) for t, h, _ in sent]


class RealOutages(unittest.TestCase):
    def test_august_blocked_then_recovered(self):
        sc = S.august(W, fixed="2026-08-20 12:17")
        sent = S.replay(W, sc, S.at("2026-08-18 00:32"), S.at("2026-08-20 20:00"))
        first, last = sent[0], sent[-1]
        self.assertEqual(first[0].strftime("%m-%d %H:%M"), "08-19 07:32")
        self.assertIn("Scheduled runs are blocked", first[1])
        self.assertIn("Wed Aug 19, 7:08 AM", first[2])
        self.assertEqual(last[0].strftime("%m-%d %H:%M"), "08-20 12:32")
        self.assertIn("Recovered", last[1])
        self.assertEqual(sum("Recovered" in h for _, h, _ in sent), 1)

    def test_december_6_silence_with_warnings_only(self):
        for tz in (S.MAC, S.PT_WINTER):
            sent = S.replay(W, S.december_6(W), S.at("2026-12-05 12:32"), S.at("2026-12-07 14:00"), tz)
            self.assertIn("look blocked", sent[0][1])
            self.assertLessEqual(sent[0][0], S.at("2026-12-06 19:00"))
            self.assertGreaterEqual(sent[0][0], S.at("2026-12-06 14:00"))
            self.assertIn("Recovered", sent[-1][1])
            self.assertEqual(sum("Recovered" in h for _, h, _ in sent), 1)
            self.assertFalse([h for _, h, _ in sent if "stale —" in h and "blocked" not in h])


class FalseAlarms(unittest.TestCase):
    def test_december_warnings_while_everything_runs(self):
        for tz in (S.MAC, S.PT_WINTER):      # clock fixed, and clock still an hour off
            sent = S.replay(W, S.december(W), S.at("2026-12-25 12:32"), S.at("2026-12-28 22:00"), tz)
            self.assertEqual(heads(sent), [])

    def test_mac_asleep_all_weekend(self):
        gap = (S.at("2026-12-11 23:00"), S.at("2026-12-14 07:00"))
        sc = S.Scenario(W, S.at("2026-12-01 00:00"), S.at("2026-12-14 09:00"), dead=[gap])
        sc.line(S.at("2026-12-11 22:30"), S.STALE)
        sent = S.replay(W, sc, S.at("2026-12-10 00:32"), S.at("2026-12-14 08:00"),
                        awake=lambda t: not gap[0] <= t < gap[1])
        self.assertEqual(heads(sent), [])

    def test_first_run_closes_the_old_false_incident_once(self):
        """Installing over a state file left open by the old version: one Recovered, then quiet."""
        sc = S.december(W)
        sent = S.replay(W, sc, S.at("2026-12-29 17:32"), S.at("2026-12-30 08:00"), state={
            "schema": 1, "incident": {"state": "open", "kind": "auth", "auth_verdict": "AUTH_WARN",
                                      "opened_kind": "auth", "opened_verdict": "AUTH_WARN", "alert_count": 1,
                                      "episode_start": "2026-12-23T19:05:00-07:00",
                                      "opened_at": "2026-12-29T17:33:00-07:00"}})
        self.assertEqual(len(sent), 1)
        self.assertIn("Recovered", sent[0][1])


class OneRoutineFails(unittest.TestCase):
    def test_named_alone_and_not_called_a_sign_in_outage(self):
        """The old version filed this as backlog as soon as any other routine started."""
        skip = lambda task, t: task == "longboard-daily-capture" and t >= S.at("2026-12-15 00:00")
        sc = S.Scenario(W, S.at("2026-12-05 00:00"), S.at("2026-12-17 00:00"), skip=skip)
        sent = S.replay(W, sc, S.at("2026-12-14 00:32"), S.at("2026-12-16 12:00"))
        self.assertEqual(len(sent), 1)
        self.assertIn("1 scheduled routine is stale", sent[0][1])
        self.assertIn("longboard-daily-capture", sent[0][2])
        self.assertNotIn("blocked", sent[0][1])


class Clock(unittest.TestCase):
    def test_inherited_tz_is_ignored(self):
        code = "import fleet_watchdog as W; print(W.LOCAL_TZ.utcoffset(None))"
        env = {k: v for k, v in os.environ.items() if k != "TZ"}
        out = [subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=dict(env, **extra),
                              capture_output=True, text=True).stdout for extra in ({}, {"TZ": "Asia/Tokyo"})]
        self.assertTrue(out[0])
        self.assertEqual(out[0], out[1])

    def test_tolerance_never_covers_the_previous_slot(self):
        for _, cron, _, _ in W.ROUTINES:
            self.assertLess(W.early_slack(cron), timedelta(hours=2))
        self.assertEqual(W.early_slack("*/10 * * * *"), W.LATE_SLACK)


if __name__ == "__main__":
    unittest.main()

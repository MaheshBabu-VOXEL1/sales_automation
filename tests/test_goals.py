import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import goals
import growth
import play_engine
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class GoalCheckTest(unittest.TestCase):
    """Every morning each running play is compared with its goals for the day before (sir, 5 Dec)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False)]
        for p in self.patches:
            p.start()
        server.init_db()
        self.now = datetime(2026, 12, 5, 4, 0, tzinfo=timezone.utc)  # 09:30 in India
        self.day = "2026-12-04"
        codes = [r["code"] for r in self.sql("SELECT code FROM plays WHERE status='live' ORDER BY position")]
        self.short, self.stopped, self.fine = codes[:3]
        self.sql("UPDATE plays SET per_search=10")

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cur = server.run(db, statement, values)
            return [dict(r) for r in cur] if cur.description else []

    def searched(self, code, found, day=None):
        self.sql("INSERT INTO pb_search_runs (play, at, found) VALUES (?, ?, ?)", (code, (day or self.day) + "T06:00:00+00:00", found))

    def test_yesterday_is_judged_once_each_morning_and_a_short_search_runs_again(self):
        self.searched(self.short, 2)
        self.searched(self.fine, 10)
        self.sql("INSERT INTO pb_ticks (name, last) VALUES (?, ?)", ("err:search:" + self.stopped, self.day + "T10:43:37+00:00 BudgetBlocked: Today's Brave share is used · next search tomorrow"))
        self.assertIsNone(goals.check(server, now=self.now.replace(hour=2)))  # before 09:00 in India: not yet
        out = goals.check(server, now=self.now)
        self.assertEqual(out[self.fine]["issues"], [])
        self.assertTrue(out[self.fine]["on_track"])
        short = out[self.short]["issues"][0]
        self.assertEqual((short["what"], short["you"]), ("Found 2 of 10", False))
        self.assertTrue(short["fix"].startswith("Searching again today"))
        self.assertEqual([r["code"] for r in self.sql("SELECT code FROM pb_search_now")], [self.short])  # run again by itself
        stopped = out[self.stopped]["issues"][0]
        self.assertEqual(stopped["what"], "Found 0 of 10")
        self.assertIn("Today's Brave share is used", stopped["why"])
        self.assertTrue(stopped["you"])
        self.assertIsNone(goals.check(server, now=self.now + timedelta(hours=3)))  # once a day
        with closing(server.connect()) as db:
            lines = goals.needs_you(db, server.run)
            import autonomy
            self.assertTrue(any(l.startswith(self.stopped + ": Found 0 of 10") for l in autonomy.blockers(db, server.run)))
            import playbook
            self.assertEqual(playbook.snapshot(db, server.run)["goals"]["day"], self.day)
        self.assertEqual(len(lines), 1)  # the short search is being fixed by the agent: not a Needs-you line

    def test_short_three_days_running_asks_a_person_to_widen_the_brief(self):
        for d in ("2026-12-02", "2026-12-03"):
            self.sql("INSERT INTO pb_goal_check (day, code, result) VALUES (?, ?, ?)", (d, self.short, json.dumps({"short": True, "issues": []})))
        self.searched(self.short, 1)
        issue = goals.check(server, now=self.now)[self.short]["issues"][0]
        self.assertTrue(issue["you"])
        self.assertIn("3 days running", issue["why"])
        self.assertEqual(issue["ask"], "Add words or countries to the play's brief")
        self.assertEqual(self.sql("SELECT code FROM pb_search_now"), [])

    def test_few_replies_and_a_yes_without_a_meeting(self):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "KNR Constructions", "contact_name": "S Reddy", "email": "s@knr.example", "country": "India"}, server.log_event)
            play_engine.link(db, server.run, lead["id"], self.fine, "search")
        self.sql("UPDATE leads SET review_decision='active' WHERE id=?", (lead["id"],))
        old = (self.now - timedelta(days=3)).isoformat()
        self.sql("""INSERT INTO pb_replies (id, seller_id, lead_id, sender, subject, preview, received_at, kind, reason, bounce, created_at)
                    VALUES ('r1', 1, ?, 's@knr.example', 'Re', 'Yes, call me', ?, 'positive', 'wants a call', 0, ?)""", (lead["id"], old, old))
        with patch("playbook.play_links", return_value={"play_stats": {self.fine: {"sent": 70, "replies": 1}}, "lead_plays": {lead["id"]: self.fine}}):
            out = goals.check(server, now=self.now)[self.fine]
        whats = [i["what"] for i in out["issues"]]
        self.assertEqual(whats, ["1.4% replies from 70 emails", "1 person said yes, no meeting yet"])
        self.assertTrue(all(i["you"] for i in out["issues"]))
        self.sql("INSERT INTO growth_leads (lead_id, service, stage, owner, room_notes, updated_at) VALUES (?, 'rebar', 'meeting', '', '', ?)", (lead["id"], self.now.isoformat()))
        self.sql("DELETE FROM pb_goal_check")
        self.sql("DELETE FROM pb_ticks WHERE name='goal_check'")
        with patch("playbook.play_links", return_value={"play_stats": {self.fine: {"sent": 20, "replies": 1}}, "lead_plays": {lead["id"]: self.fine}}):
            out = goals.check(server, now=self.now)[self.fine]
        self.assertEqual((out["issues"], out["meetings"]), ([], 1))  # the meeting is booked; 20 emails are too few to judge


if __name__ == "__main__":
    unittest.main()

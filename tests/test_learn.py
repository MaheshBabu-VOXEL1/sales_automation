import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import growth
import learn
import play_engine
import playbook
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class LearnTest(unittest.TestCase):
    """The dashboard learns: each play's funnel and verdict, what worked, and changes you apply."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db")]
        for p in self.patches:
            p.start()
        server.init_db()
        with closing(server.connect()) as db, db:
            play_engine.save_brief(db, server.run, "R2", {"roles": ["BIM Manager", "Site Engineer"]})
        self.n = 0

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def person(self, title, replied=None, days_ago=10, play="R2"):
        self.n += 1
        at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
        with closing(server.connect()) as db, db:
            l = growth.add_company(db, server.run, {"service": "rebar", "company": f"Co {self.n}", "contact_name": f"P {self.n}", "contact_title": title,
                                                    "email": f"p{self.n}@co{self.n}.example", "country": "India"}, server.log_event)
            play_engine.link(db, server.run, l["id"], play, "search")
            server.run(db, """INSERT INTO growth_items (service, kind, title, body, state, label, channel, lead_id, revision, created_at, updated_at)
                              VALUES ('rebar', 'outreach', 'Hi', 'Hello', 'done', 'First contact', 'Email', ?, 1, ?, ?)""", (l["id"], at, at))
            if replied:
                server.run(db, """INSERT INTO pb_replies (id, seller_id, lead_id, sender, subject, preview, received_at, kind, reason, bounce, created_at)
                                  VALUES (?, 1, ?, 'x', 'Re', 'ok', ?, ?, '', 0, ?)""", (f"r{self.n}", l["id"], at, replied, at))
        return l

    def learned(self):
        with closing(server.connect()) as db:
            return learn.summary(db, server.run, playbook.play_links(db, server.run)["lead_plays"])

    def refresh(self):
        with closing(server.connect()) as db, db:
            return learn.refresh(db, server.run, playbook.play_links(db, server.run)["lead_plays"])

    def test_a_play_is_not_judged_before_thirty_emails(self):
        for _ in range(10):
            self.person("BIM Manager")
        r = self.learned()["plays"]["R2"]
        self.assertEqual(r["verdict"], "early")
        self.assertIn("10 of 30", r["verdict_text"])
        self.assertEqual(r["leak"], "")
        self.assertEqual(self.refresh(), 0)

    def test_funnel_verdict_and_which_job_title_replies(self):
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 4 else None)
        for _ in range(15):
            self.person("BIM Manager")
        r = self.learned()["plays"]["R2"]
        self.assertEqual([s["n"] for s in r["funnel"]][:5], [35, 35, 35, 4, 4])
        self.assertEqual(r["verdict"], "working")
        roles = {g["name"]: g for g in r["by_role"]}
        self.assertEqual((roles["Site Engineer"]["rate"], roles["BIM Manager"]["rate"]), (20.0, 0.0))

    def test_a_suggestion_is_applied_to_the_play_and_shows_how_it_did_since(self):
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 4 else None)
        for _ in range(15):
            self.person("BIM Manager")
        self.assertGreaterEqual(self.refresh(), 1)
        s = next(x for x in self.learned()["suggestions"] if x["kind"] == "drop_role")
        self.assertIn("BIM Manager", s["text"])
        with closing(server.connect()) as db, db:
            learn.decide(db, server.run, s["id"], "apply", playbook.play_links(db, server.run)["lead_plays"])
            self.assertEqual(play_engine.briefs(db, server.run)["R2"]["roles"], ["Site Engineer"])  # the play itself changed
        self.person("Site Engineer", "positive", days_ago=-1)
        applied = next(x for x in self.learned()["suggestions"] if x["id"] == s["id"])
        self.assertEqual((applied["status"], applied["before"], applied["after_sent"], applied["after"]), ("applied", 11.4, 1, 100.0))
        self.refresh()
        self.assertEqual(len([x for x in self.learned()["suggestions"] if x["kind"] == "drop_role"]), 1)  # a decided suggestion does not come back
        self.assertIn("don't become meetings", next(x for x in self.learned()["suggestions"] if x["kind"] == "leak")["text"])  # 5 positive replies, no meeting yet

    def test_a_play_that_does_not_work_is_suggested_for_pause_and_ignore_keeps_it_away(self):
        for _ in range(60):
            self.person("BIM Manager")
        r = self.learned()["plays"]["R2"]
        self.assertEqual(r["verdict"], "not_working")
        self.assertIn("nobody replies", r["leak"])
        self.refresh()
        s = next(x for x in self.learned()["suggestions"] if x["kind"] == "pause")
        with closing(server.connect()) as db, db:
            learn.decide(db, server.run, s["id"], "ignore", {})
            self.assertEqual(server.run(db, "SELECT status FROM plays WHERE code='R2'").fetchone()["status"], "live")
        self.assertNotIn(s["id"], [x["id"] for x in self.learned()["suggestions"]])
        self.refresh()
        self.assertFalse([x for x in self.learned()["suggestions"] if x["kind"] == "pause"])

    def test_a_slow_answer_to_a_yes_is_flagged(self):
        import sellers
        for k in range(3):
            l = self.person("Site Engineer", "positive", days_ago=3)
            with closing(server.connect()) as db, db:
                server.run(db, "INSERT INTO pb_answers (id, seller_id, lead_id, sent_at) VALUES (?, 1, ?, ?)",
                           (f"a{k}", l["id"], (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()))  # answered a day later
        r = self.learned()["plays"]["R2"]
        self.assertEqual((r["n"]["answered"], r["n"]["answer_hours"]), (3, 24.0))
        self.refresh()
        self.assertIn("waits 24 hours", next(x for x in self.learned()["suggestions"] if x["kind"] == "speed")["text"])

    def week_later(self):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE pb_ticks SET last=? WHERE name='learn'", ((datetime.now(timezone.utc) - timedelta(days=8)).isoformat(),))
        return learn.weekly(server)

    def roles(self):
        with closing(server.connect()) as db:
            return play_engine.briefs(db, server.run)["R2"]["roles"]

    def approve_drop(self):
        with closing(server.connect()) as db, db:
            s = next(x for x in self.learned()["suggestions"] if x["kind"] == "drop_role")
            learn.decide(db, server.run, s["id"], "apply", playbook.play_links(db, server.run)["lead_plays"])

    def test_a_drop_waits_for_your_approval_and_can_be_undone(self):
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 4 else None)
        for _ in range(15):
            self.person("BIM Manager")
        learn.weekly(server)
        self.assertEqual(self.roles(), ["BIM Manager", "Site Engineer"])  # nothing changes until someone approves
        s = next(x for x in self.learned()["suggestions"] if x["kind"] == "drop_role")
        self.assertEqual(s["status"], "open")
        import autonomy
        with closing(server.connect()) as db:
            self.assertIn("R2: drop BIM Manager? · approve in the play's Recommended changes", autonomy.blockers(db, server.run))
        self.approve_drop()
        self.assertEqual(self.roles(), ["Site Engineer"])
        with closing(server.connect()) as db, db:
            learn.decide(db, server.run, s["id"], "undo", {})  # the Undo button
        self.assertEqual(self.roles(), ["Site Engineer", "BIM Manager"])
        self.assertEqual(next(x for x in self.learned()["suggestions"] if x["id"] == s["id"])["status"], "undone")

    def test_a_change_that_makes_replies_fall_is_undone_by_the_agent(self):
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 4 else None)
        for _ in range(15):
            self.person("BIM Manager")
        learn.weekly(server)
        self.approve_drop()  # drops BIM Manager; 11.4% replies before
        for _ in range(20):
            self.person("Site Engineer", days_ago=-1)  # 20 emails since, no replies
        self.week_later()
        self.assertEqual(self.roles(), ["Site Engineer", "BIM Manager"])  # put back
        s = next(x for x in self.learned()["suggestions"] if x["kind"] == "drop_role")
        self.assertEqual(s["status"], "undone")
        self.assertIn("replies fell from 11.4% to 0", s["outcome"])

    def test_a_change_that_helps_is_kept(self):
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 4 else None)
        for _ in range(15):
            self.person("BIM Manager")
        learn.weekly(server)
        self.approve_drop()
        for k in range(20):
            self.person("Site Engineer", "positive" if k < 5 else None, days_ago=-1)  # 25% since
        self.week_later()
        s = next(x for x in self.learned()["suggestions"] if x["kind"] == "drop_role")
        self.assertEqual((s["status"], self.roles()), ("applied", ["Site Engineer"]))
        self.assertTrue(s["outcome"].startswith("Kept: replies 11.4% before, 25.0%"))

    def test_the_review_runs_once_a_week(self):
        for _ in range(60):
            self.person("BIM Manager")
        self.assertGreater(learn.weekly(server), 0)
        with closing(server.connect()) as db, db:
            server.run(db, "DELETE FROM pb_suggestions")
        self.assertEqual(learn.weekly(server), 0)  # not again within the week


if __name__ == "__main__":
    unittest.main()

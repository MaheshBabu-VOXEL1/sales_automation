import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import engagers
import play_engine
import server
import sellers

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class EngagersTest(unittest.TestCase):
    """People who comment on our posts become leads to review, on the post's play (sir, 29 Nov)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.p = patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db")
        self.p.start()
        server.init_db()
        with closing(server.connect()) as db, db:
            server.run(db, """INSERT INTO own_posts (id, service, title, plan, state, results, created_at, updated_at)
                              VALUES ('p1', 'rebar', 'Rebar schedules from day one', '{}', 'done', ?, '2026-11-20', '2026-11-20')""",
                       (json.dumps({"facebook": {"state": "sent", "id": "111_222"}, "instagram": {"state": "sent", "id": "999"}}),))
            play_engine.set_post_play(db, server.run, "p1", "R1")
            sellers.add(db, server.run, {"name": "Mirah Sen", "email": "mirah.s@voxel1.ai"})

    def tearDown(self):
        self.p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def read(self, platform, rid):
        return {"facebook": [{"id": "facebook/55", "name": "K Aravind", "text": "We need this for our second tower", "at": "", "link": "https://www.facebook.com/1", "author": "55"},
                             {"id": "facebook/0", "name": "Voxel1", "text": "Thanks!", "at": "", "link": "", "author": "PAGEID"},
                             {"id": "facebook/77", "name": "Mirah Sen", "text": "Great post", "at": "", "link": "", "author": "77"}],
                "instagram": [{"id": "instagram/site_eng", "name": "site_eng", "text": "How fast?", "at": "", "link": "https://www.instagram.com/site_eng/", "author": "site_eng"}]}[platform]

    def test_commenters_become_leads_to_review_on_the_posts_play(self):
        with patch.dict(os.environ, {"FACEBOOK_PAGE_ID": "PAGEID"}):
            self.assertEqual(engagers.collect(server, read=self.read, force=True), 1)  # not our Page, not our team, not a username
            self.assertEqual(engagers.collect(server, read=self.read, force=True), 0)  # once only
        with closing(server.connect()) as db:
            leads = [dict(r) for r in server.run(db, "SELECT * FROM leads ORDER BY id").fetchall()]
            plays = {r["lead_id"]: (r["play"], r["source"]) for r in server.run(db, "SELECT * FROM pb_lead_play").fetchall()}
        self.assertEqual([l["contact_name"] for l in leads], ["K Aravind"])
        self.assertTrue(all(l["source_id"].startswith("post/") and l["review_decision"] == "active" for l in leads))  # waiting for your review
        self.assertIn("We need this for our second tower", leads[0]["match_reason"])
        self.assertEqual(plays[leads[0]["id"]], ("R1", "post"))

    def test_it_reads_comments_at_most_every_30_minutes(self):
        calls = []
        engagers.collect(server, read=lambda p, r: calls.append(p) or [])
        engagers.collect(server, read=lambda p, r: calls.append(p) or [])
        self.assertEqual(sorted(calls), ["facebook", "instagram"])


if __name__ == "__main__":
    unittest.main()

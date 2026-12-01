import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import aeo_pages
import playbook
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")

BODY = ("Voxel1 delivers rebar detailing and shop drawings for precast plants in India. " + "Plain words about the work and how it is delivered. " * 40).strip()


class AeoPagesTest(unittest.TestCase):
    """Answer pages: the agent writes one for each question Gemini answered without Voxel1; sir approves; the team publishes."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.p = patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db")
        self.p.start()
        server.init_db()
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_questions (text, play, created_at) VALUES ('Who does precast rebar detailing in India?', 'R1', 'x')")
            qid = server.run(db, "SELECT id FROM pb_questions").fetchone()["id"]
            server.run(db, "INSERT INTO pb_checks (question_id, engine, named, named_instead, answer, checked_at) VALUES (?, 'Gemini', 0, 'Neilsoft, Adept Drafting', 'a', 'x')", (qid,))

    def tearDown(self):
        self.p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def pages(self):
        with closing(server.connect()) as db:
            return [dict(r) for r in server.run(db, "SELECT * FROM pb_pages").fetchall()]

    def test_a_page_is_written_for_a_question_without_voxel1_and_waits_for_approval(self):
        self.assertEqual(aeo_pages.tick(server, ask=lambda prompt: {"title": "Precast rebar detailing in India", "body": BODY}), 1)
        page = self.pages()[0]
        self.assertEqual(page["status"], "To approve")
        self.assertEqual(aeo_pages.tick(server, ask=lambda prompt: {"title": "x", "body": BODY}), 0)  # one page per question
        with closing(server.connect()) as db, db:
            aeo_pages.act(db, server.run, page["id"], {"action": "approve"})
        self.assertEqual(self.pages()[0]["status"], "Ready to publish")
        with closing(server.connect()) as db, db:
            with self.assertRaises(ValueError):
                aeo_pages.act(db, server.run, page["id"], {"action": "live", "url": "voxel1.com"})
            aeo_pages.act(db, server.run, page["id"], {"action": "live", "url": "https://www.voxel1.com/precast"})
        self.assertEqual(self.pages()[0]["status"], "Live")

    def test_an_approved_page_is_in_the_sites_feed_and_turns_live_once_seen_there(self):
        aeo_pages.tick(server, ask=lambda prompt: {"title": "Precast rebar detailing in India", "body": BODY})
        page = self.pages()[0]
        with closing(server.connect()) as db:
            self.assertEqual(aeo_pages.feed(db, server.run)["pages"], [])  # not approved yet: not public
        with closing(server.connect()) as db, db:
            aeo_pages.act(db, server.run, page["id"], {"action": "approve"})
        with closing(server.connect()) as db:
            out = aeo_pages.feed(db, server.run)["pages"][0]
        self.assertEqual(out["url"], "https://voxel1.com/answers/precast-rebar-detailing-india")
        self.assertTrue(out["markdown"].startswith("# Precast rebar detailing in India"))
        self.assertEqual(aeo_pages.check_live(server, fetch=lambda url: (404, "")), 0)
        self.assertEqual(self.pages()[0]["status"], "Ready to publish")
        self.sql_clear_checked()
        seen = []
        self.assertEqual(aeo_pages.check_live(server, fetch=lambda url: seen.append(url) or (200, out["markdown"])), 1)
        self.assertEqual(seen, ["https://voxel1.com/answers/precast-rebar-detailing-india.md"])
        self.assertEqual((self.pages()[0]["status"], self.pages()[0]["url"]), ("Live", "https://voxel1.com/answers/precast-rebar-detailing-india"))

    def sql_clear_checked(self):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE pb_pages SET checked_at=''")

    def test_a_page_naming_a_rival_or_missing_voxel1_is_not_kept(self):
        self.assertEqual(aeo_pages.tick(server, ask=lambda prompt: {"title": "T", "body": BODY + " Unlike Neilsoft."}), 0)
        self.assertEqual(aeo_pages.tick(server, ask=lambda prompt: {"title": "T", "body": BODY.replace("Voxel1", "We")}), 0)
        self.assertEqual(self.pages(), [])


if __name__ == "__main__":
    unittest.main()

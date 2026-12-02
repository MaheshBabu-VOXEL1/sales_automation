import datetime
import os
import sqlite3
import unittest
from contextlib import contextmanager
from unittest import mock

import playbook
import web_watch

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


class FakeServer:
    """The bits of server.py the watch uses, over one in-memory database."""
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        for sql in ("CREATE TABLE leads (company TEXT, status TEXT, review_decision TEXT, discovered_at TEXT, review_reason TEXT, phone TEXT, contact_phone TEXT, id INTEGER)",
                    "CREATE TABLE outlook_queue (recipient TEXT, subject TEXT, service TEXT, state TEXT, attempted_at TEXT, created_at TEXT)",
                    "CREATE TABLE own_posts (title TEXT, state TEXT, updated_at TEXT)", "CREATE TABLE growth_items (id INTEGER PRIMARY KEY, state TEXT)"):
            self.db.execute(sql)
        playbook.init(self.db, self.run, "INTEGER")
        playbook.account_action(self.db, self.run, "R1", {"add": "PSP Projects", "city": "Ahmedabad"})
        web_watch.init(self.db, self.run, "INTEGER")

    @staticmethod
    def run(db, sql, values=()):
        return db.execute(sql, values)

    @contextmanager
    def connect(self):
        yield self.db


MORNING = datetime.datetime(2026, 11, 30, 3, 0, tzinfo=datetime.timezone.utc)  # 08:30 IST


def brave(title, url, desc=""):
    return {"web": {"results": [{"title": title, "url": url, "description": desc, "meta_url": {"hostname": "example.com"}}]}}


class WebWatchTests(unittest.TestCase):
    def setUp(self):
        self.s = FakeServer()

    def test_without_gemini_only_results_naming_the_account_are_kept(self):
        def search(q):
            if "PSP Projects" in q:
                return brave("PSP Projects wins Rs 900 crore precast order", "https://example.com/psp", "PSP Projects bags order")
            return brave("Top 10 precast tips", "https://example.com/tips")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            out = web_watch.run_watch(self.s, search=search, now=MORNING)
        feed = playbook.feed(self.s.db, self.s.run)
        whats = [f["what"] for f in feed]
        self.assertIn("PSP Projects wins Rs 900 crore precast order", whats)
        psp = next(f for f in feed if f["what"].startswith("PSP"))
        self.assertEqual((psp["icon"], psp["url"]), ("tender", "https://example.com/psp"))
        self.assertGreaterEqual(out["saved"], 1)

    def test_gemini_judges_and_writes_the_so_what(self):
        def search(q):
            return brave(f"Result for {q[:20]}", f"https://example.com/{abs(hash(q))}")
        ask = lambda prompt: {"keep": [{"i": 0, "kind": "job", "so_what": "They are hiring detailers: offer per-tonne detailing."}]}
        out = web_watch.run_watch(self.s, search=search, ask=ask, now=MORNING)
        self.assertEqual(out["saved"], 1)
        item = next(f for f in playbook.feed(self.s.db, self.s.run) if f.get("url"))
        self.assertEqual((item["icon"], item["so_what"]), ("job", "They are hiring detailers: offer per-tonne detailing."))

    def test_a_launch_in_the_news_suggests_its_developer_as_a_named_account(self):
        # Sir, 1 Dec: V1 had one named account, so nobody to find. Launches in the news now suggest companies for his Approve.
        db, run = self.s.db, self.s.run
        playbook.add_named_account(db, run, {"add": "Navanaami"})
        playbook.set_rule(db, run, {"key": "watch_searches", "value": "60"})

        def search(q):
            if "new residential project launch Hyderabad" in q:
                return brave("Aparna launches Zenon towers in Gachibowli", "https://example.com/aparna", "Aparna Constructions launched")
            return {"web": {"results": []}}

        def ask(prompt):
            return {"keep": [{"i": 0, "kind": "news", "so_what": "A new launch: write to the MD.", "developer": "Aparna Constructions", "project": "Zenon", "city": "Hyderabad"}]}
        out = web_watch.run_watch(self.s, search=search, ask=ask, now=MORNING)
        self.assertEqual(out["suggested"], 1)
        hit = next(a for a in playbook.named_accounts(db, run) if a["name"] == "Aparna Constructions")
        self.assertEqual((hit["state"], hit["source"], hit["city"]), ("suggested", "news", "Hyderabad"))
        self.assertIn("Launch: Zenon, Hyderabad", hit["note"])
        # Removed once, never suggested again.
        playbook.remove_account(db, run, hit["play"], "Aparna Constructions")
        self.assertFalse(playbook.suggest_named_account(db, run, "Aparna Constructions", "Hyderabad", "again"))
        # When the news check cannot run, the reason is kept for the Named accounts page.
        with mock.patch.dict(os.environ, {"BRAVE_SEARCH_API_KEY": ""}):
            web_watch.run_watch(self.s, force=True, now=MORNING)
        self.assertIn("BRAVE_SEARCH_API_KEY", playbook._watch_state(db, run)["skip"])

    def test_once_a_day_after_seven_and_respects_the_switch_and_cap(self):
        calls = []
        def search(q):
            calls.append(q)
            return {}
        self.assertEqual(web_watch.run_watch(self.s, search=search, now=MORNING - datetime.timedelta(hours=3)), {"skipped": "Already checked today."})
        playbook.set_rule(self.s.db, self.s.run, {"key": "watch_searches", "value": "3"})
        web_watch.run_watch(self.s, search=search, now=MORNING)
        self.assertEqual(len(calls), 3)
        self.assertEqual(web_watch.run_watch(self.s, search=search, now=MORNING), {"skipped": "Already checked today."})
        web_watch.run_watch(self.s, search=search, now=MORNING + datetime.timedelta(days=1))
        self.assertEqual(len(calls), 6)
        self.assertNotEqual(calls[:3], calls[3:])  # accounts and topics take turns
        playbook.set_rule(self.s.db, self.s.run, {"key": "web_watch", "on": False})
        self.assertIn("switched off", web_watch.run_watch(self.s, search=search, force=True, now=MORNING)["skipped"])

    def test_a_find_is_saved_once(self):
        search = lambda q: brave("Gaurs Group expands precast plant", "https://example.com/gaurs", "Gaurs Group")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            web_watch.run_watch(self.s, search=search, now=MORNING)
            web_watch.run_watch(self.s, search=search, force=True, now=MORNING)
        self.assertEqual(self.s.run(self.s.db, "SELECT COUNT(*) AS n FROM pb_watch WHERE url='https://example.com/gaurs'").fetchone()["n"], 1)


if __name__ == "__main__":
    unittest.main()

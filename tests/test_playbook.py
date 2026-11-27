import os
import sqlite3
import unittest
from unittest import mock

import playbook


def run(db, statement, values=()):
    return db.execute(statement, values)


class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        run(self.db, "CREATE TABLE leads (company TEXT, status TEXT, review_decision TEXT, discovered_at TEXT)")
        run(self.db, "CREATE TABLE outlook_queue (recipient TEXT, subject TEXT, service TEXT, state TEXT, attempted_at TEXT, created_at TEXT)")
        run(self.db, "CREATE TABLE own_posts (title TEXT, state TEXT, updated_at TEXT)")
        playbook.init(self.db, run, "INTEGER")

    def test_seeds_plays_once_and_marks_accounts_found_in_leads(self):
        playbook.init(self.db, run, "INTEGER")
        run(self.db, "INSERT INTO leads VALUES ('PSP Projects', 'new', 'active', '2026-11-27T05:00:00')")
        plays = playbook.plays(self.db, run)
        self.assertEqual(len(plays), len(playbook.SEED))
        r1 = next(p for p in plays if p["code"] == "R1")
        self.assertEqual(next(a for a in r1["accounts"] if a["name"] == "PSP Projects")["stage"], "In Leads")
        self.assertEqual(next(a for a in r1["accounts"] if a["name"] == "Sobha")["stage"], "Not found yet")

    def test_feed_mixes_sent_posts_leads_and_notes_newest_first(self):
        run(self.db, "INSERT INTO outlook_queue VALUES ('a@x.com', 'Hello', 'rebar', 'accepted', '2026-11-27T08:00:00', '2026-11-27T07:00:00')")
        run(self.db, "INSERT INTO outlook_queue VALUES ('b@x.com', 'Queued', 'rebar', 'queued', '', '2026-11-27T09:00:00')")
        run(self.db, "INSERT INTO own_posts VALUES ('Rebar post', 'done', '2026-11-26T10:00:00')")
        run(self.db, "INSERT INTO playbook_notes (kind, text, play, created_at) VALUES ('heard', 'Gaurs detailer is slow', 'R1', '2026-11-27T09:30:00')")
        feed = playbook.feed(self.db, run)
        whats = [f["what"] for f in feed]
        self.assertNotIn("Email sent: Queued", whats)
        self.assertLess(whats.index("Gaurs detailer is slow"), whats.index("Email sent: Hello"))
        self.assertIn("Posted: Rebar post", whats)
        self.assertEqual(feed[0]["detail"], "Heard · not confirmed · R1")

    def test_chat_without_key_saves_message_and_says_so(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            out = playbook.chat(self.db, run, {"text": "Pause R2"}, {"emails": 0, "posts": 0})
        self.assertEqual([m["role"] for m in out["messages"]], ["you", "agent"])
        self.assertIn("GEMINI_API_KEY", out["messages"][-1]["text"])
        self.assertEqual(next(p for p in out["plays"] if p["code"] == "R2")["status"], "live")

    def test_chat_applies_only_allowed_actions(self):
        answer = {"reply": "Paused R2 and noted it.", "actions": [
            {"type": "pause_play", "play": "R2"},
            {"type": "note", "kind": "heard", "text": "Al Fanar is unhappy", "play": "R1"},
            {"type": "add_account", "play": "R2", "company": "Afcons", "city": "Mumbai"},
            {"type": "pause_play", "play": "ZZ"},
            {"type": "send_email", "to": "x@y.com"},
        ]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "Pause R2, heard Al Fanar is unhappy, add Afcons"}, {"emails": 1, "posts": 0}, ask=lambda prompt: answer)
        r2 = next(p for p in out["plays"] if p["code"] == "R2")
        self.assertEqual(r2["status"], "paused")
        self.assertIn("Afcons", [a["name"] for a in r2["accounts"]])
        self.assertEqual(out["feed"][0]["what"], "Al Fanar is unhappy")
        self.assertEqual(out["messages"][-1]["text"], "Paused R2 and noted it.")

    def test_chat_rejects_empty_or_long_messages(self):
        for text in ("", "   ", "x" * 1001, None):
            with self.assertRaises(ValueError):
                playbook.chat(self.db, run, {"text": text}, {})

    def test_gemini_failure_keeps_the_message(self):
        def broken(prompt):
            raise ValueError("bad json")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "How is R1?"}, {}, ask=broken)
        self.assertIn("couldn't reach Gemini", out["messages"][-1]["text"])


class RulesAndNotesTests(PlaybookTests):
    def test_rules_seeded_and_agent_rule_changes_at_once(self):
        rules = {r["key"]: r for r in playbook.rules(self.db, run)}
        self.assertEqual(rules["free_poc"]["value"], "Allowed")
        out = playbook.set_rule(self.db, run, {"key": "ad_spend", "value": "Only ads you approve · cap 10,000 a week"})
        rule = next(r for r in out["rules"] if r["key"] == "ad_spend")
        self.assertEqual(rule["value"], "Only ads you approve · cap 10,000 a week")
        self.assertEqual(out["feed"][0]["what"], "Rule changed: Ad spend → Only ads you approve · cap 10,000 a week")

    def test_code_rule_is_a_change_request(self):
        out = playbook.set_rule(self.db, run, {"key": "posts", "value": "At most 3 a day"})
        rule = next(r for r in out["rules"] if r["key"] == "posts")
        self.assertEqual(rule["value"], "At most 4 a day, 2 hours apart, offerings mixed")
        self.assertEqual(rule["asked"], "At most 3 a day")
        self.assertIn("needs a code change", out["feed"][0]["what"])

    def test_bad_rule_or_note_is_refused(self):
        for payload in ({"key": "nope", "value": "x"}, {"key": "posts", "value": ""}, {"key": "posts", "value": "x" * 301}):
            with self.assertRaises(ValueError):
                playbook.set_rule(self.db, run, payload)
        with self.assertRaises(ValueError):
            playbook.add_note(self.db, run, {"kind": "gossip", "text": "x"})

    def test_note_from_add(self):
        out = playbook.add_note(self.db, run, {"kind": "heard", "text": "Gaurs is opening a second plant", "play": "r1"})
        self.assertEqual(out["feed"][0]["detail"], "Heard · not confirmed · R1")

    def test_steps_say_what_runs_today(self):
        steps = playbook.snapshot(self.db, run)["steps"]
        live = {st["title"]: st["live"] for ph in steps for st in ph["steps"]}
        self.assertEqual(live["First email"], 1)
        self.assertEqual(live["Warm up with ads"], 0)


if __name__ == "__main__":
    unittest.main()

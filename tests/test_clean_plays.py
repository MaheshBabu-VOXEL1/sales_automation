import os
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import play_engine
import playbook
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


class CleanPlaysTest(unittest.TestCase):
    """Plays are planned (sir, 28 Nov): a card, a status, chosen named accounts; every old account cleared once."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False)]
        for p in self.patches:
            p.start()
        server.init_db()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass  # Windows keeps the SQLite file open a moment longer

    def play(self, db, code):
        return next(p for p in playbook.plays(db, server.run) if p["code"] == code)

    def test_every_named_account_is_cleared_once(self):
        with closing(server.connect()) as db, db:
            server.run(db, "DELETE FROM pb_migrations")
            server.run(db, "UPDATE plays SET accounts_json=? WHERE code='R1'", (json.dumps([["My Home (Grava plant)", "Hyderabad"]]),))
        server.init_db()  # the next start clears them
        with closing(server.connect()) as db, db:
            self.assertEqual(self.play(db, "R1")["accounts"], [])
            playbook.account_action(db, server.run, "R1", {"add": "PSP Projects"})
        server.init_db()  # and never again
        with closing(server.connect()) as db:
            self.assertEqual([a["name"] for a in self.play(db, "R1")["accounts"]], ["PSP Projects"])

    def test_the_whole_playbook_is_deleted_once_and_a_real_database_starts_empty(self):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "Kept Co", "email": "k@kept.example"}, server.log_event)
            play_engine.link(db, server.run, lead["id"], "R2", "search")
            server.run(db, "DELETE FROM pb_migrations WHERE key='fresh_playbook'")
        with patch.dict(os.environ, {"VOXEL1_SAMPLE_PLAYS": "0"}):
            server.init_db()  # the next start deletes every play
            with closing(server.connect()) as db:
                self.assertEqual(playbook.plays(db, server.run), [])
                self.assertEqual(server.run(db, "SELECT COUNT(*) AS n FROM pb_lead_play").fetchone()["n"], 0)
                self.assertEqual(server.run(db, "SELECT COUNT(*) AS n FROM leads WHERE id=?", (lead["id"],)).fetchone()["n"], 1)  # leads stay
            with closing(server.connect()) as db, db:
                playbook.add_play(db, server.run, {"name": "Fresh play", "offering": "Rebar Studio"})
            server.init_db()  # and never again: new plays stay
            with closing(server.connect()) as db:
                self.assertEqual([p["name"] for p in playbook.plays(db, server.run)], ["Fresh play"])

    def test_accounts_are_added_approved_or_suggested_and_removed(self):
        with closing(server.connect()) as db, db:
            code = playbook.add_play(db, server.run, {"name": "Pune facility owners", "offering": "VITALS", "offer": "Free POC on one building",
                                                       "who": "Facility heads", "accounts": ["Panchshil", "Kolte Patil"]})
            p = self.play(db, code)
            self.assertEqual(p["status"], "draft")
            self.assertEqual([(a["name"], a["source"], a["state"], a["stage"]) for a in p["accounts"]],
                             [("Panchshil", "agent", "suggested", "Suggested"), ("Kolte Patil", "agent", "suggested", "Suggested")])
            self.assertNotIn("panchshil", next(r for r in playbook._play_rows(db, server.run) if r["code"] == code)["names"])
            playbook.account_action(db, server.run, code, {"approve": "Panchshil"})
            playbook.account_action(db, server.run, code, {"add": "Amanora", "city": "Pune"})
            playbook.account_action(db, server.run, code, {"remove": "Kolte"})
            p = self.play(db, code)
            self.assertEqual([(a["name"], a["source"], a["state"]) for a in p["accounts"]], [("Panchshil", "agent", "approved"), ("Amanora", "you", "approved")])
            with self.assertRaises(LookupError):
                playbook.account_action(db, server.run, code, {"approve": "Nobody"})

    def test_a_draft_starts_only_with_a_card_and_does_not_search(self):
        with closing(server.connect()) as db, db:
            code = playbook.add_play(db, server.run, {"name": "Test market", "offering": "Rebar Studio"})
            self.assertNotIn(code, play_engine.rotation(db, server.run)["today"] + [x["code"] for x in play_engine.rotation(db, server.run)["next"]])
            with patch.object(playbook, "ask_gemini", return_value={"who": "Plant heads at precast factories."}):
                playbook.set_status(db, server.run, code, "live")  # no "who buys" yet: the agent writes it
            self.assertEqual((self.play(db, code)["status"], self.play(db, code)["who"]), ("live", "Plant heads at precast factories"))
            other = playbook.add_play(db, server.run, {"name": "Second market", "offering": "Rebar Studio"})
            with patch.object(playbook, "ask_gemini", side_effect=OSError("no model")):
                playbook.set_status(db, server.run, other, "live")
            self.assertTrue(self.play(db, other)["who"])
            playbook.set_status(db, server.run, code, "paused")
            run_sql = server.run
            run_sql(db, "UPDATE plays SET status='draft' WHERE code=?", (code,))
            playbook.edit_play(db, server.run, code, {"who": "Precast plant heads", "trigger": "New plant lines", "proof": "Hyderabad test", "offer": "Free POC on one element"})
            playbook.set_status(db, server.run, code, "live")
            p = self.play(db, code)
            self.assertEqual((p["status"], p["who"], p["trigger"], p["proof"], p["offer"]), ("live", "Precast plant heads", "New plant lines", "Hyderabad test", "Free POC on one element"))
            with self.assertRaises(ValueError):
                playbook.edit_play(db, server.run, code, {"offering": "Nothing"})

    def test_named_accounts_live_on_the_owner_play_which_sends_from_your_mailbox(self):
        import sellers
        with closing(server.connect()) as db, db:
            self.assertEqual(playbook.owner_play(db, server.run), "")
            playbook.add_named_account(db, server.run, {"add": "Sobha Limited", "city": "Bengaluru"})
            code = playbook.owner_play(db, server.run)
            p = self.play(db, code)
            self.assertEqual((p["kind"], p["status"]), ("owner", "draft"))
            self.assertEqual(play_engine.briefs(db, server.run)[code]["roles"][:2], ["Managing Director", "CEO"])
            self.assertEqual([(a["name"], a["play"], a["owner"]) for a in playbook.named_accounts(db, server.run)], [("Sobha Limited", code, True)])
            playbook.add_named_account(db, server.run, {"add": "Prestige Group"})
            self.assertEqual(playbook.owner_play(db, server.run), code)  # one owner play
            m = sellers.add(db, server.run, {"name": "Mirah Sen", "email": "mirah.s@voxel1.ai"})
            sellers.assign(db, server.run, code, m["id"])  # a seller may run it too (sir, 1 Dec: V1 to Risha)
            self.assertEqual(sellers.play_sellers(db, server.run)[code], m["id"])
            playbook.set_status(db, server.run, code, "live")

    def test_retiring_a_play_moves_its_leads(self):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "Old Co", "email": "a@old.example", "country": "India"}, server.log_event)
            play_engine.link(db, server.run, lead["id"], "R3", "search")
            playbook.set_status(db, server.run, "R3", "retired", "R1")
            links = playbook.play_links(db, server.run)
            self.assertEqual(links["lead_plays"][str(lead["id"])], "R1")
            self.assertEqual(self.play(db, "R3")["replaced_by"], "R1")
            self.assertNotIn("R3", links["play_leads"].get("R3", []) and ["R3"] or [])
            with self.assertRaises(ValueError):
                playbook.set_status(db, server.run, "R1", "retired", "R3")  # not into a retired play

    def test_the_agent_drafts_edits_and_starts_plays(self):
        with closing(server.connect()) as db, db:
            codes = {p["code"] for p in playbook.plays(db, server.run)}
            done = playbook._apply(db, server.run, [{"type": "edit_play", "play": "R2", "who": "NHAI EPC contractors", "trigger": "New HAM awards"},
                                                    {"type": "pause_play", "play": "R2"}, {"type": "retire_play", "play": "R3", "into": "R1"},
                                                    {"type": "add_account", "play": "R1", "company": "PSP Projects"}], codes)
            self.assertEqual(done, ["R2 card updated", "R2 paused", "R3 retired", "added PSP Projects"])
            self.assertEqual(self.play(db, "R2")["who"], "NHAI EPC contractors")


if __name__ == "__main__":
    unittest.main()

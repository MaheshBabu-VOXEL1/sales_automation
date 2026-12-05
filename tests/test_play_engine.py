import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import lead_fit
import play_engine
import playbook
import provider_search
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


class PlayEngineTest(unittest.TestCase):
    """Plays run the lead search: briefs, searches by play with widening, one lead on several plays, approve drafts."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False),
                        patch.dict(os.environ, {"VOXEL1_MONTHLY_SEARCH_LIMIT": "100", "VOXEL1_MONTHLY_APOLLO_REQUESTS": "5000",
                                                "VOXEL1_MONTHLY_BRAVE_REQUESTS": "5000", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "5000"})]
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

    def test_every_play_gets_a_brief_and_yours_is_kept(self):
        with closing(server.connect()) as db, db:
            b = play_engine.briefs(db, server.run)
            self.assertEqual(set(b), {r["code"] for r in server.run(db, "SELECT code FROM plays").fetchall()})
            self.assertIn("Singapore", b["R4"]["countries"])
            self.assertIn("India", b["R2"]["countries"])
            self.assertIn("NHAI", b["R2"]["words"])
            saved = play_engine.save_brief(db, server.run, "R2", {"words": "highway epc, HAM, NHAI", "size_min": "200", "size_max": 10000})
            self.assertEqual(saved["words"], ["highway epc", "HAM", "NHAI"])
            with self.assertRaises(ValueError):
                play_engine.save_brief(db, server.run, "R2", {"countries": []})
            with self.assertRaises(LookupError):
                play_engine.save_brief(db, server.run, "Z9", {})
        # the agent rewrites only briefs still written by the rules
        ask = lambda text: {"countries": ["India"], "words": ["precast"], "roles": ["Plant Head"], "topics": ["Yard delays"]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            n = play_engine.draft_briefs(server, ask=ask, limit=50)
        with closing(server.connect()) as db:
            b = play_engine.briefs(db, server.run)
        self.assertEqual(b["R2"]["by"], "you")
        self.assertEqual(b["R1"]["by"], "agent")
        self.assertEqual(n, len(b) - 1)

    def test_rotation_gives_every_play_a_turn_each_week(self):
        with closing(server.connect()) as db, db:
            r = play_engine.rotation(db, server.run)
            live = server.run(db, "SELECT COUNT(*) AS n FROM plays WHERE status<>'paused'").fetchone()["n"]
            self.assertEqual(len(r["today"]), r["plays_per_day"])
            self.assertLessEqual(len(r["today"]) + len(r["next"]), live)
            self.assertTrue(all(x["day"] for x in r["next"]))
            self.assertGreaterEqual(r["plays_per_day"] * 7, live)

    def test_a_play_with_its_own_schedule_searches_on_it(self):
        from datetime import date, timedelta as td
        with closing(server.connect()) as db, db:
            playbook.edit_play(db, server.run, "R2", {"per_week": 2, "per_search": 10})
            r = play_engine.rotation(db, server.run, today=date(2026, 12, 1))
            self.assertIn("R2", r["today"])  # never searched: due now
            self.assertEqual((r["each_of"]["R2"], r["schedule"]["R2"]["per_week"]), (10, 2))
            server.run(db, "INSERT INTO pb_search_runs (play, at, found, with_email, steps, note, lead_ids) VALUES ('R2', '2026-12-01T05:00:00+00:00', 0, 0, '[]', '', '[]')")
            r = play_engine.rotation(db, server.run, today=date(2026, 12, 2))
            self.assertNotIn("R2", r["today"])
            self.assertEqual(next(x["day"] for x in r["next"] if x["code"] == "R2"), "2026-12-05")  # twice a week: every 4 days
            for bad in ({"per_week": 9}, {"per_search": 40}, {"per_week": "x"}):
                with self.assertRaises(ValueError):
                    playbook.edit_play(db, server.run, "R2", bad)
            playbook.edit_play(db, server.run, "R2", {"per_week": 0, "per_search": 0})  # back to taking turns
            self.assertTrue(play_engine.rotation(db, server.run)["schedule"]["R2"]["auto"])

    def fake_discover(self, results):
        calls = []

        def discover(profile, service, meter, skip, page, want=None, save_as=None):
            calls.append(profile)
            companies = results.pop(0) if results else []
            return {"companies": companies, "coverage": [], "next_page": 1}
        return discover, calls

    def company(self, n, email=True):
        return {"source_id": f"apollo/{n}", "company": f"Company {n}", "category": "construction", "city": "Pune", "country": "India",
                "email": f"a{n}@c{n}.com" if email else None, "phone": None, "website": f"https://c{n}.com", "source_url": "", "contact_name": f"Person {n}",
                "contact_title": "Planning Head", "ai_screened": True, "match_reason": "", "ai_reason": ""}

    def test_a_play_search_widens_and_links_its_leads(self):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET accounts_json='[]' WHERE code='R2'")
            play_engine.save_brief(db, server.run, "R2", {"words": "highway epc", "more_words": "bridge epc", "size_min": 200})
        discover, calls = self.fake_discover([[self.company(1)], [], [self.company(2)]])
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0):
            out = play_engine.search_play(server, "R2", want=3)
        self.assertEqual(out["found"], 2)
        self.assertEqual([s["label"] for s in out["steps"]], ["Search with the brief", "Size limit dropped", "Fallback keywords added: bridge epc"])
        self.assertEqual(calls[1]["employee_min"], "")
        self.assertEqual(calls[2]["keywords"], "bridge epc")
        with closing(server.connect()) as db:
            links = playbook.play_links(db, server.run)
            runs = play_engine.runs(db, server.run)
        self.assertEqual(runs["R2"][0]["found"], 2)
        r2 = links["play_leads"]["R2"]
        self.assertEqual({x["company"] for x in r2}, {"Company 1", "Company 2"})
        self.assertTrue(all(x["source"] == "search" and x["lead"] for x in r2))
        self.assertEqual(links["play_stats"]["R2"]["sources"]["search"], 2)
        self.assertEqual(sum(w["search"] for w in links["play_stats"]["R2"]["weeks"]), 2)

    def test_a_search_cut_off_by_the_daily_share_keeps_what_it_found(self):
        # 6 Dec: B2 ran out of the day's Brave share after its first step, lost everything and retried all day.
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET accounts_json='[]' WHERE code='R2'")
            play_engine.save_brief(db, server.run, "R2", {"words": "highway epc", "size_min": 200})
        discover, _ = self.fake_discover([[self.company(1)]])
        real, n = play_engine._discover, []

        def cut(*a, **k):
            n.append(1)
            if len(n) > 1:
                raise server.BudgetBlocked("Today's Brave share is used · next search tomorrow")
            return real(*a, **k)
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0), \
                patch.object(play_engine, "_discover", cut):
            out = play_engine.search_play(server, "R2", want=3)
        self.assertEqual(out["found"], 1)
        with closing(server.connect()) as db:
            self.assertEqual(play_engine.runs(db, server.run)["R2"][0]["found"], 1)

    def test_an_empty_search_says_why(self):
        discover, _ = self.fake_discover([])
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET accounts_json='[]' WHERE code='B2'")
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0):
            out = play_engine.search_play(server, "B2", want=2)
        self.assertEqual(out["found"], 0)
        self.assertIn("Singapore", out["note"])

    def test_the_owner_play_only_looks_up_named_accounts(self):
        # Sir, 1 Dec: V1's Search now found nothing; it searched its own name's words and skipped companies whose
        # only person he had rejected.
        with closing(server.connect()) as db, db:
            for name in ("Navanaami", "VR Bharat", "Aparna"):
                playbook.add_named_account(db, server.run, {"add": name})
            code = playbook.owner_play(db, server.run)
            nav = growth.add_company(db, server.run, {"service": "rebar", "company": "Navanaami", "contact_name": "Naveen G", "email": "n@nav.in"}, server.log_event)
            vr = growth.add_company(db, server.run, {"service": "rebar", "company": "VR Bharat", "contact_name": "L N", "email": "l@vr.in"}, server.log_event)
            play_engine.link(db, server.run, nav["id"], code, "account")
            play_engine.link(db, server.run, vr["id"], code, "account")
            lead_fit.decide(db, server.run, {"person": lead_fit.person_key("VR Bharat", "L N"), "decision": "rejected"})
        discover, calls = self.fake_discover([])
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0):
            out = play_engine.search_play(server, code, want=5)
            self.assertEqual([c.get("lookup_name") for c in calls][:2], ["VR Bharat", "Aparna"])  # named companies first
            self.assertIn("real estate developer", calls[2]["keywords"])  # then owners at developers, never the play's own name
            self.assertIn("Managing Director", calls[2]["titles"])
            self.assertIn("1 of your 3 named accounts already has someone", out["note"])
            again = play_engine.search_play(server, code, want=5)
        self.assertNotIn("VR Bharat", [c.get("lookup_name") for c in calls[4:]])  # nobody found 14 days ago: not asked again yet
        self.assertIn("asked again after 14 days", again["note"])

    def test_a_brief_made_of_the_plays_name_is_fixed_and_the_play_searches_at_once(self):
        # Sir, 1 Dec: "How do I get more leads into that play?" V1 searched for "owners, named, accounts" and found nobody.
        with closing(server.connect()) as db, db:
            playbook.add_named_account(db, server.run, {"add": "Navanaami"})
            code = playbook.owner_play(db, server.run)
            playbook.set_status(db, server.run, code, "live")
            play_engine._store(db, server.run, code, {**play_engine.OWNER_BRIEF, "words": ["owners", "named", "accounts"]}, "you")
            nav = growth.add_company(db, server.run, {"service": "rebar", "company": "Navanaami", "contact_name": "Naveen G", "email": "n@nav.in"}, server.log_event)
            play_engine.link(db, server.run, nav["id"], code, "account")
            self.assertIn(code, play_engine.fix_briefs(db, server.run))
            server.run(db, "DELETE FROM pb_search_now WHERE code<>?", (code,))
            self.assertIn("real estate developer", play_engine.briefs(db, server.run)[code]["words"])
        found = {**self.company(41), "company": "Aparna Constructions", "contact_title": "Managing Director"}
        discover, calls = self.fake_discover([[found]])
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0):
            self.assertEqual(play_engine.search_flagged(server), 1)  # searched now, not on its next turn
            self.assertEqual(play_engine.search_flagged(server), 0)  # once
        self.assertIn("real estate developer", calls[0]["keywords"])
        with closing(server.connect()) as db:
            names = [a["name"] for a in playbook.named_accounts(db, server.run)]
            listed = [x["company"] for x in playbook.play_links(db, server.run)["play_leads"][code]]
        self.assertIn("Aparna Constructions", names)  # a company found joins the named accounts
        self.assertIn("Aparna Constructions", listed)

    def test_named_accounts_are_looked_up_by_name_first(self):
        with closing(server.connect()) as db, db:
            playbook.account_action(db, server.run, "R2", {"add": "G R Infraprojects"})
            playbook.add_play(db, server.run, {"name": "Test", "offering": "Rebar Studio", "accounts": ["Suggested Co"]})
            server.run(db, "UPDATE plays SET accounts_json=json_insert(accounts_json, '$[#]', json('[\"Not Approved Co\", \"\", \"agent\", \"suggested\"]')) WHERE code='R2'")
        discover, calls = self.fake_discover([[self.company(7)]])
        env = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}
        with patch.dict(os.environ, env), patch.object(provider_search, "discover", discover), patch.object(lead_fit, "check", lambda *a: 0):
            out = play_engine.search_play(server, "R2", want=1)
        self.assertEqual(calls[0]["lookup_name"], "G R Infraprojects")
        self.assertTrue(out["steps"][0]["label"].startswith("Named account"))
        self.assertNotIn("Not Approved Co", [c.get("lookup_name") for c in calls])  # a suggestion is not searched until approved

    def test_one_person_is_on_one_play_and_can_be_moved(self):
        with closing(server.connect()) as db, db:
            playbook.account_action(db, server.run, "R2", {"add": "Ashoka Buildcon"})
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "Ashoka Buildcon", "contact_name": "M Patil", "country": "India",
                                                       "email": "m@ashoka.com"}, server.log_event)
            play_engine.link(db, server.run, lead["id"], "R3", "post", "post-1")
            links = playbook.play_links(db, server.run)
        plays = links["lead_play_list"][str(lead["id"])]
        self.assertEqual([p["code"] for p in plays], ["R3"])  # the post brought them: one play, R3; not also R2
        self.assertTrue(plays[0]["lead"])
        self.assertFalse(any(x["company"] == "Ashoka Buildcon" for x in links["play_leads"].get("R2", [])))
        with closing(server.connect()) as db, db:
            playbook.move_lead(db, server.run, lead["id"], "V1", server.log_event)
            links = playbook.play_links(db, server.run)
            service = server.run(db, "SELECT service FROM leads WHERE id=?", (lead["id"],)).fetchone()["service"]
        self.assertEqual([p["code"] for p in links["lead_play_list"][str(lead["id"])]], ["V1"])
        self.assertEqual(service, "vitals")  # the offering follows the play

    def test_approving_drafts_the_first_email_with_the_play_offer(self):
        with closing(server.connect()) as db, db:
            playbook.account_action(db, server.run, "R2", {"add": "KNR Constructions"})
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "KNR Constructions", "contact_name": "S Reddy", "country": "India",
                                                       "email": "s@knr.com"}, server.log_event)
            lead_fit.decide(db, server.run, {"person": lead_fit.person_key("KNR Constructions", "S Reddy"), "decision": "approved"})
        seen = []

        def draft(service, lead_id, payload):
            seen.append(payload)
            return {"id": 99}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(server, "ai_draft_lead", draft):
            self.assertEqual(play_engine.draft_first_emails(server), 1)
            self.assertEqual(play_engine.draft_first_emails(server), 0)  # tried once: not again
        self.assertIn("Play R2", seen[0]["guidance"])
        self.assertIn("Free POC on box culverts", seen[0]["guidance"])
        with closing(server.connect()) as db:
            self.assertEqual(play_engine.first_drafts(db, server.run)[str(lead["id"])]["state"], "drafted")
        # The email the record points at is gone: a day later it is written again.
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE pb_first_draft SET at=? WHERE lead_id=?", ("2020-01-01T00:00:00+00:00", lead["id"]))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(server, "ai_draft_lead", draft):
            self.assertEqual(play_engine.draft_first_emails(server), 1)

    def test_a_plays_list_matches_the_leads_tabs(self):
        # Sir, 1 Dec: "some leads show up under a specific play which are not visible in the main lead section".
        import lead_status
        with closing(server.connect()) as db, db:
            people = [growth.add_company(db, server.run, {"service": s, "company": c, "contact_name": n, "email": e}, server.log_event)
                      for s, c, n, e in (("rebar", "Twin Co", "A One", "a@twin.in"), ("bim", "Twin Co", "A One", "a@twin.in"), ("rebar", "Nofit Co", "B Two", "b@nofit.in"))]
            for p in people:
                play_engine.link(db, server.run, p["id"], "R2", "search")
            fake = {"states": {people[0]["id"]: "checking", people[1]["id"]: "checking", people[2]["id"]: "no_fit"}, "counts": {}}
            with patch.object(lead_status, "states", lambda *a: fake):
                listed = [x["company"] for x in playbook.play_links(db, server.run)["play_leads"].get("R2", [])]
        self.assertEqual(listed.count("Twin Co"), 1)  # one person, once
        self.assertNotIn("Nofit Co", listed)  # judged no fit: in no Leads tab, so not on the play either

    def test_a_rejected_person_is_off_the_plays_list(self):
        # Sir, 1 Dec: "I already rejected them and still showing up" (V1 › Prospects).
        with closing(server.connect()) as db, db:
            playbook.account_action(db, server.run, "R2", {"add": "KNR Constructions"})
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": "KNR Constructions", "contact_name": "S Reddy", "country": "India",
                                                       "email": "s@knr.com"}, server.log_event)
            play_engine.link(db, server.run, lead["id"], "R2", "search")
            listed = lambda: [x["id"] for x in playbook.play_links(db, server.run)["play_leads"].get("R2", [])]
            self.assertIn(lead["id"], listed())
            lead_fit.decide(db, server.run, {"person": lead_fit.person_key("KNR Constructions", "S Reddy"), "decision": "rejected"})
            self.assertNotIn(lead["id"], listed())

    def test_one_person_saved_twice_gets_one_first_email(self):
        # Sir, 1 Dec: "the same lead will not receive two different emails from us", even when saved under two offerings.
        with closing(server.connect()) as db, db:
            for service in ("rebar", "bim"):
                growth.add_company(db, server.run, {"service": service, "company": "KNR Constructions", "contact_name": "S Reddy", "country": "India",
                                                    "email": "S@KNR.com " if service == "bim" else "s@knr.com"}, server.log_event)
            lead_fit.decide(db, server.run, {"person": lead_fit.person_key("KNR Constructions", "S Reddy"), "decision": "approved"})
        drafted = []

        def draft(service, lead_id, payload):
            with closing(server.connect()) as db, db:
                item = growth.save_item(db, server.run, None, {"service": service, "kind": "outreach", "title": "S", "body": "B", "channel": "Email",
                                                               "label": "First contact", "lead_id": lead_id})
            drafted.append(lead_id)
            return item
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(server, "ai_draft_lead", draft):
            play_engine.draft_first_emails(server)
            play_engine.draft_first_emails(server)
        self.assertEqual(len(drafted), 1)

    def test_a_named_account_can_be_removed(self):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET accounts_json=? WHERE code='V2'", (json.dumps([["My Home (Vyoma)", "Hyderabad"], ["Bagmane", "Bengaluru"]]),))
            self.assertEqual(playbook.remove_account(db, server.run, "V2", "my home"), "My Home (Vyoma)")
            self.assertEqual(playbook.remove_account(db, server.run, "V2", "my home"), "")
            names = [a["name"] for a in next(p for p in playbook.plays(db, server.run) if p["code"] == "V2")["accounts"]]
        self.assertEqual(names, ["Bagmane"])
        self.assertFalse(any("My Home" in a[0] for p in playbook.SEED for a in p[5]))

    def test_snapshot_carries_the_play_configuration(self):
        with closing(server.connect()) as db, db:
            snap = playbook.snapshot(db, server.run)
        for key in ("briefs", "search_runs", "rotation", "post_plays", "first_drafts", "lead_play_list"):
            self.assertIn(key, snap)
        self.assertEqual(snap["steps"][0]["phase"], "Warm-up")


if __name__ == "__main__":
    unittest.main()

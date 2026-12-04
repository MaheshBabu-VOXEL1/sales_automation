import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import autonomy
import playbook
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class AutonomyTest(unittest.TestCase):
    """The app runs by itself (sir, 2 Dec): approvals go to the agent, drafts start, suggestions are taken, only blockers show."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False)]
        for p in self.patches:
            p.start()
        server.init_db()

    def test_an_event_listed_twice_is_kept_once(self):
        import events_agent
        self.assertTrue(events_agent.same_event("Totally Concrete (Riyadh Con", "2027-05-24", "Totally Concrete Saudi Arabia 2027", "2027-05-24"))
        self.assertTrue(events_agent.same_event("MEP Innovation Conference", "2027-01-25", "2027 MEP Innovation Conference", "2027-01-25"))
        self.assertFalse(events_agent.same_event("Totally Concrete", "2027-05-24", "Totally Concrete", "2027-06-01"))  # another date
        self.assertFalse(events_agent.same_event("India Prefab Expo", "2027-02-11", "Construct India", "2027-02-11"))  # another event
        with closing(server.connect()) as db, db:
            for name, status, meetings in (("Totally Concrete Saudi Arabia 2027", "planned", "[]"), ("Totally Concrete 2027 Saudi", "shortlist", "[]"),
                                           ("Totally Concrete (Riyadh)", "planned", '[["Mon", "Acme", "", "R1", "Asked"]]'), ("Other Expo", "planned", "[]")):
                server.run(db, "INSERT INTO pb_events (name, status, plays, starts_on, ends_on, meetings_json, created_at, updated_at) VALUES (?, ?, 'R1', ?, ?, ?, 'x', 'x')",
                           (name, status, "2027-05-24" if "Concrete" in name else "2027-05-24", "2027-05-24", meetings))
            self.assertEqual(events_agent.merge_duplicates(db, server.run), 1)  # the one with a meeting written on it is kept too
            names = [r["name"] for r in server.run(db, "SELECT name FROM pb_events ORDER BY id").fetchall()]
        self.assertEqual(names, ["Totally Concrete 2027 Saudi", "Totally Concrete (Riyadh)", "Other Expo"])

    def test_a_failed_event_search_is_tried_again_in_hours_not_a_week(self):
        import events_agent
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        search = lambda q: {"web": {"results": [{"title": "t", "description": "d", "url": "https://x.example"}]}}

        def broken(text):
            raise RuntimeError("Gemini down")
        with self.assertRaises(RuntimeError):
            events_agent.find(server, search=search, ask=broken, now=now)
        self.assertEqual(events_agent.find(server, search=search, ask=lambda t: {"events": []}, now=now + timedelta(hours=7)), 0)
        with closing(server.connect()) as db:
            self.assertEqual(events_agent.status(db, server.run)["result"], "Nothing new")  # it ran again after 7 hours

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def test_once_switches_every_approval_to_the_agent(self):
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_events (name, when_text, where_text, kind, plays, who, cost, note, status, starts_on, ends_on, created_at, updated_at) "
                           "VALUES ('Expo', '', 'Delhi, India', 'Trade show', 'R1', '', '', '', 'suggested', '2027-02-01', '2027-02-03', 'x', 'x')")
            autonomy._once(db, server.run)
            for key in autonomy.APPROVALS_OFF:
                self.assertFalse(playbook.rule(db, server.run, key)[0], key)
            self.assertEqual(server.run(db, "SELECT status FROM pb_events WHERE name='Expo'").fetchone()["status"], "planned")
            import daily_leads
            self.assertTrue(daily_leads.config(db, server.run)["enabled"])

    def test_a_draft_play_starts_with_its_card_filled(self):
        answers = [{"who": "Precast plant heads"}, {"trigger": "New plant lines", "proof": "Hyderabad pilot"}]
        with closing(server.connect()) as db, db:
            code = playbook.add_play(db, server.run, {"name": "Test market", "offering": "Rebar Studio", "accounts": ["Acme Precast"]})
            with patch.object(playbook, "ask_gemini", side_effect=answers):
                self.assertIn(code, autonomy.start_drafts(db, server.run))
            self.assertEqual(autonomy.approve_accounts(db, server.run), 1)
            p = next(x for x in playbook.plays(db, server.run) if x["code"] == code)
        self.assertEqual((p["status"], p["who"], p["trigger"], p["proof"]), ("live", "Precast plant heads", "New plant lines", "Hyderabad pilot"))
        self.assertEqual([a["state"] for a in p["accounts"]], ["approved"])

    def test_blockers_name_only_what_a_person_must_fix(self):
        with patch.dict(os.environ, {"APOLLO_API_KEY": "", "GEMINI_API_KEY": "k", "BRAVE_SEARCH_API_KEY": "k"}):
            with closing(server.connect()) as db, db:
                out = autonomy.blockers(db, server.run)
        self.assertIn("Lead search not connected", out)
        self.assertNotIn("Writing agent not connected", out)

    def test_brave_used_up_is_a_blocker(self):
        full = {"limits": {"apollo": 2500, "brave": 1000}, "used": {"apollo": 0, "brave": 1000}, "held": {"apollo": 0, "brave": 0}, "blocked_reasons": []}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "k", "GEMINI_API_KEY": "k", "BRAVE_SEARCH_API_KEY": "k"}), patch.object(server, "budget_status", return_value=full):
            with closing(server.connect()) as db, db:
                self.assertIn("Brave used up", autonomy.blockers(db, server.run))

    def test_events_virtual_search_and_map_places(self):
        import events_agent
        with closing(server.connect()) as db, db:
            qs = events_agent._queries(db, server.run)
            for name, where in (("Expo", "Jio World Centre, Mumbai, India"), ("Web summit", "Online"), ("Nowhere fair", "Zzz")):
                server.run(db, "INSERT INTO pb_events (name, where_text, status, created_at, updated_at) VALUES (?, ?, 'planned', 'x', 'x')", (name, where))
        self.assertIn("Online", [q["country"] for q in qs])
        self.assertLessEqual(len(qs), events_agent.QUERIES)
        seen = []
        lookup = lambda text: seen.append(text) or ((19.07, 72.87) if "Mumbai" in text else None)
        self.assertEqual(events_agent.place(server, lookup=lookup, limit=10), 3)
        with closing(server.connect()) as db, db:
            got = {r["name"]: (r["lat"], r["lon"]) for r in server.run(db, "SELECT name, lat, lon FROM pb_events").fetchall()}
        self.assertEqual(got["Expo"], ("19.07", "72.87"))
        self.assertEqual(got["Web summit"], ("-", "-"))
        self.assertEqual(got["Nowhere fair"], ("-", "-"))
        self.assertNotIn("Online", seen)
        self.assertIn("shortlist", playbook.EVENT_STATES)
        facts = lambda name: {"website": "https://expo.example", "register": "https://expo.example/register", "time": "10:00–18:00 IST"} if name == "Expo" else {}
        self.assertEqual(playbook.fill_event_links(server, facts=facts, limit=10), 3)
        with closing(server.connect()) as db, db:
            got = {r["name"]: (r["url"], r["register_url"], r["time_text"]) for r in server.run(db, "SELECT name, url, register_url, time_text FROM pb_events").fetchall()}
        self.assertEqual(got["Expo"], ("https://expo.example", "https://expo.example/register", "10:00–18:00 IST"))
        self.assertEqual(got["Web summit"][0], "-")  # not found: not searched again

    def test_an_event_no_page_names_is_dropped(self):
        found = [{"title": "Precast Academy 2025 launched in Hyderabad", "text": "BIM integration and precast", "url": "https://cw.example/a"},
                 {"title": "India Prefab Expo 2027 | HITEX", "text": "11-13 Feb", "url": "https://prefab.example/"}]
        self.assertIsNone(playbook.named_in("Hyderabad Precast and BIM Summit", found))
        self.assertEqual(playbook.named_in("India Prefab Expo 2027", found)["url"], "https://prefab.example/")
        self.assertTrue(playbook.named_in("Totally Concrete (Riyadh Concrete)", [{"title": "Totally Concrete Saudi 2027", "text": "", "url": "x"}]))
        with closing(server.connect()) as db, db:
            for name, st, origin in (("Made up summit", "planned", ""), ("My own visit", "planned", "you"), ("Booked show", "booked", "")):
                server.run(db, "INSERT INTO pb_events (name, where_text, status, origin, created_at, updated_at) VALUES (?, 'Hyderabad, India', ?, ?, 'x', 'x')", (name, st, origin))
        playbook.fill_event_links(server, facts=lambda name: {"named": False}, limit=10)
        with closing(server.connect()) as db, db:
            got = {r["name"]: (r["status"], r["url"]) for r in server.run(db, "SELECT name, status, url FROM pb_events").fetchall()}
        self.assertEqual(got["Made up summit"], ("skipped", "-"))
        self.assertEqual(got["My own visit"], ("planned", "-"))
        self.assertEqual(got["Booked show"], ("booked", "-"))

    def test_event_links_come_only_from_the_results(self):
        found = {"web": {"results": [{"title": "Expo 2027", "description": "12-14 May", "url": "https://www.expo.example/dates"}]}}
        said = {"starts": "2027-05-12", "ends": "2027-05-14", "website": "https://expo.example", "register": "https://made-up.example/r", "time": "10:00 IST"}
        f = playbook.event_facts("Expo", search=lambda q: found, ask=lambda p: said)
        self.assertEqual((f["website"], f["register"], f["time"]), ("https://expo.example", "", "10:00 IST"))

    def test_apollo_finds_a_contact_for_a_client_with_none(self):
        import datetime as dt
        with closing(server.connect()) as db, db:
            server.run(db, "DELETE FROM pb_clients")
            for name, country in (("JLL", "Saudi Arabia"), ("AECOM", "Miami, USA"), ("Has Mail Co", "India")):
                playbook.add_client(db, server.run, {"name": name, "service": "bim", "country": country, "email": "a@b.com" if name == "Has Mail Co" else ""})
        asked = []

        def discover(icp, service, meter):
            asked.append((icp["lookup_name"], icp["countries"], icp["no_reveal"]))
            if icp["lookup_name"] == "JLL" and icp["countries"]:
                return {"companies": []}  # nothing in Saudi Arabia: asked again anywhere
            if icp["lookup_name"] == "JLL":
                return {"companies": [{"company": "JLL", "contact_name": "Sara Ali", "email": "sara@jll.com", "contact_linkedin": "https://www.linkedin.com/in/sara"}]}
            return {"companies": [{"company": "AECOM Tishman", "contact_name": "", "email": "", "contact_linkedin": ""}]}  # nobody to reach

        now = dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc)
        limits = patch.dict(os.environ, {"VOXEL1_MONTHLY_SEARCH_LIMIT": "100", "VOXEL1_MONTHLY_APOLLO_REQUESTS": "2500"})
        limits.start()
        self.addCleanup(limits.stop)
        self.assertEqual(playbook.find_client_contacts(server, now=now, discover=discover), 1)
        self.assertEqual(asked, [("JLL", ["Saudi Arabia"], True), ("JLL", [], True), ("AECOM", ["Miami, USA"], True)])  # the client with an email is not looked up
        with closing(server.connect()) as db:
            jll = dict(server.run(db, "SELECT * FROM pb_clients WHERE name='JLL'").fetchone())
            runs = server.run(db, "SELECT COUNT(*) AS n FROM search_runs").fetchone()["n"]
        self.assertEqual((jll["contact"], jll["email"], jll["linkedin"]), ("Sara Ali", "sara@jll.com", "https://www.linkedin.com/in/sara"))
        self.assertEqual(playbook.client_channel(jll), "Email")
        self.assertEqual(runs, 3)  # every lookup counted against the Apollo budget
        self.assertEqual(playbook.find_client_contacts(server, now=now + dt.timedelta(hours=1), discover=discover), 0)  # once a day
        asked.clear()
        playbook.find_client_contacts(server, now=now + dt.timedelta(days=2), discover=discover)
        self.assertEqual(asked, [])  # AECOM had nobody: not asked again for 30 days
        playbook.find_client_contacts(server, now=now + dt.timedelta(days=31), discover=discover)
        self.assertEqual([a[0] for a in asked], ["AECOM"])
        self.assertFalse(playbook._same_company("My Home", "Home Depot"))

    def test_previous_clients_get_weekly_news_at_every_contact(self):
        with closing(server.connect()) as db, db:
            playbook.add_client(db, server.run, {"name": "Old Co", "service": "rebar", "contact": "Ravi Kumar", "email": "ravi@oldco.com", "status": "previous"})
            cid = server.run(db, "SELECT id FROM pb_clients WHERE name='Old Co'").fetchone()["id"]
            playbook.save_client(db, server.run, cid, {"add_contact": {"name": "Anita Rao", "email": "anita@oldco.com", "role": "Projects"}})
            with self.assertRaises(ValueError):
                playbook.save_client(db, server.run, cid, {"add_contact": {"name": "x", "email": "anita@oldco.com"}})
            server.run(db, "INSERT INTO pb_pages (title, url, status, created_at) VALUES ('BBS reconciliation, step by step', 'https://voxel1.com/a', 'Live', ?)", (playbook.stamp(),))
            c = next(x for x in playbook.snapshot(db, server.run)["clients"] if x["id"] == cid)
        self.assertEqual((c["status"], [x["email"] for x in c["contacts"]]), ("previous", ["ravi@oldco.com", "anita@oldco.com"]))
        said = {"subject": "Our new guide to BBS reconciliation", "body": "Hi {first},\nWe published a step-by-step guide: https://voxel1.com/a\nWould love to hear how you are doing."}
        self.assertEqual(playbook.client_news(server, ask=lambda p: said), 1)
        self.assertEqual(playbook.client_news(server, ask=lambda p: said), 0)  # not again within the week
        with closing(server.connect()) as db, db:
            rows = server.run(db, "SELECT u.email, g.body, g.label FROM pb_client_updates u JOIN growth_items g ON g.id=u.item_id WHERE u.kind='news' ORDER BY u.id").fetchall()
            ids = [r["item_id"] for r in server.run(db, "SELECT item_id FROM pb_client_updates WHERE kind='news' ORDER BY id").fetchall()]
            self.assertEqual(playbook.client_recipient(db, server.run, ids[1])["email"], "anita@oldco.com")
        self.assertEqual([r["email"] for r in rows], ["ravi@oldco.com", "anita@oldco.com"])
        self.assertTrue(rows[0]["body"].startswith("Hi Ravi,") and rows[1]["body"].startswith("Hi Anita,"))

    def test_a_literal_percent_with_values_reaches_postgres_escaped(self):
        seen = []
        class Db:
            def execute(self, statement, values=()):
                seen.append((statement, values))
        with patch.object(server, "DATABASE_URL", "postgres://x"):
            server.run(Db(), "SELECT name FROM pb_ticks WHERE name LIKE 'brief:%' AND last>?", ("2026",))
            server.run(Db(), "SELECT 1 WHERE x LIKE 'a%'")
        self.assertEqual(seen[0], ("SELECT name FROM pb_ticks WHERE name LIKE 'brief:%%' AND last>%s", ("2026",)))
        self.assertEqual(seen[1][0], "SELECT 1 WHERE x LIKE 'a%'")

    def test_every_recipient_gets_their_own_clock(self):
        self.assertEqual(playbook.zone_for("USA", "Los Angeles"), "America/Los_Angeles")
        self.assertEqual(playbook.zone_for("United States", "Boston"), "America/New_York")
        self.assertEqual(playbook.zone_for("Australia", "Perth"), "Australia/Perth")
        self.assertEqual(playbook.zone_for("France"), "Europe/Paris")
        self.assertEqual(playbook.zone_for("", "", "ana@firm.co.uk"), "Europe/London")
        self.assertIsNone(playbook.zone_for("", "", "ana@firm.com"))

    def test_two_empty_searches_send_the_brief_back_to_the_agent(self):
        import play_engine
        with closing(server.connect()) as db, db:
            code = next(c for c, b in play_engine.briefs(db, server.run).items() if c != playbook.owner_play(db, server.run))
            server.run(db, "UPDATE pb_play_search SET by_='agent', updated_at='2026-01-01' WHERE code=?", (code,))
            for at in ("2026-12-01T01", "2026-12-02T01"):
                server.run(db, "INSERT INTO pb_search_runs (play, at, found) VALUES (?, ?, 0)", (code, at))
            self.assertIn(code, play_engine.fix_briefs(db, server.run))
            b = play_engine.briefs(db, server.run)[code]
        self.assertEqual(b["by"], "empty")
        asked = []
        answer = {"countries": ["India"], "words": ["precast plant", "hollow core"], "roles": ["Plant head"]}
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_GEMINI_REQUESTS": "100"}):
            play_engine.draft_briefs(server, ask=lambda prompt: asked.append(1) or answer, limit=100)
            first = len(asked)
            play_engine.draft_briefs(server, ask=lambda prompt: asked.append(1) or answer, limit=100)
        with closing(server.connect()) as db, db:
            self.assertEqual(play_engine.briefs(db, server.run)[code]["by"], "agent")  # the new words are kept
        self.assertEqual(len(asked), first)  # not asked again within 6 hours
        self.assertIn("found nobody", play_engine.brief_prompt({"code": code, "name": "x", "offer": "y", "offering": "Rebar Studio", "accounts_raw": []}, "rebar", b))


if __name__ == "__main__":
    unittest.main()

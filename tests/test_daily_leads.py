import io
import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import daily_leads
import provider_search
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none

KEYS = {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g", "VOXEL1_MONTHLY_SEARCH_LIMIT": "50",
        "VOXEL1_MONTHLY_APOLLO_REQUESTS": "500", "VOXEL1_MONTHLY_BRAVE_REQUESTS": "500", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "500"}
# A search profile for testing the company search itself (the daily search now uses each play's brief).
PROFILE = {"countries": ["India", "UAE", "Saudi Arabia", "Qatar", "USA", "UK", "Germany", "Singapore"], "categories": ["architecture", "construction", "engineering", "real_estate"],
           "keywords": "facility management", "exclusions": "bim services, bim outsourcing, cad services, staffing, recruitment",
           "titles": "Managing Director, Design Director, BIM Manager, Project Director", "employee_min": "50", "employee_max": ""}
AFTER = datetime(2026, 11, 26, 5, 0, tzinfo=timezone.utc)    # 10:30 India time
BEFORE = datetime(2026, 11, 26, 3, 0, tzinfo=timezone.utc)   # 08:30 India time


def company(n):
    return {"source_id": f"apollo/{n}", "company": f"Company {n}", "category": "construction", "city": "", "country": "UAE",
            "email": None, "phone": None, "website": f"https://c{n}.test", "source_url": f"https://c{n}.test",
            "contact_name": f"Person {n}", "contact_title": "Design Director", "ai_screened": True,
            "match_reason": "daily", "ai_reason": "fits", "ai_model": "m"}


def with_email(url, params, has_email=lambda org_id: True):
    """Apollo's person at each company and, when has_email says so, their verified work email."""
    if url.endswith("mixed_people/api_search"):
        org_id = params["organization_ids[]"][0]
        return {"people": [{"id": "person-" + org_id, "first_name": "Pat", "title": "Design Director"}]}
    if url.endswith("people/match"):
        org_id = params["id"].split("-", 1)[1]
        return {"person": {"email": f"pat@o{org_id}.test", "email_status": "verified"}} if has_email(org_id) else {"person": {}}
    return {}


class DailyLeadsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()
        self.calls = []

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def turn_on(self, time="10:00"):
        with server.connect() as db:
            return daily_leads.save(db, server.run, {"enabled": True, "time": time})

    def fake_discover(self, icp, service, meter=None, skip_ids=(), start_page=1, want=None, save_as=None):
        self.calls.append({"icp": icp, "service": service, "skip": set(skip_ids), "page": start_page, "want": want, "save_as": save_as})
        return {"companies": [company(n) for n in (11, 12, 13)], "coverage": [], "warnings": [], "source": "Apollo + Brave",
                "skipped_reviewed": 0, "next_page": 4}

    def tick(self, instant):
        with patch.dict(os.environ, KEYS), patch.object(server, "PUBLIC_NO_AUTH", False), \
                patch.object(provider_search, "discover", side_effect=self.fake_discover):
            daily_leads.tick(server, instant)

    def test_on_by_itself_then_one_search_a_day_after_the_time(self):
        with closing(server.connect()) as db:
            self.assertTrue(daily_leads.config(db, server.run)["enabled"])  # on by itself (sir, 2 Dec)
        self.tick(BEFORE)
        self.assertEqual(self.calls, [])  # not before the set time
        self.tick(AFTER)
        searched = len(self.calls)
        self.tick(AFTER)  # the next minute: already done today
        self.assertGreater(searched, 0)
        self.assertEqual(len(self.calls), searched)
        self.assertNotIn("icp", {c["service"] for c in self.calls})  # each play searches for its own offering
        with server.connect() as db:
            state = daily_leads.status(db, server.run)
            self.assertGreater(server.run(db, "SELECT COUNT(*) AS n FROM pb_search_runs").fetchone()["n"], 0)
        self.assertEqual(len(state["runs"]), 1)
        self.assertEqual(state["runs"][0]["state"], "done")

    def test_with_no_running_play_nothing_is_searched_and_the_day_says_why(self):
        with server.connect() as db:
            server.run(db, "UPDATE plays SET status='paused'")
        self.turn_on()
        self.tick(AFTER)
        self.assertEqual(self.calls, [])  # the old whole-ICP search is gone
        with server.connect() as db:
            runs = daily_leads.status(db, server.run)["runs"]
        self.assertEqual(runs[0]["state"], "failed")
        self.assertIn("No running plays", runs[0]["message"])

    def test_companies_saved_for_any_offering_are_skipped(self):
        with server.connect() as db:
            for service, n in (("vitals", 7), ("training", 8)):
                server.run(db, """INSERT INTO leads (service, source_id, company, category, city, country, website, source_url,
                    discovered_at, updated_at) VALUES (?, ?, ?, 'x', '', '', '', '', ?, ?)""", (service, f"apollo/{n}", f"Old {n}", server.now(), server.now()))
        self.turn_on()
        self.tick(AFTER)
        self.assertTrue({"7", "8"} <= self.calls[0]["skip"])

    def test_a_failed_search_is_recorded_and_not_repeated_that_day(self):
        self.turn_on()
        with patch.dict(os.environ, {k: v for k, v in KEYS.items() if k != "APOLLO_API_KEY"}, clear=False), \
                patch.dict(os.environ, {"APOLLO_API_KEY": ""}):
            daily_leads.tick(server, AFTER)
            daily_leads.tick(server, AFTER)
        with server.connect() as db:
            runs = daily_leads.status(db, server.run)["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["state"], "failed")
        self.assertIn("APOLLO_API_KEY", runs[0]["message"])

    def test_a_search_by_hand_running_makes_today_wait_without_spending(self):
        self.turn_on()
        server.search_lock.acquire()
        try:
            self.tick(AFTER)
        finally:
            server.search_lock.release()
        self.assertEqual(self.calls, [])
        with server.connect() as db:
            self.assertEqual(daily_leads.status(db, server.run)["runs"], [])  # nothing claimed: tried again next minute
        self.tick(AFTER)
        self.assertGreater(len(self.calls), 0)

    def test_switch_and_time_are_checked_and_shown_in_the_app(self):
        handler_status = self.turn_on("11:15")
        self.assertEqual((handler_status["enabled"], handler_status["time"], handler_status["per_day"]), (True, "11:15", 5))
        with server.connect() as db:
            for bad in ({"enabled": "yes"}, {"time": "25:00"}, {"time": "9am"}):
                with self.assertRaises(ValueError):
                    daily_leads.save(db, server.run, bad)

    def test_the_whole_icp_rule_covers_every_offering_but_academy(self):
        rule = provider_search.ICP_RULES["icp"]
        for key in ("bim", "xim", "vitals", "agents", "rebar"):
            self.assertIn(provider_search.ICP_RULES[key]["product"], rule["product"])
        self.assertNotIn("Academy", rule["product"])

    def test_discover_stops_once_enough_companies_are_approved(self):
        brave = []

        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": str(n), "name": f"Org {n}", "website_url": f"https://o{n}.test"} for n in range(10)]}
            if url == provider_search.BRAVE:
                brave.append(params["q"])
                host = params["q"].split()[0][5:]
                return {"web": {"results": [{"url": f"https://{host}/", "title": "BIM construction"}]}}
            return with_email(url, params)
        reply = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": '{"qualified": true, "reason": "ok"}'}]}}]}).encode())
        with patch.dict(os.environ, {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}), \
                patch.object(provider_search, "request_json", side_effect=fake), \
                patch.object(provider_search, "gemini_buyer_candidate", return_value=(True, "ok")):
            result = provider_search.discover(PROFILE, "icp", want=5, save_as="bim")
        self.assertEqual(len(result["companies"]), 5)
        self.assertEqual(len(brave), 5)  # the other 5 companies cost nothing
        reply.close()

    def test_discover_reads_the_next_page_until_five_are_approved(self):
        pages, checked = [], []

        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                pages.append(params["page"])
                base = (params["page"] - 1) * 10
                return {"organizations": [{"id": str(base + n), "name": f"Org {base + n}", "website_url": f"https://o{base + n}.test"} for n in range(10)]}
            if url == provider_search.BRAVE:
                host = params["q"].split()[0][5:]
                return {"web": {"results": [{"url": f"https://{host}/", "title": "BIM construction"}]}}
            return with_email(url, params)

        def judge(org, service, hits, key, details=None):
            checked.append(org["name"])
            details["country"] = "UAE"
            return int(org["id"]) % 4 == 0, "ok"  # one company in four is approved
        with patch.dict(os.environ, {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}), \
                patch.object(provider_search, "request_json", side_effect=fake), \
                patch.object(provider_search, "gemini_buyer_candidate", side_effect=judge):
            meter = provider_search.Meter(provider_search.estimate_requests(want=5))
            result = provider_search.discover(PROFILE, "icp", meter, want=5, save_as="bim")
        self.assertEqual([c["company"] for c in result["companies"]], ["Org 0", "Org 4", "Org 8", "Org 12", "Org 16"])
        self.assertEqual(pages, [1, 2])  # one more page, then stopped at 5
        self.assertEqual(len(checked), 17)
        self.assertEqual({c["country"] for c in result["companies"]}, {"UAE"})  # Gemini's country when Apollo gives none
        self.assertEqual(result["next_page"], 3)

    def test_discover_goes_past_companies_without_email_until_five_have_one_and_stops_at_the_lookup_cap(self):
        def run(has_email):
            pages, lookups = [], []

            def fake(url, _header, _key, params):
                if url.endswith("mixed_companies/search"):
                    pages.append(params["page"])
                    base = (params["page"] - 1) * 10
                    return {"organizations": [{"id": str(base + n), "name": f"Org {base + n}", "website_url": f"https://o{base + n}.test"} for n in range(10)]}
                if url == provider_search.BRAVE:
                    host = params["q"].split()[0][5:]
                    return {"web": {"results": [{"url": f"https://{host}/", "title": "BIM construction"}]}}
                if url.endswith("mixed_people/api_search"):
                    lookups.append(params["organization_ids[]"][0])
                return with_email(url, params, has_email)
            with patch.dict(os.environ, {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": "g"}),                     patch.object(provider_search, "request_json", side_effect=fake),                     patch.object(provider_search, "gemini_buyer_candidate", return_value=(True, "ok")):
                meter = provider_search.Meter(provider_search.estimate_requests(want=5))
                result = provider_search.discover(PROFILE, "icp", meter, want=5, save_as="bim")
            self.assertLessEqual(meter.used("apollo"), provider_search.estimate_requests(want=5)["apollo"])
            return result, pages, lookups

        # Every other company has no email: the search keeps going until five have one.
        result, pages, lookups = run(lambda org_id: int(org_id) % 2 == 1)
        with_mail = [c["company"] for c in result["companies"] if c["email"]]
        self.assertEqual(with_mail, ["Org 1", "Org 3", "Org 5", "Org 7", "Org 9"])
        self.assertEqual([c["company"] for c in result["companies"] if c.get("no_contact")], ["Org 0", "Org 2", "Org 4", "Org 6", "Org 8"])
        self.assertEqual(len(lookups), 10)
        self.assertEqual(pages, [1])
        # No company has an email: it stops after DAILY_LOOKUPS_PER_LEAD * 5 lookups, part way through the second page.
        cap = provider_search.DAILY_LOOKUPS_PER_LEAD * 5
        result, pages, lookups = run(lambda org_id: False)
        self.assertEqual(len(lookups), cap)
        self.assertEqual(len(result["companies"]), cap)
        self.assertTrue(all(c.get("no_contact") and not c["email"] for c in result["companies"]))
        self.assertEqual(pages, [1, 2])

    def test_gemini_country_is_kept_only_when_it_looks_like_a_name(self):
        def reply(text):
            return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())
        org = {"name": "A", "website_url": "https://a.test"}
        for text, want in (('{"qualified": true, "reason": "r", "country": "Saudi Arabia"}', "Saudi Arabia"),
                           ('{"qualified": true, "reason": "r", "country": "<script>"}', ""),
                           ('{"qualified": true, "reason": "r"}', "")):
            told = {}
            with patch.object(provider_search.urllib.request, "urlopen", return_value=reply(text)):
                provider_search.gemini_buyer_candidate(org, "icp", [], "k", told)
            self.assertEqual(told["country"], want)


if __name__ == "__main__":
    unittest.main()

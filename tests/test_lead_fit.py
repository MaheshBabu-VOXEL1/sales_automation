import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lead_fit
import server

ENV = {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}


def gemini_reply(answers, lead_type="developer_construction"):
    body = {k: {"fit": v, "reason": f"{k} reason"} for k, v in answers.items()}
    if lead_type:
        body.update(lead_type=lead_type, lead_type_reason="type reason")
    text = json.dumps(body)
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}).encode())


REAL_PUBLIC_URL = lead_fit.public_url


class _Page(io.BytesIO):
    """A fake homepage response."""
    def __init__(self, body):
        super().__init__(body)
        import email.message
        self.headers = email.message.Message()
        self.headers["Content-Type"] = "text/html; charset=utf-8"


class LeadFitTest(unittest.TestCase):
    def setUp(self):
        # No real website is opened in tests unless a test asks for it.
        site = patch.object(lead_fit, "public_url", return_value=False)
        site.start()
        self.addCleanup(site.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(data))}
        handler.rfile = io.BytesIO(data)
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        getattr(handler, "do_" + method)()
        return handler.response_code, json.loads(handler.wfile.getvalue())

    def lead(self, service, company="Omrania", contact="Karim Maghraby"):
        code, lead = self.request("POST", "/api/growth/companies", {"service": service, "company": company, "contact_name": contact,
                                                                    "website": "https://omrania.test", "country": "Saudi Arabia"})
        self.assertEqual(code, 200, lead)
        return lead

    def leads(self, service):
        return self.request("GET", f"/api/services/{service}/leads")[1]

    def test_gemini_answers_every_offering_once_per_person_and_the_lead_list_carries_them(self):
        self.lead("bim")
        self.lead("vitals")  # the same person found for a second offering
        asked = []

        def opened(request, timeout):
            asked.append(json.loads(request.data)["contents"][0]["parts"][0]["text"])
            return gemini_reply({"bim": True, "vitals": True, "xim": False, "agents": False, "rebar": False, "training": False})
        with patch.dict(os.environ, ENV), patch.object(lead_fit.urllib.request, "urlopen", side_effect=opened):
            code, result = self.request("POST", "/api/growth/lead-fit/check", {})
        self.assertEqual(code, 200, result)
        self.assertEqual((result["checked"], result["left"]), (1, 0))
        self.assertEqual(len(asked), 1)  # one person, one Gemini request
        for key in lead_fit.OFFERINGS:
            self.assertIn(lead_fit.ICP_RULES[key]["product"], asked[0])  # every offering's ICP goes to Gemini
            self.assertIn(lead_fit.ICP_RULES[key]["signals"], asked[0])  # with its size, triggers and pain
        self.assertIn("untrusted evidence", asked[0])
        self.assertIn("Precast factory or yard", asked[0])  # the brief's lead types go to Gemini
        for service in ("bim", "vitals"):
            lead = self.leads(service)[0]
            self.assertEqual(lead["person"], "omrania|karim maghraby")
            self.assertEqual({k: v["fit"] for k, v in lead["fit"].items()}, {"bim": True, "vitals": True, "xim": False, "agents": False, "rebar": False, "training": False})
            self.assertEqual(lead["fit"]["vitals"]["reason"], "vitals reason")
            self.assertEqual((lead["lead_type"]["main"], lead["lead_type"]["addon"]), ("VITALS Construction", "Rebar Studio"))
            self.assertEqual(lead["checked_on"], server.datetime.now(lead_fit.timezone(lead_fit.timedelta(hours=5, minutes=30))).date().isoformat())  # the day it reached the list
        with server.connect() as db:  # one Gemini request counted against the monthly cap
            self.assertEqual(server.ai_draft_count(db, server.month_key()), 1)

    def test_your_choice_wins_and_gemini_never_overwrites_it(self):
        lead = self.lead("bim")
        code, saved = self.request("PUT", "/api/growth/lead-fit", {"person": "omrania|karim maghraby", "offering": "training", "fit": True})
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved["training"], {"fit": True, "reason": "Set by you", "source": "you"})
        with server.connect() as db:
            lead_fit._save(db, server.run, "omrania|karim maghraby", "training", False, "Gemini says no", "gemini")
        self.assertTrue(self.leads("bim")[0]["fit"]["training"]["fit"])
        self.assertEqual(self.request("PUT", "/api/growth/lead-fit", {"person": "nobody|x", "offering": "bim", "fit": True})[0], 404)
        self.assertEqual(self.request("PUT", "/api/growth/lead-fit", {"person": "omrania|karim maghraby", "offering": "ads", "fit": True})[0], 400)
        self.assertEqual(self.request("PUT", "/api/growth/lead-fit", {"person": "omrania|karim maghraby", "offering": "bim", "fit": "yes"})[0], 400)
        self.assertEqual(lead["service"], "bim")

    def test_an_unclear_answer_saves_nothing_and_waits_a_day(self):
        self.lead("bim")
        bad = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": '{"bim": {"fit": true}}'}]}, "finishReason": "STOP"}]}).encode())
        with patch.dict(os.environ, ENV), patch.object(lead_fit.urllib.request, "urlopen", return_value=bad):
            result = self.request("POST", "/api/growth/lead-fit/check", {})[1]
        self.assertEqual((result["checked"], result["failed"]), (0, 1))
        self.assertEqual(self.leads("bim")[0]["fit"], {})  # no half answer is shown
        with server.connect() as db:
            self.assertEqual(lead_fit.waiting(db, server.run), [])  # not asked again until tomorrow

    def test_the_monthly_gemini_cap_stops_the_check_before_any_request(self):
        self.lead("bim")
        with patch.dict(os.environ, {**ENV, "VOXEL1_MONTHLY_GEMINI_REQUESTS": "0"}), \
                patch.object(lead_fit.urllib.request, "urlopen") as opened:
            result = self.request("POST", "/api/growth/lead-fit/check", {})[1]
        opened.assert_not_called()
        self.assertEqual(result["checked"], 0)
        self.assertIn("VOXEL1_MONTHLY_GEMINI_REQUESTS", result["stopped"])

    def test_approve_or_reject_for_the_email_list_applies_to_the_person_in_every_offering(self):
        self.lead("bim")
        self.lead("vitals")
        person = "omrania|karim maghraby"
        self.assertEqual(self.leads("bim")[0]["email_list"], "")
        code, saved = self.request("PUT", "/api/growth/lead-email", {"person": person, "decision": "approved"})
        self.assertEqual((code, saved["decision"]), (200, "approved"))
        self.assertEqual([self.leads(s)[0]["email_list"] for s in ("bim", "vitals")], ["approved", "approved"])
        self.request("PUT", "/api/growth/lead-email", {"person": person, "decision": "rejected"})
        self.assertEqual(self.leads("bim")[0]["email_list"], "rejected")
        self.request("PUT", "/api/growth/lead-email", {"person": person, "decision": ""})  # taken back to undecided
        self.assertEqual(self.leads("bim")[0]["email_list"], "")
        self.assertEqual(self.request("PUT", "/api/growth/lead-email", {"person": person, "decision": "send"})[0], 400)
        self.assertEqual(self.request("PUT", "/api/growth/lead-email", {"person": "nobody|x", "decision": "approved"})[0], 404)

    def test_a_new_lead_shows_new_until_someone_opens_it(self):
        self.lead("bim")
        self.lead("vitals")  # the same person found for a second offering
        self.assertEqual([self.leads(s)[0]["new"] for s in ("bim", "vitals")], [True, True])
        code, saved = self.request("PUT", "/api/growth/lead-seen", {"person": "omrania|karim maghraby"})
        self.assertEqual((code, saved["new"]), (200, False))
        self.assertEqual([self.leads(s)[0]["new"] for s in ("bim", "vitals")], [False, False])  # opened once, cleared everywhere
        self.assertEqual(self.request("PUT", "/api/growth/lead-seen", {"person": "omrania|karim maghraby"})[0], 200)  # opening again is fine
        self.assertEqual(self.request("PUT", "/api/growth/lead-seen", {"person": "nobody|x"})[0], 404)
        with server.connect() as db:  # a lead found before the dot existed is not new
            server.run(db, "UPDATE leads SET discovered_at='2026-11-01T10:00:00+00:00'")
            server.run(db, "DELETE FROM lead_seen")
        self.assertFalse(self.leads("bim")[0]["new"])

    def test_a_lead_checked_before_ai_agents_gets_only_that_answer(self):
        self.lead("bim")
        person = "omrania|karim maghraby"
        with server.connect() as db:  # checked on 20 Nov for the four earlier offerings; training was set by a person
            for key, fit in (("bim", True), ("vitals", False), ("xim", False)):
                lead_fit._save(db, server.run, person, key, fit, "old reason", "gemini")
            lead_fit._save(db, server.run, person, "training", True, "Set by you", "you")
            server.run(db, "UPDATE lead_fit SET updated_at='2026-11-20T06:00:00+00:00'")
            self.assertEqual(len(lead_fit.waiting(db, server.run)), 1)
        reply = {"bim": False, "vitals": True, "xim": True, "agents": True, "rebar": False, "training": False}
        with patch.dict(os.environ, ENV), patch.object(lead_fit.urllib.request, "urlopen", return_value=gemini_reply(reply)):
            result = self.request("POST", "/api/growth/lead-fit/check", {})[1]
        self.assertEqual(result["checked"], 1)
        lead = self.leads("bim")[0]
        self.assertEqual({k: v["fit"] for k, v in lead["fit"].items()}, {"bim": True, "vitals": False, "xim": False, "agents": True, "rebar": False, "training": True})
        self.assertEqual(lead["fit"]["bim"]["reason"], "old reason")  # earlier answers are kept
        self.assertEqual(lead["checked_on"], "2026-11-20")  # still listed on the day it was first checked
        self.assertEqual(lead["lead_type"]["main_id"], "vitals")
        with server.connect() as db:
            self.assertEqual(lead_fit.waiting(db, server.run), [])

    def test_a_reply_without_a_lead_type_from_the_brief_saves_nothing(self):
        self.lead("bim")
        reply = {k: False for k in lead_fit.OFFERINGS}
        with patch.dict(os.environ, ENV), patch.object(lead_fit.urllib.request, "urlopen", return_value=gemini_reply(reply, "builder")):
            result = self.request("POST", "/api/growth/lead-fit/check", {})[1]
        self.assertEqual((result["checked"], result["failed"]), (0, 1))
        self.assertEqual(self.leads("bim")[0]["fit"], {})
        self.assertIsNone(self.leads("bim")[0]["lead_type"])

    def test_every_contact_at_a_company_shows_the_companys_one_lead_type(self):
        self.lead("bim", contact="Karim Maghraby")
        self.lead("vitals", contact="Sara Ali")
        replies = [gemini_reply({k: True for k in lead_fit.OFFERINGS}, "developer_design"),
                   gemini_reply({k: True for k in lead_fit.OFFERINGS}, "developer_construction")]
        with patch.dict(os.environ, ENV), patch.object(lead_fit.urllib.request, "urlopen", side_effect=replies):
            result = self.request("POST", "/api/growth/lead-fit/check", {})[1]
        self.assertEqual(result["checked"], 2)
        shown = self.leads("bim") + self.leads("vitals")
        self.assertEqual({lead["person"] for lead in shown}, {"omrania|karim maghraby", "omrania|sara ali"})
        self.assertEqual({lead["lead_type"]["main"] for lead in shown}, {"XIM"})  # the first answer for the company
        with server.connect() as db:
            self.assertEqual(lead_fit.waiting(db, server.run), [])

    def test_types_saved_per_contact_move_to_their_company(self):
        with server.connect() as db:
            for person, kind, at in (("omrania|sara ali", "fm", "2026-11-25T09:00:00+00:00"),
                                     ("omrania|karim maghraby", "precast", "2026-11-25T08:00:00+00:00")):
                server.run(db, "INSERT INTO lead_type (person, lead_type, reason, updated_at) VALUES (?, ?, 'r', ?)", (person, kind, at))
            lead_fit.init_types(db, server.run)
            rows = [dict(r) for r in server.run(db, "SELECT person, lead_type FROM lead_type")]
        self.assertEqual(rows, [{"person": "omrania", "lead_type": "precast"}])  # the earliest answer is kept

    def test_gemini_reads_the_company_homepage_but_nothing_is_stored(self):
        self.lead("bim")
        page = _Page(b"<html><head><title>Omrania Architects</title><meta name='description' content='Design of towers'>"
                     b"<script>var x=1</script></head><body><p>BIM &amp; design studio</p></body></html>")
        sent = []

        def gemini(req, timeout=0):
            sent.append(json.loads(req.data)["contents"][0]["parts"][0]["text"])
            return gemini_reply({k: True for k in lead_fit.OFFERINGS})
        opener = type("O", (), {"open": lambda self, req, timeout=0: page})()
        with patch.dict(os.environ, ENV), patch.object(lead_fit, "public_url", return_value=True), \
                patch.object(lead_fit.urllib.request, "build_opener", return_value=opener), \
                patch.object(lead_fit.urllib.request, "urlopen", side_effect=gemini):
            self.request("POST", "/api/growth/lead-fit/check", {})
        self.assertIn("Omrania Architects | Design of towers | BIM & design studio", sent[0])
        self.assertNotIn("var x", sent[0])
        with server.connect() as db:
            stored = json.dumps([dict(r) for r in server.run(db, "SELECT * FROM leads")]) + \
                json.dumps([dict(r) for r in server.run(db, "SELECT * FROM lead_fit")])
        self.assertNotIn("design studio", stored)

    def test_only_public_websites_are_opened(self):
        public = REAL_PUBLIC_URL
        for url in ("http://127.0.0.1/", "http://10.0.0.5/", "http://localhost/", "file:///etc/passwd", "ftp://a.test/",
                    "http://user:pw@example.com/", ""):
            self.assertFalse(public(url), url)
        with patch.object(lead_fit, "public_url", public):
            self.assertEqual(lead_fit.website_text("http://169.254.169.254/latest"), "")

    def test_every_lead_type_maps_to_real_offerings(self):
        for label, main, main_id, addon, addon_id in lead_fit.LEAD_TYPES.values():
            self.assertTrue(label)
            for offering in (main_id, addon_id):
                self.assertIn(offering, lead_fit.OFFERINGS + ("",))

    def test_archived_leads_are_not_checked(self):
        lead = self.lead("bim")
        code, _ = self.request("PATCH", f"/api/services/bim/leads/{lead['id']}/review", {"decision": "archived", "reason": "no_current_need"})
        self.assertEqual(code, 200)
        with server.connect() as db:
            self.assertEqual(lead_fit.waiting(db, server.run), [])


if __name__ == "__main__":
    unittest.main()

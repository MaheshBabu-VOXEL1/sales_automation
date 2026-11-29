import io
import json
import os
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

import provider_search
import server

REVEAL_ENV = {"APOLLO_API_KEY": "free-key", "BRAVE_SEARCH_API_KEY": "secret", "APOLLO_REVEAL_API_KEY": "paid-key",
              "APOLLO_WEBHOOK_SECRET": "hook-secret", "VOXEL1_PUBLIC_URL": "https://app.example"}
PAYLOAD = {"people": [{"id": "p", "status": "success", "phone_numbers": [
    {"raw_number": "+91 40 1111 2222", "type_cd": "work_hq"},
    {"sanitized_number": "+919500374004", "type_cd": "mobile"}]}]}


class MobileRevealSearchTest(unittest.TestCase):
    def run_search(self, env):
        calls = []

        def fake(url, _header, key, params):
            calls.append((url, key, params))
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": str(i), "name": f"Firm {i}", "website_url": f"https://firm{i}.test"} for i in range(7)]}
            if url == provider_search.BRAVE:
                domain = params["q"].split("site:", 1)[1].split(" ", 1)[0]
                return {"web": {"results": [{"url": f"https://{domain}/bim", "title": "BIM projects"}]}}
            if url.endswith("mixed_people/api_search"):
                return {"people": [{"id": "person-" + params["organization_ids[]"][0], "first_name": "Pat", "title": "BIM Manager"}]}
            if url.endswith("people/match"):
                return {"person": {"name": "Pat Example", "email": "pat@example.com", "email_status": "verified"}}
            return {"organization": {}}

        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "bim")
        return result, calls

    def test_mobile_is_requested_for_five_people_with_the_paid_key_and_a_webhook(self):
        result, calls = self.run_search(REVEAL_ENV)
        matches = [call for call in calls if call[0].endswith("people/match")]
        self.assertEqual(len(matches), 7)  # every company gets its email match; only the first five reveal a mobile
        for _url, key, params in matches[5:]:
            self.assertEqual(key, "free-key")
            self.assertEqual(params["reveal_phone_number"], "false")
            self.assertNotIn("webhook_url", params)
        for _url, key, params in matches[:5]:
            self.assertEqual(key, "paid-key")
            self.assertEqual(params["reveal_phone_number"], "true")
            self.assertEqual(params["reveal_personal_emails"], "false")
            hook = urllib.parse.urlparse(params["webhook_url"])
            self.assertEqual((hook.scheme, hook.netloc, hook.path), ("https", "app.example", "/api/apollo/phone"))
            query = urllib.parse.parse_qs(hook.query)
            self.assertEqual((query["token"], query["service"]), (["hook-secret"], ["bim"]))
        searches = [call for call in calls if call[0].endswith(("mixed_companies/search", "mixed_people/api_search"))]
        self.assertTrue(all(key == "free-key" for _url, key, _params in searches))  # searching stays on the free account
        self.assertEqual(result["companies"][0]["email"], "pat@example.com")
        self.assertEqual(result["companies"][0]["contact_phone"], "")  # the number arrives later, by webhook
        self.assertEqual(result["companies"][5]["email"], "pat@example.com")  # the sixth still gets its email, on the free key

    def test_without_the_paid_key_nothing_is_revealed(self):
        result, calls = self.run_search({k: v for k, v in REVEAL_ENV.items() if not k.startswith("APOLLO_REVEAL")})
        matches = [(key, params) for url, key, params in calls if url.endswith("people/match")]
        self.assertEqual(len(matches), 7)  # the email match still happens for everyone, on the free key
        for key, params in matches:
            self.assertEqual((key, params["reveal_phone_number"]), ("free-key", "false"))
            self.assertNotIn("webhook_url", params)
        self.assertEqual(result["companies"][0]["email"], "pat@example.com")

    def test_budget_estimate_does_not_add_the_reveals(self):
        # Every lookup already makes its people/match request; the reveal only changes which key it uses.
        self.assertEqual(provider_search.estimate_requests({})["apollo"], 21)
        self.assertEqual(provider_search.estimate_requests(REVEAL_ENV)["apollo"], 21)

    def test_best_mobile_prefers_a_mobile_and_ignores_junk(self):
        self.assertEqual(provider_search.best_mobile(PAYLOAD), "+919500374004")
        self.assertEqual(provider_search.best_mobile({"people": [{"phone_numbers": [{"raw_number": "+91 40 1111 2222"}]}]}), "+91 40 1111 2222")
        self.assertEqual(provider_search.best_mobile({"people": [{"phone_numbers": [{"raw_number": "<script>"}]}]}), "")
        self.assertEqual(provider_search.best_mobile({"people": "x"}), "")
        self.assertEqual(provider_search.best_mobile([]), "")


class PhoneWebhookTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()
        company = {"source_id": "apollo/abc", "company": "Alpha", "category": "architecture", "city": "", "country": "India", "email": None,
                   "phone": "+91 1", "website": "https://alpha.test", "source_url": "https://alpha.test", "contact_name": "Pat Lee"}
        server.persist_discovery("bim", {"companies": [company], "coverage": []})

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def post(self, query, body):
        data = json.dumps(body).encode()
        handler = object.__new__(server.Handler)
        handler.path = "/api/apollo/phone?" + query
        handler.headers = {"Content-Length": str(len(data))}
        handler.rfile, handler.wfile = io.BytesIO(data), io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda *_: None
        handler.end_headers = lambda: None
        with patch.dict(os.environ, {"APOLLO_WEBHOOK_SECRET": "hook-secret"}), \
                patch.object(server, "AUTH_USER", "team"), patch.object(server, "AUTH_PASSWORD", "secret"), patch.object(server, "PUBLIC_NO_AUTH", False):
            handler.do_POST()
        return handler.response_code, json.loads(handler.wfile.getvalue())

    def saved_phone(self):
        with server.connect() as db:
            return server.run(db, "SELECT contact_phone, phone FROM leads WHERE source_id='apollo/abc'").fetchone()

    def test_apollo_posts_the_mobile_with_the_secret_and_it_is_saved_on_the_lead(self):
        code, body = self.post("token=hook-secret&service=bim&lead=apollo%2Fabc", PAYLOAD)
        self.assertEqual((code, body), (200, {"ok": True, "saved": True}))
        row = self.saved_phone()
        self.assertEqual((row["contact_phone"], row["phone"]), ("+919500374004", "+91 1"))  # the company line is untouched

    def test_wrong_or_missing_secret_is_refused_and_saves_nothing(self):
        for query in ("token=wrong&service=bim&lead=apollo%2Fabc", "service=bim&lead=apollo%2Fabc"):
            code, _ = self.post(query, PAYLOAD)
            self.assertEqual(code, 403)
        self.assertEqual(self.saved_phone()["contact_phone"], "")

    def test_unknown_lead_and_empty_answer_save_nothing(self):
        self.assertEqual(self.post("token=hook-secret&service=bim&lead=apollo%2Fnope", PAYLOAD)[1]["saved"], False)
        self.assertEqual(self.post("token=hook-secret&service=bim&lead=apollo%2Fabc", {"people": []})[1]["saved"], False)
        self.assertEqual(self.post("token=hook-secret&service=bad&lead=apollo%2Fabc", PAYLOAD)[0], 400)
        self.assertEqual(self.saved_phone()["contact_phone"], "")


if __name__ == "__main__":
    unittest.main()

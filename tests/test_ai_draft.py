import gc
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai_draft
import provider_search
import server

ENV = {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "2"}
GOOD = {"title": "BIM support for Example Architects", "body": "Hello,\n\nWould a short call be useful?\n\nThe Voxel1 team", "model": "gemini-test"}


class AiDraftTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()
        with server.connect() as db:
            self.lead = server.run(db, """INSERT INTO leads (service, source_id, company, category, city, country, source_url, discovered_at, updated_at)
                VALUES ('bim', 'manual/1', 'Example Architects', 'architecture', '', 'India', 'https://example.test', 'x', 'x') RETURNING id""").fetchone()["id"]

    def tearDown(self):
        server.DB_PATH = self.old_db
        gc.collect()  # Exception tracebacks can hold the SQLite file open on Windows.
        self.temp.cleanup()

    def request(self, path, body):
        data = json.dumps(body).encode()
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(data))}
        handler.rfile = io.BytesIO(data)
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        handler.authorized = lambda: True
        handler.same_origin_write = lambda: True
        handler.do_POST()
        return handler.response_code, json.loads(handler.wfile.getvalue())

    def draft(self, body=None):
        return self.request(f"/api/services/bim/leads/{self.lead}/ai-draft", body or {"purpose": "First contact"})

    def usage(self):
        with server.connect() as db:
            return server.ai_draft_count(db, server.month_key())

    def test_draft_saved_as_pending_outreach_and_counted(self):
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft", return_value=GOOD) as write:
            code, item = self.draft()
        self.assertEqual(code, 200)
        self.assertEqual((item["kind"], item["state"], item["channel"], item["label"]), ("outreach", "pending", "Email", "First contact"))
        self.assertEqual(item["lead_id"], self.lead)
        self.assertEqual(write.call_args.args[0]["company"], "Example Architects")
        self.assertEqual(self.usage(), 1)

    def test_waiting_drafts_are_rewritten_from_the_approved_email_and_new_ones_follow_it(self):
        import growth
        import playbook
        env = {**ENV, "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}
        def item(title, state):
            with server.connect() as db:
                row = growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "lead_id": self.lead, "title": title, "body": "Old text.", "channel": "Email", "label": "First contact"})
                if state != "pending":
                    server.run(db, "UPDATE growth_items SET state=?, updated_at='2099-01-01' WHERE id=?", (state, row["id"]))
                return row["id"]
        with server.connect() as db:
            self.assertTrue(playbook.queue_rewrites(db, server.run).startswith("could not rewrite drafts"))  # nothing approved to copy yet
        approved = item("Cutting steel waste", "approved")
        waiting = [item("Saving on structural steel", "pending"), item("Saving on structural steel", "pending")]
        with server.connect() as db:
            said = playbook.queue_rewrites(db, server.run)
        self.assertIn("rewriting 2 drafts to match 'Cutting steel waste'", said)
        new = {"title": "Cutting steel waste", "body": "Dear Asha Rao,\n\nNew text.\n\nKind regards,", "model": "gemini-test"}
        import email_learn
        with patch.dict(os.environ, env), patch.object(ai_draft, "write_draft", return_value=new) as write,                 patch.object(email_learn, "write_first", return_value=None):  # the usual writer's path (learning writer: test_subject_lab)
            self.assertEqual(playbook.rewrite_tick(server), 2)
            self.assertEqual({k: write.call_args.args[-1][k] for k in ("subject", "body")}, {"subject": "Cutting steel waste", "body": "Old text."})  # the approved email is the model
            self.assertEqual(playbook.rewrite_tick(server), 0)  # each draft once
        with server.connect() as db:
            rows = [dict(r) for r in server.run(db, f"SELECT title, body, state FROM growth_items WHERE id IN ({waiting[0]}, {waiting[1]}, {approved})")]
        self.assertEqual(sorted((r["title"], r["state"]) for r in rows), [("Cutting steel waste", "approved"), ("Cutting steel waste", "pending"), ("Cutting steel waste", "pending")])
        self.assertIn("New text.", [r["body"] for r in rows if r["state"] == "pending"][0])
        prompt_text = ai_draft.model_instruction({"subject": "Cutting steel waste", "body": "Old text."})
        self.assertIn('"Cutting steel waste"', prompt_text)

    def test_the_agent_changes_waiting_drafts_as_the_owner_says(self):
        # Sir, 30 Nov: "Fix all email subjects ... customised ... add company name". The agent had said it can't.
        import growth
        import playbook
        env = {**ENV, "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}
        with server.connect() as db:
            server.run(db, "UPDATE leads SET contact_name='Bhanu Naidu' WHERE id=?", (self.lead,))
            ids = [growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "lead_id": self.lead, "title": "Saving on structural steel",
                                                           "body": "Dear Bhanu Naidu,\n\nShort text.\n\nKind regards,\n\nReply STOP and we won't email you again.", "channel": "Email", "label": "First contact"})["id"] for _ in range(2)]
            said = playbook._apply(db, server.run, [{"type": "edit_drafts", "instruction": "Customised subject with the company name; keep the body"}], set())
        self.assertIn("changing 2 drafts as you said", said[0])
        seen = []
        def fake(text):
            seen.append(text)
            return {"subject": "Steel savings for Example Architects", "body": "Dear Bhanu Naidu,\n\nShort text.\n\nKind regards,\n\nReply STOP and we won't email you again."}
        real = ai_draft.revise_draft
        with patch.dict(os.environ, env), patch.object(ai_draft, "revise_draft", lambda *a, **k: real(*a, **{**k, "ask": fake})):
            self.assertEqual(playbook.rewrite_tick(server), 2)
        self.assertIn("Customised subject with the company name", seen[0])
        self.assertIn("Change ONLY what it asks", seen[0])
        with server.connect() as db:
            titles = {r["title"] for r in server.run(db, f"SELECT title FROM growth_items WHERE id IN ({ids[0]}, {ids[1]})")}
            self.assertEqual(titles, {"Steel savings for Example Architects"})
            self.assertTrue(playbook.queue_edits(db, server.run, "x", who="Nobody Here").startswith("could not edit drafts"))

    def test_no_gemini_limit_blocks_before_any_request(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}, clear=True), patch.object(ai_draft, "write_draft") as write:
            code, body = self.draft()
        self.assertEqual(code, 409)
        self.assertIn("VOXEL1_MONTHLY_GEMINI_REQUESTS", body["error"])
        write.assert_not_called()

    def test_monthly_limit_is_enforced_and_failures_still_count(self):
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft", side_effect=provider_search.ProviderError("down")):
            self.assertEqual(self.draft()[0], 502)
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft", return_value=GOOD):
            self.assertEqual(self.draft()[0], 200)
            code, body = self.draft()
        self.assertEqual(code, 200)
        self.assertTrue(body["reused"])
        self.assertEqual(self.usage(), 2)
        with server.connect() as db:
            self.assertEqual(server.run(db, "SELECT COUNT(*) AS n FROM growth_items").fetchone()["n"], 1)

    def test_follow_up_needs_an_approved_message(self):
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft") as write:
            code, body = self.draft({"purpose": "Follow-up"})
        self.assertEqual(code, 400)
        write.assert_not_called()

    def test_first_contact_reuses_pending_output_without_another_request(self):
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft", return_value=GOOD) as write:
            first = self.draft()[1]
            second = self.draft()[1]
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["reused"])
        self.assertEqual(write.call_count, 1)
        self.assertEqual(self.usage(), 1)

    def test_paused_and_rejected_leads_are_refused(self):
        with server.connect() as db:
            server.run(db, "UPDATE leads SET review_decision='rejected' WHERE id=?", (self.lead,))
        with patch.dict(os.environ, ENV), patch.object(ai_draft, "write_draft") as write:
            self.assertEqual(self.draft()[0], 400)
        write.assert_not_called()

    def test_hard_rules_discard_unsafe_drafts(self):
        for text in ("We offer a 20% discount.", "Rates start at $40 per hour."):
            self.assertTrue(ai_draft.check_rules("Subject", text), text)
        # Real proof and a city are allowed (sir, 29 Nov: he never set "no case studies" or "no city name").
        for text in ("On a Hyderabad tower we found 19 t to correct in 385 t of steel.", "We worked with developers across India."):
            self.assertFalse(ai_draft.check_rules("Subject", text), text)
        self.assertFalse(ai_draft.check_rules("BIM support", "Would a short call be useful? The Voxel1 team, India."))

    def test_unsafe_model_output_raises_and_hidden_names_are_dropped(self):
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps({"subject": "Hi", "body": "A discount for you!"})}]}}]}

        class Response(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        sent = {}
        def opened(req, timeout):
            sent["body"] = json.loads(req.data)
            return Response(json.dumps(reply).encode())

        lead = {"company": "Example", "contact_name": "Al***x", "category": "business"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(ai_draft.urllib.request, "urlopen", side_effect=opened):
            with self.assertRaises(provider_search.ProviderError):
                ai_draft.write_draft(lead, "training", "First contact")
        # A hidden name is no name: no email is written (sir, 29 Nov: always 'Dear <first name> <last name>,').
        self.assertNotIn("body", sent)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(ai_draft.urllib.request, "urlopen", side_effect=opened):
            with self.assertRaises(provider_search.ProviderError):
                ai_draft.write_draft({**lead, "contact_name": "Alex Roy"}, "training", "First contact")
        prompt = sent["body"]["contents"][0]["parts"][0]["text"]
        self.assertIn("Alex Roy", prompt)
        self.assertNotIn('"industry"', prompt)


class VoiceRulesTest(unittest.TestCase):
    def test_drafts_that_sound_like_a_small_or_location_first_company_are_refused(self):
        for text in ("I am writing on behalf of Voxel1.", "Voxel1 is an Indian-based company.", "We are a small team in India.",
                     "I hope this email finds you well.", "My name is Ravi from Voxel1.", "Voxel1, based in India, helps..."):
            self.assertTrue(ai_draft.check_rules("Hello", text), text)
        self.assertEqual(ai_draft.check_rules("Your tower in design", "Your new tower is moving into design. Would a short call help?"), "")
        self.assertIn("Autodesk", ai_draft.VOICE)


if __name__ == "__main__":
    unittest.main()

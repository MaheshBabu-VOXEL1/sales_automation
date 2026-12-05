import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import growth
import outlook
import play_engine
import sellers
import server
import threads

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class ThreadsTest(unittest.TestCase):
    """One conversation per person: what we sent, what they replied, where the lead stands."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False),
                        patch.object(server, "AUTH_USER", "owner"), patch.object(server, "AUTH_PASSWORD", "pw"),
                        patch.dict(os.environ, {"OUTLOOK_CLIENT_ID": "id", "OUTLOOK_CLIENT_SECRET": "s", "OUTLOOK_TENANT_ID": "t",
                                                "OUTLOOK_REDIRECT_URI": "https://example.test/api/outlook/callback", "OUTLOOK_TOKEN_KEY": Fernet.generate_key().decode()})]
        for p in self.patches:
            p.start()
        os.environ.pop("GEMINI_API_KEY", None)
        server.init_db()
        with closing(server.connect()) as db, db:
            self.mirah = sellers.add(db, server.run, {"name": "Mirah Sen", "email": "mirah.s@voxel1.ai"})
            sellers.save(db, server.run, self.mirah["id"], {"state": "ready"})
            sellers.assign(db, server.run, "R2", self.mirah["id"])
            self.lead = growth.add_company(db, server.run, {"service": "rebar", "company": "KNR Constructions", "contact_name": "S Reddy", "email": "s@knr.example", "country": "India"}, server.log_event)
            play_engine.link(db, server.run, self.lead["id"], "R2", "search")
        tokens = outlook.cipher().encrypt(json.dumps({"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}).encode()).decode()
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, 'mirah.s@voxel1.ai', ?, 1)", (sellers.account_of(self.mirah["id"]), tokens))

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cur = server.run(db, statement, values)
            return [dict(r) for r in cur] if cur.description else []

    def email(self, label, title):
        with closing(server.connect()) as db, db:
            item = growth.save_item(db, server.run, None, {"service": "rebar", "kind": "outreach", "title": title, "body": "Hello.", "channel": "Email", "lead_id": self.lead["id"], "label": label})
            item = growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]})
        outlook.queue(server, {"item_id": item["id"], "revision": item["revision"], "recipient": "s@knr.example", "timezone": "UTC", "permission_confirmed": True})
        return item

    def status(self):
        with closing(server.connect()) as db:
            return threads.all_threads(db, server.run).get(self.lead["id"])

    def test_the_first_email_starts_a_thread_and_the_follow_up_replies_to_it(self):
        self.email("First contact", "Steel on your next package")
        self.assertEqual(self.status()["status"], "Email going out")
        calls = []

        def fake_http(url, *, form=None, token=None, data=None, method=None, extra=None):
            calls.append((method or "POST", url.rsplit("/v1.0", 1)[1], data))
            if url.endswith("/me/messages"):
                return 201, {"id": "MSG1", "conversationId": "CONV1"}
            if url.endswith("/createReply"):
                return 201, {"id": "DRAFT2", "conversationId": "CONV1"}
            return 202, {}
        with patch.object(outlook, "http", fake_http), patch("playbook.send_rules", return_value={"cap": 9}), patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
            self.assertEqual(self.status()["status"], "Emailed · no reply yet")
            self.email("Follow-up", "Re: Steel on your next package")
            outlook.tick(server, datetime.now(timezone.utc) + __import__("datetime").timedelta(minutes=10))  # a mailbox waits a few minutes between emails
        paths = [c[1] for c in calls]
        self.assertEqual(paths[:2], ["/me/messages", "/me/messages/MSG1/send"])
        self.assertIn("/me/messages/MSG1/createReply", paths)  # the follow-up is a reply in the same thread
        self.assertEqual(self.sql("SELECT conversation_id FROM outlook_queue ORDER BY created_at")[0]["conversation_id"], "CONV1")
        th = self.status()
        self.assertEqual([x["label"] for x in th["items"]], ["First contact", "Follow-up"])
        self.assertEqual(th["items"][0]["who"], "Mirah Sen")

    def test_a_reply_is_matched_by_thread_sorted_and_moves_the_stage(self):
        self.email("First contact", "Steel on your next package")
        self.sql("UPDATE outlook_queue SET state='accepted', attempted_at=?, conversation_id='CONV9'", (datetime.now(timezone.utc).isoformat(),))
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        reply = [{"id": "r1", "from": {"emailAddress": {"address": "assistant@knr.example"}}, "subject": "Re: Steel", "conversationId": "CONV9",
                  "bodyPreview": "Not interested, thanks.", "receivedDateTime": now}]
        sellers.read_inboxes(server, fetch=lambda s, since: reply)  # someone else at KNR answered in the same thread
        th = self.status()
        self.assertEqual(th["stage"], "lost")
        self.assertEqual(th["status"], "Lost")
        self.assertEqual(th["items"][-1]["label"], "Not interested")
        self.assertEqual(self.sql("SELECT status FROM leads WHERE id=?", (self.lead["id"],))[0]["status"], "not_interested")

    def test_a_positive_reply_makes_the_lead_engaged(self):
        self.email("First contact", "Steel on your next package")
        self.sql("UPDATE outlook_queue SET state='accepted', conversation_id='C1'")
        sellers.read_inboxes(server, ask=lambda text: {"kind": "positive", "reason": "wants a call"},
                             fetch=lambda s, since: [{"id": "r2", "from": {"emailAddress": {"address": "s@knr.example"}}, "subject": "Re", "conversationId": "C1",
                                                      "bodyPreview": "Interested, call me tomorrow", "receivedDateTime": datetime.now(timezone.utc).isoformat()}])
        th = self.status()
        self.assertEqual((th["stage"], th["status"]), ("engaged", "Answer within 2 hours"))  # a yes gets an answer fast
        sellers.read_sent(server, fetch=lambda s, since: [{"id": "mine1", "conversationId": "C1", "sentDateTime": datetime.now(timezone.utc).isoformat()}])
        self.assertEqual(self.status()["status"], "Engaged")  # Mirah answered from Outlook
        with closing(server.connect()) as db:
            import playbook
            self.assertEqual(playbook.play_links(db, server.run)["play_stats"]["R2"]["replies"], 1)

    def test_no_reply_for_three_days_drafts_a_follow_up(self):
        item = self.email("First contact", "Steel on your next package")
        old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
        self.sql("UPDATE growth_items SET state='done', updated_at=? WHERE id=?", (old, item["id"]))
        self.sql("UPDATE outlook_queue SET state='accepted', attempted_at=?", (old,))
        self.assertTrue(self.status()["status"].startswith("Emailed 4 days ago"))
        asked = []
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(server, "ai_draft_lead", lambda svc, lid, p: asked.append(p["purpose"]) or {"id": 1}):
            self.assertEqual(play_engine.draft_followups(server), 1)
        self.assertEqual(asked, ["Follow-up"])

    def test_a_follow_up_that_cannot_be_written_is_not_asked_for_every_minute(self):
        item = self.email("First contact", "Steel on your next package")
        old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
        self.sql("UPDATE growth_items SET state='done', updated_at=? WHERE id=?", (old, item["id"]))
        asked = []

        def fails(svc, lid, p):
            asked.append(lid)
            raise ValueError("Gemini returned nothing usable")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(server, "ai_draft_lead", fails):
            self.assertEqual(play_engine.draft_followups(server), 0)
            self.assertEqual(play_engine.draft_followups(server), 0)  # the next minute: not asked again
        self.assertEqual(asked, [self.lead["id"]])
        self.sql("UPDATE pb_ticks SET last=? WHERE name LIKE 'followup:%'", (old,))  # six hours later it is tried again
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(server, "ai_draft_lead", lambda svc, lid, p: {"id": 1}):
            self.assertEqual(play_engine.draft_followups(server), 1)

    def test_a_mailbox_that_cannot_be_read_shows_on_the_status_until_it_reads_again(self):
        import ops_status

        def broken(s, since):
            raise OSError("Graph answered 403")
        sellers.read_inboxes(server, fetch=broken)
        errors = ops_status.status(server.connect, server.run)["step_errors"]
        self.assertIn("403", errors["inbox:Mirah Sen"])
        sellers.read_inboxes(server, fetch=lambda s, since: [])
        self.assertNotIn("inbox:Mirah Sen", ops_status.status(server.connect, server.run)["step_errors"])

    def test_the_real_mailbox_addresses_can_be_sent(self):
        import http.client
        urls = []

        def fake_http(url, **kw):
            self.assertIsNone(http.client._contains_disallowed_url_pchar_re.search(url), url)  # 5 Dec: a space made every read fail
            urls.append(url)
            return 200, {"value": []}
        with patch.object(outlook, "access_token", lambda *a: "t"), patch.object(outlook, "http", fake_http):
            sellers.read_inboxes(server)
            sellers.read_sent(server)
        self.assertEqual([u.split("?")[0].rsplit("/", 2)[-2] for u in urls], ["inbox", "sentitems"])

    def test_an_old_step_error_clears_once_the_step_runs_again(self):
        import ops_status
        with closing(server.connect()) as db, db:
            ops_status.step_failed(db, server.run, "play_briefs", ValueError("old trouble"))
        with patch.object(server.playbook, "scan_linkedin", lambda db, run: 0), patch.object(server.playbook, "weekly_tick", lambda *a, **k: 0):
            server._playbook_tick()
        self.assertNotIn("play_briefs", ops_status.status(server.connect, server.run)["step_errors"])

    def test_a_lead_emailed_today_with_a_profile_joins_linkedin_to_connect(self):
        import playbook
        self.sql("UPDATE leads SET contact_linkedin='https://www.linkedin.com/in/sreddy' WHERE id=?", (self.lead["id"],))
        item = self.email("First contact", "Steel on your next package")
        with closing(server.connect()) as db, db:
            self.assertEqual(playbook.scan_linkedin(db, server.run), 0)  # not before the email goes out
        self.sql("UPDATE growth_items SET state='done' WHERE id=?", (item["id"],))
        with closing(server.connect()) as db, db:
            self.assertEqual(playbook.scan_linkedin(db, server.run), 1)
            self.assertEqual(playbook.scan_linkedin(db, server.run), 0)  # once
        self.assertEqual(self.sql("SELECT stage FROM pb_linkedin WHERE lead_id=?", (self.lead["id"],))[0]["stage"], "to_connect")

    def test_three_emails_then_stop(self):
        first = self.email("First contact", "Steel on your next package")
        follow = self.email("Follow-up", "Re: Steel on your next package")
        old, older = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(), (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
        self.sql("UPDATE growth_items SET state='done', updated_at=? WHERE id=?", (older, first["id"]))
        self.sql("UPDATE growth_items SET state='done', updated_at=? WHERE id=?", (old, follow["id"]))
        self.assertTrue(self.status()["status"].startswith("Followed up 5 days ago"))
        asked = []
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(server, "ai_draft_lead", lambda svc, lid, p: asked.append(p["purpose"]) or {"id": 1}):
            self.assertEqual(play_engine.draft_followups(server), 1)
        self.assertEqual(asked, ["Last follow-up"])
        last = self.email("Last follow-up", "Re: Steel on your next package")
        self.sql("UPDATE growth_items SET state='done', updated_at=? WHERE id=?", (old, last["id"]))
        self.sql("UPDATE outlook_queue SET state='accepted'")
        self.assertEqual(self.status()["status"], "Emailed 3 times · no reply")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(server, "ai_draft_lead", lambda svc, lid, p: asked.append(p["purpose"]) or {"id": 1}):
            self.assertEqual(play_engine.draft_followups(server), 0)  # then nothing more


if __name__ == "__main__":
    unittest.main()

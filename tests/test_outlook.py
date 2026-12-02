import json
import io
import base64
import os
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import growth
import outlook
import server


class OutlookTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"),
                        patch.object(server, "AUTH_USER", "owner"), patch.object(server, "AUTH_PASSWORD", "test-password"),
                        patch.object(server, "PUBLIC_NO_AUTH", False), patch.dict(os.environ, {
                            "OUTLOOK_CLIENT_ID": "test-id", "OUTLOOK_CLIENT_SECRET": "test-secret",
                            "OUTLOOK_TENANT_ID": "tenant", "OUTLOOK_REDIRECT_URI": "https://example.test/api/outlook/callback",
                            "OUTLOOK_TOKEN_KEY": Fernet.generate_key().decode()})]
        for p in self.patches:
            p.start()
        server.init_db()
        with closing(server.connect()) as _db, _db:
            server.run(_db, "DELETE FROM pb_play_seller")
            # Sir, 1 Dec: nothing automated goes from the main mailbox, so these emails go from a seller who is sending
            # (the default sender, past her warm-up, 5 a day).
            import playbook
            import sellers
            self.seller = sellers.add(_db, server.run, {"name": "Mirah Sen", "email": "mirah.s@voxel1.ai"})
            server.run(_db, "UPDATE pb_sellers SET state='ready', ready_at='2026-01-01T00:00:00+00:00', daily_max=5, title='', phone='' WHERE id=?", (self.seller["id"],))
            playbook.set_rule(_db, server.run, {"key": "default_sender", "value": "Mirah"})
            self.seller_account = sellers.account_of(self.seller["id"])
        self.instant = datetime(2026, 10, 15, 10, tzinfo=timezone.utc)
        self.account()
        self.account(account=self.seller_account)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cursor = server.run(db, statement, values)
            # PostgreSQL cursors for INSERT/UPDATE have no rows to iterate; SQLite's are empty.
            return [dict(r) for r in cursor] if cursor.description else []

    def account(self, tested=True, account=1):
        encrypted = outlook.cipher().encrypt(json.dumps({"access_token": "access-secret", "refresh_token": "refresh-secret", "expires_at": time.time() + 3600}).encode()).decode()
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET tokens=excluded.tokens, tested=excluded.tested", (account, outlook.SENDER, encrypted, int(tested)))

    def approved(self, index=1):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "bim", "company": f"Firm {index}", "email": f"person{index}@firm{index}.example.test"}, server.log_event)
            item = growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "title": "BIM support", "body": "A reviewed message.", "channel": "Email", "lead_id": lead["id"]})
            return growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]}), lead

    def queue(self, item, lead):
        return outlook.queue(server, {"item_id": item["id"], "revision": item["revision"], "recipient": lead["email"], "timezone": "UTC", "permission_confirmed": True})

    def test_existing_approvals_do_not_send_until_explicitly_queued(self):
        item, lead = self.approved()
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            send.assert_not_called()
        with self.assertRaises(ValueError):
            outlook.queue(server, {"item_id": item["id"], "revision": item["revision"], "recipient": lead["email"], "timezone": "UTC"})
        self.queue(item, lead)
        with self.assertRaises(ValueError):
            self.queue(item, lead)
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            outlook.tick(server, self.instant)
            # The signature from Rules goes under every email (who it is from).
            send.assert_called_once()
            token, to, subject, body = send.call_args.args[:4]
            self.assertEqual((token, to, subject), ("access-secret", lead["email"], item["title"]))
            self.assertEqual(body, item["body"] + "\n\n**Mirah Sen**\nBusiness Development Manager\n**Voxel1 Construction Technologies**\nBIM · XIM · Vitals · Rebar Studio\nwww.voxel1.com")
        self.assertEqual(self.sql("SELECT state FROM outlook_queue")[0]["state"], "accepted")
        self.assertEqual(self.sql("SELECT state FROM growth_items")[0]["state"], "done")

    def test_pause_and_recipient_hours_wait_then_stale_approval_cancels(self):
        item, lead = self.approved()
        self.queue(item, lead)
        self.sql("UPDATE growth_settings SET paused=1 WHERE service='global'")
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            self.sql("UPDATE growth_settings SET paused=0 WHERE service='global'")
            outlook.tick(server, datetime(2026, 10, 15, 3, tzinfo=timezone.utc))
            outlook.tick(server, datetime(2026, 10, 17, 10, tzinfo=timezone.utc))
            send.assert_not_called()
        with closing(server.connect()) as db, db:
            growth.save_item(db, server.run, item["id"], {**item, "body": "Changed message"})
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            send.assert_not_called()
        self.assertEqual(self.sql("SELECT state FROM outlook_queue")[0]["state"], "cancelled")

    def test_the_last_check_before_sending_fixes_a_bad_subject_and_a_bad_thread_is_not_continued(self):
        # Sir, 1 Dec: "A shit subject went to a very important potential client" (AFCONS, "Hand made ... Group Company").
        item, lead = self.approved(1)
        long_name = "AFCONS Infrastructure Limited - A Shapoorji Pallonji Group Company"
        self.sql("UPDATE leads SET company=? WHERE id=?", (long_name, lead["id"]))
        self.sql("UPDATE growth_items SET title=?, label='First contact' WHERE id=?", (f"Hand made Bar Bending Schedules at {long_name}", item["id"]))
        item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        self.queue(item, lead)
        self.sql("UPDATE outlook_queue SET subject=?", (f"Hand made Bar Bending Schedules at {long_name}",))
        sent = []
        with patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append((subject, reply_to)) or ("M1", "C1")):
            outlook.tick(server, self.instant)
        self.assertEqual(sent[0], ("Saving on structural steel", ""))  # "hand made" is ruled out: the approved subject went
        with closing(server.connect()) as db:
            self.assertEqual(outlook.safe_subject(db, server.run, f"Bar Bending Schedules for {long_name}", {"company": long_name}),
                             "Bar Bending Schedules for AFCONS Infrastructure")
            self.assertEqual(outlook.safe_subject(db, server.run, "Re: Steel at AFCONS Infrastructure Limited", {"company": long_name}),
                             "Re: Steel at AFCONS Infrastructure")
        # A first email that went with a bad subject is not replied to: the follow-up starts a fresh, clean email.
        self.sql("UPDATE outlook_queue SET subject=?", (f"Hand made Bar Bending Schedules at {long_name}",))
        with closing(server.connect()) as db, db:
            follow = growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "title": "Re: Hand made Bar Bending Schedules", "body": "A short follow-up.",
                                                             "channel": "Email", "label": "Follow-up", "lead_id": lead["id"]})
            follow = growth.save_item(db, server.run, follow["id"], {"action": "approve", "revision": follow["revision"]})
        self.queue(follow, lead)
        from datetime import timedelta
        with patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append((subject, reply_to)) or ("M2", "C2")):
            outlook.tick(server, self.instant + timedelta(minutes=10))
        self.assertEqual(sent[1], ("Saving on structural steel", ""))

    def test_nothing_automated_goes_from_the_main_mailbox(self):
        # Sir, 1 Dec: "If anything goes from my email, it's by my choice and manually done."
        item, lead = self.approved()
        import playbook
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "default_sender", "value": ""})
        with self.assertRaisesRegex(ValueError, "Nothing goes from your own mailbox"):
            self.queue(item, lead)
        # An email queued on the main mailbox earlier is never sent from it; once someone sends for it, it moves to them.
        self.sql("INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at, sender) "
                 "VALUES ('old', ?, ?, 'bim', ?, 'S', 'B', 'UTC', 'queued', '', 1)", (item["id"], item["revision"], lead["email"]))
        with patch.object(outlook, "send") as main, patch.object(outlook, "send_threaded", return_value=("M", "C")) as seller:
            outlook.tick(server, self.instant)
            main.assert_not_called()
            seller.assert_not_called()
            self.assertIn("Sales team", self.sql("SELECT result FROM outlook_queue WHERE id='old'")[0]["result"])
            with closing(server.connect()) as db, db:
                playbook.set_rule(db, server.run, {"key": "default_sender", "value": "Mirah"})
            outlook.tick(server, self.instant)
            main.assert_not_called()
            seller.assert_called_once()
        self.assertEqual(self.sql("SELECT sender FROM outlook_queue WHERE id='old'")[0]["sender"], self.seller_account)

    def test_one_address_gets_one_first_email(self):
        # The same person saved twice (two lead records, one address): only the first first-email goes out.
        first, lead = self.approved(1)
        with closing(server.connect()) as db, db:
            twin = growth.add_company(db, server.run, {"service": "rebar", "company": "Firm 1", "email": lead["email"].upper()}, server.log_event)
            server.run(db, "UPDATE leads SET email=? WHERE id=?", (lead["email"], twin["id"]))
            twin = dict(server.run(db, "SELECT * FROM leads WHERE id=?", (twin["id"],)).fetchone())
            draft = growth.save_item(db, server.run, None, {"service": "rebar", "kind": "outreach", "title": "Other", "body": "Another message.", "channel": "Email",
                                                            "label": "First contact", "lead_id": twin["id"]})
            second = growth.save_item(db, server.run, draft["id"], {"action": "approve", "revision": draft["revision"]})
        self.sql("UPDATE growth_items SET label='First contact'")
        first = self.sql("SELECT * FROM growth_items WHERE id=?", (first["id"],))[0]
        self.queue(first, lead)
        self.queue(second, twin)
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            outlook.tick(server, self.instant)
            self.assertEqual(send.call_count, 1)
        states = {r["item_id"]: (r["state"], r["result"]) for r in self.sql("SELECT item_id, state, result FROM outlook_queue")}
        self.assertEqual(states[second["id"]], ("cancelled", "Not sent: this person already had an email from us."))

    def test_provider_timeout_does_not_retry_or_mark_sent(self):
        item, lead = self.approved()
        self.queue(item, lead)
        with patch.object(outlook, "send_threaded", side_effect=RuntimeError("Timeout")) as send:
            outlook.tick(server, self.instant)
            outlook.tick(server, self.instant)
            self.assertEqual(send.call_count, 1)
        self.assertEqual(self.sql("SELECT state FROM outlook_queue")[0]["state"], "uncertain")
        self.assertEqual(self.sql("SELECT state FROM growth_items")[0]["state"], "approved")

    def test_one_company_hears_from_us_once_a_week(self):
        with closing(server.connect()) as db, db:
            people = [growth.add_company(db, server.run, {"service": "bim", "company": "Same Co", "contact_name": name, "email": f"{name}@same.example.test"}, server.log_event) for name in ("a", "b")]
            items = []
            for lead in people:
                item = growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "title": "BIM support", "body": "A reviewed message.", "channel": "Email", "lead_id": lead["id"]})
                items.append(growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]}))
        for item, lead in zip(items, people):
            self.queue(item, lead)
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            self.assertEqual(send.call_count, 1)  # the second person at the same company waits
        waiting = self.sql("SELECT result FROM outlook_queue WHERE state='queued'")
        self.assertEqual(len(waiting), 1)
        self.assertIn("last 7 days", waiting[0]["result"])

    def test_daily_cap_counts_attempts(self):
        for index in range(6):
            self.queue(*self.approved(index))
        from datetime import timedelta
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            for k in range(10):  # one every few minutes, not all at once
                outlook.tick(server, self.instant + timedelta(minutes=7 * k))
            self.assertEqual(send.call_count, 5)
        self.assertEqual(len(self.sql("SELECT id FROM outlook_queue WHERE state='queued'")), 1)

    def test_a_mailbox_sends_a_few_minutes_apart_and_the_plan_shows_real_times(self):
        # Sir, 1 Dec: "All dates and times are shit": every email showed the same minute, and all went in one burst.
        import email_plan
        from datetime import timedelta
        items = []
        for index in range(7):
            item, lead = self.approved(index)
            self.queue(item, lead)
            items.append(item["id"])
        with closing(server.connect()) as db:
            plan = email_plan.plans(db, server.run, now=self.instant)
        times = [datetime.fromisoformat(plan[i]["at"]) for i in items]
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:])]
        self.assertTrue(all(3 <= g <= 6 for g in gaps[:4]), gaps)  # a few minutes apart
        self.assertEqual({t.date() for t in times[:5]}, {self.instant.date()})
        self.assertGreater(times[5].date(), self.instant.date())  # 5 a day: the 6th goes the next working day
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            outlook.tick(server, self.instant + timedelta(minutes=1))
            self.assertEqual(send.call_count, 1)  # the next one waits its few minutes
            outlook.tick(server, self.instant + timedelta(minutes=7))
            self.assertEqual(send.call_count, 2)

    def test_rejected_lead_and_account_test_gate(self):
        item, lead = self.approved()
        self.account(tested=False, account=self.seller_account)
        with self.assertRaises(ValueError):
            self.queue(item, lead)
        self.account(account=self.seller_account)
        self.queue(item, lead)
        self.sql("UPDATE leads SET status='not_interested'")
        with patch.object(outlook, "send_threaded", return_value=("M", "C")) as send:
            outlook.tick(server, self.instant)
            send.assert_not_called()
        self.assertEqual(self.sql("SELECT state FROM outlook_queue")[0]["state"], "cancelled")

    def test_oauth_browser_binding_pkce_sender_and_encryption(self):
        url, browser = outlook.begin(server)
        from urllib.parse import parse_qs, urlparse
        params = parse_qs(urlparse(url).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn("test-secret", url)
        query = {"state": params["state"], "code": ["code"]}
        with patch.object(outlook, "http") as network:
            with self.assertRaises(ValueError):
                outlook.callback(server, query, "wrong-browser")
            network.assert_not_called()
        url, browser = outlook.begin(server)
        query["state"] = parse_qs(urlparse(url).query)["state"]
        with patch.object(outlook, "http", side_effect=[(200, {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}), (200, {"mail": outlook.SENDER})]):
            outlook.callback(server, query, browser)
        stored = self.sql("SELECT * FROM outlook_account")[0]
        self.assertNotIn("new-refresh", stored["tokens"])
        self.assertEqual(stored["tested"], 1)  # the same mailbox signed in again keeps its test (sir, 1 Dec: held emails go at once)
        self.assertEqual(outlook.access_token(server), "new-access")
        with closing(server.connect()) as db:
            public = outlook.status(db, server.run)
        self.assertNotIn("new-access", json.dumps(public))
        self.assertNotIn("tokens", public)

    def test_self_test_only_to_owner_and_restart_uncertainty(self):
        self.account(tested=False)
        with patch.object(outlook, "send") as send:
            outlook.test_email(server)
            self.assertEqual(send.call_args.args[1], outlook.SENDER)
        self.assertEqual(self.sql("SELECT tested FROM outlook_account")[0]["tested"], 1)
        self.sql("UPDATE outlook_queue SET state='sending'")
        outlook.recover(server)
        self.assertEqual(self.sql("SELECT state FROM outlook_queue")[0]["state"], "uncertain")

    def test_public_mode_rejects_connection_and_queue(self):
        with patch.object(server, "PUBLIC_NO_AUTH", True):
            with self.assertRaises(ValueError):
                outlook.begin(server)
            with self.assertRaises(ValueError):
                outlook.queue(server, {})

    def test_http_connect_requires_login_and_same_origin_and_sets_bound_cookie(self):
        def request(auth=True, origin="https://example.test"):
            handler = object.__new__(server.Handler)
            handler.path = "/api/outlook/connect"
            handler.headers = {"Content-Length": "2", "Host": "example.test", "Origin": origin}
            if auth:
                handler.headers["Authorization"] = "Basic " + base64.b64encode(b"owner:test-password").decode()
            handler.rfile, handler.wfile = io.BytesIO(b"{}"), io.BytesIO()
            headers = {}
            handler.send_response = lambda code: setattr(handler, "response_code", code)
            handler.send_header = lambda key, value: headers.update({key: value})
            handler.end_headers = lambda: None
            handler.do_POST()
            return handler.response_code, headers, handler.wfile.getvalue()
        self.assertEqual(request(auth=False)[0], 401)
        self.assertEqual(request(origin="https://evil.test")[0], 403)
        code, headers, body = request()
        self.assertEqual(code, 200)
        self.assertIn("SameSite=Lax", headers["Set-Cookie"])
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("code_challenge", json.loads(body)["url"])
        self.assertNotIn("test-secret", body.decode())

    def test_wrong_microsoft_account_cannot_replace_sender(self):
        from urllib.parse import parse_qs, urlparse
        url, browser = outlook.begin(server)
        query = {"state": parse_qs(urlparse(url).query)["state"], "code": ["code"]}
        with patch.object(outlook, "http", side_effect=[(200, {"access_token": "wrong-access", "refresh_token": "refresh"}), (200, {"mail": "someone@example.test"})]):
            with self.assertRaises(ValueError):
                outlook.callback(server, query, browser)
        self.assertEqual(outlook.access_token(server), "access-secret")

    def test_token_refresh_rotates_encrypted_refresh_token(self):
        tokens = {"access_token": "old", "refresh_token": "old-refresh", "expires_at": 0}
        self.sql("UPDATE outlook_account SET tokens=?", (outlook.cipher().encrypt(json.dumps(tokens).encode()).decode(),))
        with patch.object(outlook, "http", return_value=(200, {"access_token": "fresh", "refresh_token": "rotated", "expires_in": 3600})):
            self.assertEqual(outlook.access_token(server), "fresh")
        encrypted = self.sql("SELECT tokens FROM outlook_account")[0]["tokens"]
        self.assertNotIn("rotated", encrypted)
        self.assertEqual(json.loads(outlook.cipher().decrypt(encrypted.encode()))["refresh_token"], "rotated")


class SenderSettingTest(unittest.TestCase):
    def test_info_mailbox_sends_unless_outlook_sender_names_another(self):
        import importlib
        try:
            with patch.dict(os.environ, {"OUTLOOK_SENDER": ""}):
                self.assertEqual(importlib.reload(outlook).SENDER, "info@voxel1.com")
            with patch.dict(os.environ, {"OUTLOOK_SENDER": " Sales@Voxel1.com "}):
                self.assertEqual(importlib.reload(outlook).SENDER, "sales@voxel1.com")
        finally:
            importlib.reload(outlook)


if __name__ == "__main__":
    unittest.main()


class SignatureTest(unittest.TestCase):
    """The seller's signature sits under 'Kind regards,' and above the opt-out line, with the name once (sir, 29 Nov)."""

    def test_signature_goes_above_the_opt_out_line(self):
        import outlook
        # Sir, 30 Nov: name in bold, title, the company in bold, what we do, phone; no title, no title line.
        seller = {"name": "Mirah S", "title": "", "phone": "+91 81438 84043"}
        body = "Dear Mr. Ravi,\n\nWould a free review be of interest?\n\nKind regards,\nMirah\n\nIf you would rather not hear from us, reply and we will not contact you again."  # an old draft: the line becomes the short one
        out = outlook.with_signature(None, None, body, seller)
        self.assertIn("Kind regards,\n**Mirah S**\nBusiness Development Manager\n**Voxel1 Construction Technologies**\nBIM · XIM · Vitals · Rebar Studio\n+91 81438 84043\nwww.voxel1.com\n\nIf this isn't relevant, just reply STOP and we won't email you again.", out)
        self.assertNotIn("rather not hear", out)
        self.assertEqual(out.count("Mirah"), 1)  # the name once
        self.assertEqual(outlook.with_signature(None, None, out, seller), out)
        # A writer that signs "Mirah S / Voxel1" itself still gets the signature once.
        out = outlook.with_signature(None, None, body.replace("Kind regards,\nMirah", "Kind regards,\nMirah S\nVoxel1"), seller)
        self.assertIn("Kind regards,\n**Mirah S**\nBusiness Development Manager\n**Voxel1", out)
        self.assertEqual(out.count("Mirah"), 1)
        html = outlook.to_html(out)
        self.assertIn("<b>Mirah S</b><br>Business Development Manager<br><b>Voxel1 Construction Technologies</b><br>BIM · XIM · Vitals · Rebar Studio", html)  # the bold shows
        self.assertIn('<a href="https://www.voxel1.com">www.voxel1.com</a>', html)  # the website is a link (sir, 1 Dec)
        self.assertNotIn("<img", html); self.assertEqual(html.count("<a "), 1)  # nothing else: the website is the only link
        self.assertIn("<p>Dear Mr. Ravi,</p>", html)
        self.assertIn("font-size:11px;line-height:15px;color:#8a8a8f\">If this isn&#x27;t relevant, just reply STOP and we won&#x27;t email you again.</p>", html)  # a footnote (sir, 30 Nov)
        self.assertEqual(html.count("style="), 1)  # the footnote's look is the only styling
        self.assertEqual(outlook.with_signature(None, None, out, seller).count("reply STOP"), 1)  # never doubled

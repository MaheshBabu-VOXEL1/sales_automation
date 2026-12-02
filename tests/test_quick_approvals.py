import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import growth
import outlook
import playbook
import server


class QuickApprovalsTest(unittest.TestCase):
    """Approve once and it goes out; channels switched to 'no approval needed' approve themselves."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"),
                        patch.object(server, "AUTH_USER", "owner"), patch.object(server, "AUTH_PASSWORD", "test-password"),
                        patch.object(server, "PUBLIC_NO_AUTH", False), patch.dict(os.environ, {
                            "OUTLOOK_CLIENT_ID": "test-id", "OUTLOOK_CLIENT_SECRET": "test-secret", "OUTLOOK_TENANT_ID": "tenant",
                            "OUTLOOK_REDIRECT_URI": "https://example.test/api/outlook/callback", "OUTLOOK_TOKEN_KEY": Fernet.generate_key().decode()})]
        for p in self.patches:
            p.start()
        server.init_db()
        with closing(server.connect()) as _db, _db:
            server.run(_db, "DELETE FROM pb_play_seller")  # these tests cover the main mailbox; sellers are in test_sellers

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass  # Windows keeps the SQLite file open a moment longer

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cursor = server.run(db, statement, values)
            return [dict(r) for r in cursor] if cursor.description else []

    def connect_outlook(self):
        # Sir, 1 Dec: automated emails go only from the sales team, so the default sender is a seller who is sending.
        import sellers
        tokens = outlook.cipher().encrypt(json.dumps({"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}).encode()).decode()
        with closing(server.connect()) as db, db:
            s = sellers.add(db, server.run, {"name": "Mirah Sen", "email": "mirah.s@voxel1.ai"})
            server.run(db, "UPDATE pb_sellers SET state='ready', ready_at='2026-01-01T00:00:00+00:00' WHERE id=?", (s["id"],))
            playbook.set_rule(db, server.run, {"key": "default_sender", "value": "Mirah"})
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, 'mirah.s@voxel1.ai', ?, 1)", (sellers.account_of(s["id"]), tokens))

    def draft(self, country="Saudi Arabia", approve=True):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "bim", "company": "Firm", "email": "person@firm.example", "country": country}, server.log_event)
            server.run(db, "UPDATE leads SET country=? WHERE id=?", (country, lead["id"]))
            item = growth.save_item(db, server.run, None, {"service": "bim", "kind": "outreach", "title": "BIM support", "body": "A reviewed message.", "channel": "Email", "lead_id": lead["id"]})
            if approve:
                item = growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]})
            return item

    def test_an_approved_email_is_queued_for_the_recipients_time_zone(self):
        self.connect_outlook()
        item = self.draft("Saudi Arabia")
        self.assertEqual(playbook.send_approved(server), 1)
        job = self.sql("SELECT recipient, timezone, state FROM outlook_queue WHERE item_id=?", (item["id"],))[0]
        self.assertEqual((job["recipient"], job["timezone"], job["state"]), ("person@firm.example", "Asia/Riyadh", "queued"))
        self.assertEqual(playbook.send_approved(server), 0)  # never queued twice

    def test_nothing_is_queued_without_outlook_or_when_switched_off(self):
        self.draft("India")
        self.assertEqual(playbook.send_approved(server), 0)
        self.connect_outlook()
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "auto_send", "on": False})
        self.assertEqual(playbook.send_approved(server), 0)

    def test_unknown_country_waits_for_a_manual_send(self):
        self.connect_outlook()
        item = self.draft("Atlantis")
        self.assertEqual(playbook.send_approved(server), 0)
        # Sir, 1 Dec ("not a single email went"): the email says why it is not going, instead of a made-up time.
        import email_plan
        with closing(server.connect()) as db:
            plan = email_plan.plans(db, server.run)[item["id"]]
        self.assertIn("Atlantis", self.sql("SELECT reason FROM pb_send_block WHERE item_id=?", (item["id"],))[0]["reason"])
        self.assertEqual(plan["status"], "No send time")

    def test_a_reason_is_shown_when_an_approved_email_cannot_be_queued_and_when_sending_stops(self):
        import email_plan
        from datetime import datetime, timedelta, timezone
        self.connect_outlook()
        self.sql("UPDATE pb_sellers SET state='paused'")
        item = self.draft("India")
        self.assertEqual(playbook.send_approved(server), 0)
        with closing(server.connect()) as db:
            plan = email_plan.plans(db, server.run)[item["id"]]
        self.assertEqual(plan["status"], "Not sent")
        self.assertIn("paused", plan["when"])
        self.sql("UPDATE pb_sellers SET state='ready'")
        self.assertEqual(playbook.send_approved(server), 1)
        self.assertEqual(self.sql("SELECT COUNT(*) AS n FROM pb_send_block")[0]["n"], 0)  # queued: the reason is cleared
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        self.sql("INSERT INTO worker_heartbeat (name, last_tick, last_ok, last_error, last_error_at) VALUES ('rhythm', ?, ?, '', '') "
                 "ON CONFLICT(name) DO UPDATE SET last_tick=excluded.last_tick", (old, old))
        with closing(server.connect()) as db:
            plan = email_plan.plans(db, server.run)[item["id"]]
        self.assertEqual(plan["status"], "Stopped")

    def test_sending_runs_first_in_every_background_run(self):
        calls = []
        with patch.object(playbook, "send_approved", lambda api: calls.append("queue")), patch.object(outlook, "tick", lambda api: calls.append("send")), \
                patch.object(server, "_playbook_tick", lambda: calls.append("ai")), patch.object(server, "_tick_rhythms", lambda: calls.append("other")):
            server.worker_tick()
        self.assertEqual(calls[:2], ["queue", "send"])

    def test_drafts_wait_for_approval_unless_the_channel_is_switched_off(self):
        item = self.draft("India", approve=False)
        self.assertEqual(playbook.auto_approve(server), 0)
        self.assertEqual(self.sql("SELECT state FROM growth_items WHERE id=?", (item["id"],))[0]["state"], "pending")
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "approve_emails", "on": False})
        self.assertEqual(playbook.auto_approve(server), 1)
        self.assertEqual(self.sql("SELECT state FROM growth_items WHERE id=?", (item["id"],))[0]["state"], "approved")

    def test_the_agent_approves_only_clear_fits_once_leads_are_switched_to_it(self):
        import lead_fit
        def lead(company, name, check="verified", fit=1, email=True):
            with closing(server.connect()) as db, db:
                row = growth.add_company(db, server.run, {"service": "bim", "company": company, "contact_name": name, "email": f"x@{company.lower().replace(' ', '')}.example" if email else ""}, server.log_event)
                server.run(db, "UPDATE leads SET email_check=? WHERE id=?", (check, row["id"]))
                if fit is not None:
                    server.run(db, "INSERT INTO lead_fit (person, offering, fit, reason, source, updated_at) VALUES (?, 'bim', ?, '', 'gemini', '')", (lead_fit.person_key(company, name), fit))
            return lead_fit.person_key(company, name)
        def kind(company, k):
            with closing(server.connect()) as db, db:
                server.run(db, "INSERT INTO lead_type (person, lead_type, reason, model, updated_at) VALUES (?, ?, '', '', '')", (company.lower(), k))
        good = lead("Good Builders", "Ravi Kumar"); kind("Good Builders", "epc")
        not_verified = lead("Pending Mail", "Asha Rao", check=""); kind("Pending Mail", "epc")
        no_fit = lead("Wrong Trade", "Omar Saleh", fit=0); kind("Wrong Trade", "epc")
        unchecked = lead("Not Asked", "Lina Haddad", fit=None)
        untyped = lead("No Type Yet", "Sara Khan")
        # Sir, 1 Dec: never a competitor, never an existing client.
        rival_type = lead("Detail Drafting Services", "Anil Mehta"); kind("Detail Drafting Services", "competitor")
        rival_named = lead("Neilsoft Limited", "Priya Nair"); kind("Neilsoft Limited", "bim_capacity")
        client = lead("Shapoorji Pallonji & Co. Pvt. Ltd.", "Vikram Shah"); kind("Shapoorji Pallonji & Co. Pvt. Ltd.", "epc")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_questions (text, play, created_at) VALUES ('q', 'R1', 'x')")
            server.run(db, "INSERT INTO pb_checks (question_id, engine, named, named_instead, answer, checked_at) VALUES (1, 'Gemini', 0, 'Pinnacle Infotech, Neilsoft', 'a', 'x')")
            server.run(db, "INSERT INTO pb_clients (name, service, created_at) VALUES ('Shapoorji Pallonji', 'rebar', 'x')")
            playbook.set_rule(db, server.run, {"key": "approve_leads", "on": True})
        self.assertEqual(playbook.agent_approves_leads(server), 0)  # switched on: every lead waits for you
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "approve_leads", "on": False})
        self.assertEqual(playbook.agent_approves_leads(server), 1)
        with closing(server.connect()) as db:
            out = lead_fit.email_list(db, server.run)
        self.assertEqual(out, {good: "approved"})  # the rest stay in To review; nothing is rejected
        for p in (not_verified, no_fit, unchecked, untyped, rival_type, rival_named, client):
            self.assertNotIn(p, out)
        self.assertEqual(playbook.agent_approves_leads(server), 0)  # never twice
        note = self.sql("SELECT detail_json FROM lead_events WHERE event='review' ORDER BY id DESC LIMIT 1")
        self.assertIn("Approved by the agent", note[0]["detail_json"] if note else "")

    def test_emails_marked_sent_without_outlook_are_cleared_once(self):
        # Sir, 30 Nov: a test email showed in Sent although it never went out; a real send has an accepted Outlook row.
        test = self.draft("India")
        real = self.draft("India")
        self.sql("UPDATE growth_items SET state='done' WHERE id IN (?, ?)", (test["id"], real["id"]))
        self.sql("INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at) VALUES ('q1', ?, 1, 'bim', 'a@b.example', 's', 'b', 'Asia/Kolkata', 'accepted', '')", (real["id"],))
        self.sql("DELETE FROM pb_migrations WHERE key='clear_test_sent_emails'")
        with closing(server.connect()) as db, db:
            playbook.init(db, server.run, "INTEGER PRIMARY KEY AUTOINCREMENT")
        left = {r["id"] for r in self.sql("SELECT id FROM growth_items WHERE state='done'")}
        self.assertEqual(left, {real["id"]})

    def test_a_draft_shows_the_email_as_sent_and_its_real_send_time(self):
        # Sir, 30 Nov: no signature on the draft; it showed Sunday 10 a.m. for an email approved Monday 9 p.m.
        from datetime import datetime, timedelta, timezone
        from zoneinfo import ZoneInfo
        import email_plan
        self.connect_outlook()  # Mirah sends (nothing goes from the main mailbox)
        item = self.draft("Saudi Arabia", approve=False)
        monday_9pm_ist = datetime(2026, 11, 30, 15, 30, tzinfo=timezone.utc)
        with closing(server.connect()) as db:
            plan = email_plan.plans(db, server.run, now=monday_9pm_ist)[item["id"]]
            sr = playbook.send_rules(db, server.run)
            import sellers
            expected = outlook.with_signature(db, server.run, item["body"], sellers.find(db, server.run, "Mirah"))
        self.assertEqual(plan["body"], expected)  # exactly what Outlook will be given
        self.assertEqual(plan["zone"], "Asia/Riyadh")
        at = datetime.fromisoformat(plan["at"])
        self.assertGreaterEqual(at, monday_9pm_ist)
        self.assertTrue(playbook.can_send_now(sr, "Asia/Riyadh", at.astimezone(ZoneInfo("Asia/Riyadh"))))  # the sender would send then
        self.assertFalse(playbook.can_send_now(sr, "Asia/Riyadh", (at - timedelta(hours=1)).astimezone(ZoneInfo("Asia/Riyadh"))) and at - timedelta(hours=1) >= monday_9pm_ist)
        self.assertEqual(plan["status"], "Sends once you approve")
        self.assertEqual({k: plan["tile"][k] for k in ("weekday", "day", "month", "time", "city")}, {"weekday": "Tue", "day": "1", "month": "Dec", "time": "9:00 AM", "city": "Riyadh"})
        self.assertEqual(plan["tile"]["ist"], "11:30 AM")
        self.assertIn("Riyadh time", plan["when"])
        nowhere = self.draft("Atlantis", approve=False)
        with closing(server.connect()) as db:
            self.assertIn("add the lead's country", email_plan.plans(db, server.run, now=monday_9pm_ist)[nowhere["id"]]["when"])


if __name__ == "__main__":
    unittest.main()

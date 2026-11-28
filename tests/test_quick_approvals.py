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
        tokens = outlook.cipher().encrypt(json.dumps({"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}).encode()).decode()
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (1, ?, ?, 1)", (outlook.SENDER, tokens))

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
        self.draft("Atlantis")
        self.assertEqual(playbook.send_approved(server), 0)

    def test_drafts_wait_for_approval_unless_the_channel_is_switched_off(self):
        item = self.draft("India", approve=False)
        self.assertEqual(playbook.auto_approve(server), 0)
        self.assertEqual(self.sql("SELECT state FROM growth_items WHERE id=?", (item["id"],))[0]["state"], "pending")
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "approve_emails", "on": False})
        self.assertEqual(playbook.auto_approve(server), 1)
        self.assertEqual(self.sql("SELECT state FROM growth_items WHERE id=?", (item["id"],))[0]["state"], "approved")


if __name__ == "__main__":
    unittest.main()

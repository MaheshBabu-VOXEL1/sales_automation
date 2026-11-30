import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import server


class NamelessTest(unittest.TestCase):
    """A lead is a person: no full name, no lead (sir, 29 Nov)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.p = patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db")
        self.p.start()
        server.init_db()

    def tearDown(self):
        self.p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def test_full_name(self):
        self.assertTrue(growth.full_name("Ravi Kumar"))
        for name in ("", "Ravi", "Balu Da***i", "site_eng", "a@b.com"):
            self.assertFalse(growth.full_name(name), name)

    def test_nameless_leads_are_deleted_unless_already_emailed(self):
        with closing(server.connect()) as db, db:
            add = lambda name: growth.add_company(db, server.run, {"service": "bim", "company": "Co " + name, "contact_name": name}, server.log_event)["id"]
            keep, gone, masked, emailed = add("Ravi Kumar"), add(""), add("Balu Da***i"), add("Omar")
            server.run(db, "INSERT INTO growth_items (service, kind, lead_id, title, body, state, revision, created_at, updated_at) VALUES ('bim', 'outreach', ?, 't', 'b', 'done', 1, '', '')", (emailed,))
            server.run(db, "INSERT INTO growth_items (service, kind, lead_id, title, body, state, revision, created_at, updated_at) VALUES ('bim', 'outreach', ?, 't', 'b', 'pending', 1, '', '')", (gone,))
            self.assertEqual(growth.drop_nameless(db, server.run), 2)
            left = {r["id"] for r in server.run(db, "SELECT id FROM leads").fetchall()}
            self.assertEqual(left, {keep, emailed})
            self.assertFalse(server.run(db, "SELECT 1 FROM growth_items WHERE lead_id=?", (gone,)).fetchone())

    def test_the_test_lead_goes_even_when_marked_emailed(self):
        with closing(server.connect()) as db, db:
            test = growth.add_company(db, server.run, {"service": "bim", "company": "Dar Example", "contact_name": "Ahmed Ali", "email": "ahmed@othergroup.com"}, server.log_event)["id"]
            real = growth.add_company(db, server.run, {"service": "bim", "company": "Dar Al Handasah", "contact_name": "Omar Saleh"}, server.log_event)["id"]
            server.run(db, "INSERT INTO growth_items (service, kind, lead_id, title, body, state, revision, created_at, updated_at) VALUES ('bim', 'outreach', ?, 'Hello', 'b', 'done', 1, '', '')", (test,))
            self.assertEqual(growth.drop_nameless(db, server.run), 1)
            self.assertEqual({r["id"] for r in server.run(db, "SELECT id FROM leads").fetchall()}, {real})
            self.assertFalse(server.run(db, "SELECT 1 FROM growth_items WHERE lead_id=?", (test,)).fetchone())


if __name__ == "__main__":
    unittest.main()

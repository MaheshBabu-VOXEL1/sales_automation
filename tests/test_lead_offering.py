import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import lead_fit
import server


class LeadOfferingTest(unittest.TestCase):
    """A lead saved under the wrong offering can be moved; its room and fits follow."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False)]
        for p in self.patches:
            p.start()
        server.init_db()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass  # Windows keeps the SQLite file open a moment longer

    def test_move_a_lead_to_another_offering(self):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "xim", "company": "Mahimtura Consultants", "contact_name": "Hiten Mahimtura"}, server.log_event)
            moved = growth.set_lead_offering(db, server.run, lead["id"], {"service": "rebar"}, server.log_event)
            self.assertEqual(moved["service"], "rebar")
            person = lead_fit.person_key("Mahimtura Consultants", "Hiten Mahimtura")
            self.assertTrue(lead_fit.fits(db, server.run)[person]["rebar"]["fit"])
            # the same offering again changes nothing; an unknown one is refused
            self.assertEqual(growth.set_lead_offering(db, server.run, lead["id"], {"service": "rebar"}, server.log_event)["service"], "rebar")
            with self.assertRaises(ValueError):
                growth.set_lead_offering(db, server.run, lead["id"], {"service": "nothing"}, server.log_event)
            with self.assertRaises(LookupError):
                growth.set_lead_offering(db, server.run, 999999, {"service": "bim"}, server.log_event)


if __name__ == "__main__":
    unittest.main()

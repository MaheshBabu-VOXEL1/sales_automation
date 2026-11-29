import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import lead_check
import lead_fit
import server


class LeadCheckTest(unittest.TestCase):
    """The app checks the email, the company and the country itself before anyone is emailed (sir, 29 Nov)."""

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

    def add(self, company, name, email, country="", website=None, source=None):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "bim", "company": company, "contact_name": name, "email": email,
                                                       "country": country, "website": website or ""}, server.log_event)
            if source:
                server.run(db, "UPDATE leads SET source_id=? WHERE id=?", (source, lead["id"]))
            lead_fit.decide(db, server.run, {"person": lead_fit.person_key(company, name), "decision": "approved"})
            return lead["id"]

    def row(self, lead_id):
        with closing(server.connect()) as db:
            return dict(server.run(db, "SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())

    def test_email_company_and_country_are_checked(self):
        aparna = self.add("Aparna Constructions & Estates", "Anil Sharma", "anil@aparnaconstructions.com")
        nesma = self.add("Nesma", "Khaled Azzam", "khaled@nesmapartners.com", "Saudi Arabia", "http://www.nesma.com", "apollo/n1")
        dar = self.add("DAR ENGINEERING", "Ibrahim Mohamed", "m.ibrahim@afdb.org", "Saudi Arabia", "http://www.dar-engineering.com", "apollo/d1")
        bad = self.add("Halmark", "Shyam Reddy", "shyam@halmark.in")
        clean = self.add("Tata Projects", "Kapil Goyal", "kapil@tataprojects.com", "India", "https://www.tataprojects.com", "apollo/t1")
        answers = {
            "anil@aparnaconstructions.com": {"email_status": "verified", "country": "India", "organization": {"name": "Aparna Constructions"}},
            "khaled@nesmapartners.com": {"email_status": "verified", "organization": {"name": "Nesma & Partners", "website_url": "http://www.nesmapartners.com"}},
            "m.ibrahim@afdb.org": {"email_status": "verified", "organization": {"name": "African Development Bank"}},
            "shyam@halmark.in": {"email_status": "unavailable"},
        }
        asked = []
        fetch = lambda email: asked.append(email) or {"person": answers[email]}
        self.assertEqual(lead_check.check(server, fetch=fetch), 5)
        self.assertNotIn("kapil@tataprojects.com", asked)  # Apollo-found, verified, country known: no lookup
        self.assertEqual((self.row(aparna)["email_check"], self.row(aparna)["country"]), ("verified", "India"))
        self.assertEqual((self.row(nesma)["email_check"], self.row(nesma)["website"]), ("verified", "http://www.nesmapartners.com"))
        self.assertEqual(self.row(dar)["email_check"], "moved")
        self.assertEqual((self.row(bad)["email_check"], self.row(bad)["country"]), ("verified", "India"))  # the team's lead: trusted; country from .in
        self.assertEqual(self.row(clean)["email_check"], "verified")
        self.assertEqual(lead_check.check(server, fetch=fetch), 0)  # checked once

    def test_same_company(self):
        self.assertTrue(lead_check.same_company("Group AMANA", "AMANA", "amanabuildings.com"))
        self.assertTrue(lead_check.same_company("Vasavi Group", "", "thevasavigroup.com"))
        self.assertFalse(lead_check.same_company("DAR ENGINEERING", "African Development Bank", "afdb.org"))


if __name__ == "__main__":
    unittest.main()

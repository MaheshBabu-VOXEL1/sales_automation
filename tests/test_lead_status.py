import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import lead_fit
import lead_status
import server


class LeadStatusTest(unittest.TestCase):
    """One status per lead, decided in one place (sir, 30 Nov: the dashboard said 0 approved while Leads showed 37)."""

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
            pass  # Windows keeps the SQLite file open a moment longer

    def lead(self, db, company, name, email=True, fit=1, source=None):
        row = growth.add_company(db, server.run, {"service": "bim", "company": company, "contact_name": name,
                                                  "email": f"x@{company.lower().replace(' ', '')}.example" if email else ""}, server.log_event)
        if source is not None:
            server.run(db, "UPDATE leads SET source_id=? WHERE id=?", (source, row["id"]))
        person = lead_fit.person_key(company, name)
        if fit is not None:
            server.run(db, "INSERT INTO lead_fit (person, offering, fit, reason, source, updated_at) VALUES (?, 'bim', ?, '', 'gemini', '')", (person, fit))
        return row["id"], person

    def test_each_lead_has_one_status_and_the_counts_follow_it(self):
        with closing(server.connect()) as db, db:
            approved, p1 = self.lead(db, "Vasavi Group", "Ravi Kumar", source="apollo/1")
            review, _ = self.lead(db, "NCC Limited", "Asha Rao", source="apollo/2")
            rejected, p3 = self.lead(db, "Tata Projects", "Omar Saleh", source="apollo/3")
            unchecked, _ = self.lead(db, "Megha Engineering", "Lina Haddad", fit=None, source="apollo/4")
            no_fit, _ = self.lead(db, "Steel Traders", "Karim Aziz", fit=0, source="apollo/5")
            no_contact, _ = self.lead(db, "Aparna Constructions", "Anil Reddy", email=False, source="apollo/6")
            by_hand, _ = self.lead(db, "Prestige Group", "Sara Iyer", fit=None)  # added by your team: shown whatever Gemini says
            lead_fit.decide(db, server.run, {"person": p1, "decision": "approved"})
            lead_fit.decide(db, server.run, {"person": p3, "decision": "rejected"})
            out = lead_status.states(db, server.run)
        s = out["states"]
        self.assertEqual(s[approved], "approved")  # the bug: approved people were counted as to review
        self.assertEqual(s[review], "to_review")
        self.assertEqual(s[rejected], "rejected")
        self.assertEqual(s[unchecked], "checking")
        self.assertEqual(s[no_fit], "no_fit")
        self.assertEqual(s[no_contact], "no_contact")
        self.assertEqual(s[by_hand], "to_review")
        self.assertEqual((out["counts"]["approved"], out["counts"]["to_review"], out["counts"]["rejected"]), (1, 2, 1))

    def test_a_person_found_for_two_offerings_is_one_lead(self):
        with closing(server.connect()) as db, db:
            first, person = self.lead(db, "Vasavi Group", "Ravi Kumar", source="apollo/1")
            second = growth.add_company(db, server.run, {"service": "vitals", "company": "Vasavi Group", "contact_name": "Ravi Kumar", "email": "x@vasavigroup.example"}, server.log_event)["id"]
            lead_fit.decide(db, server.run, {"person": person, "decision": "approved"})
            out = lead_status.states(db, server.run)
        self.assertEqual((out["states"][first], out["states"][second]), ("approved", "approved"))
        self.assertEqual(out["counts"]["approved"], 1)

    def test_set_aside_leads_and_the_linkedin_route(self):
        row = {"email": "", "phone": "", "contact_phone": "", "source_id": "apollo/1", "review_decision": "active", "review_reason": ""}
        self.assertEqual(lead_status.classify(row, "", {"bim": {"fit": True}}, "to_connect"), "linkedin")
        self.assertEqual(lead_status.classify(row, "approved", {}, ""), "linkedin")  # approved but nothing to email: LinkedIn
        partner = {**row, "email": "a@b.example", "review_decision": "archived", "review_reason": "partner"}
        self.assertEqual(lead_status.classify(partner, "", {"bim": {"fit": True}}), "rejected")  # Kunal Arora's company
        self.assertEqual(lead_status.classify(partner, "approved", {"bim": {"fit": True}}), "approved")  # your latest decision wins


if __name__ == "__main__":
    unittest.main()

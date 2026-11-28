import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import lead_fit
import playbook
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


class PlaybookDecidesTest(unittest.TestCase):
    """A lead added with 'Playbook decides' goes on the best play; its offering follows that play."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"), patch.object(server, "PUBLIC_NO_AUTH", False),
                        patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"})]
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

    def add(self, company, contact=""):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": playbook.first_service(db, server.run), "company": company, "contact_name": contact, "country": "India"}, server.log_event)
            playbook.mark_choosing(db, server.run, lead["id"])
            return lead

    def fit(self, company, contact, yes, kind):
        person = lead_fit.person_key(company, contact)
        with closing(server.connect()) as db, db:
            for offering in lead_fit.OFFERINGS:
                lead_fit._save(db, server.run, person, offering, offering in yes, "test", "gemini")
            server.run(db, "INSERT INTO lead_type (person, lead_type, reason, model, updated_at) VALUES (?, ?, '', 'test', ?)", (lead_fit.company_of(person), kind, playbook.stamp()))

    def service_of(self, lead_id):
        with closing(server.connect()) as db:
            return server.run(db, "SELECT service FROM leads WHERE id=?", (lead_id,)).fetchone()["service"]

    def test_it_waits_for_the_ai_check_then_follows_the_company_type(self):
        lead = self.add("Skyline Towers", "Ravi")
        self.assertEqual(playbook.decide_offerings(server), 0)  # no answer yet: it waits
        self.fit("Skyline Towers", "Ravi", {"vitals", "xim"}, "developer_construction")
        self.assertEqual(playbook.decide_offerings(server), 1)
        self.assertEqual(self.service_of(lead["id"]), "vitals")
        with closing(server.connect()) as db:
            self.assertEqual(playbook.choosing(db, server.run), [])
            self.assertEqual(playbook.play_for_lead(db, server.run, lead["id"])["code"][0], "V")

    def test_a_named_account_goes_to_its_play(self):
        with closing(server.connect()) as db, db:
            playbook.account_action(db, server.run, "V1", {"add": "Prestige Group", "city": "Bengaluru"})
        lead = self.add("Prestige Group", "Asha")
        self.fit("Prestige Group", "Asha", {"bim"}, "bim_capacity")
        playbook.decide_offerings(server)
        self.assertEqual(self.service_of(lead["id"]), "vitals")  # Prestige is named on a Vitals play

    def test_without_gemini_it_is_placed_after_a_day(self):
        lead = self.add("Quiet Builders")
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE pb_auto_offering SET added_at='2020-01-01T00:00:00+00:00' WHERE lead_id=?", (lead["id"],))
        self.assertEqual(playbook.decide_offerings(server), 1)

    def test_no_answer_and_no_clear_match_is_not_guessed(self):
        lead = self.add("Zq Holdings")
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE pb_auto_offering SET added_at='2020-01-01T00:00:00+00:00' WHERE lead_id=?", (lead["id"],))
        self.assertEqual(playbook.decide_offerings(server), 0)
        with closing(server.connect()) as db:
            self.assertEqual(playbook.choosing(db, server.run), [lead["id"]])


if __name__ == "__main__":
    unittest.main()

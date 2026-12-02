import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ops_status
import server


class OpsStatusTest(unittest.TestCase):
    def test_counts_and_step_errors_without_personal_data(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, "DB_PATH", Path(tmp) / "t.db"):
            server.init_db()
            with server.connect() as db:
                ops_status.step_failed(db, server.run, "first_emails", ValueError("no reply from ana@firm.com"))
            out = ops_status.status(server.connect, server.run)
        self.assertIn("first_emails", out["step_errors"])
        self.assertNotIn("ana@firm.com", str(out))
        self.assertEqual(out["emails"]["sent_today"], 0)


if __name__ == "__main__":
    unittest.main()

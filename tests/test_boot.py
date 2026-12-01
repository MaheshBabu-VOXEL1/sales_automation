import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")


class Fake(server.Handler):
    def __init__(self, path):
        self.path, self.headers, self.command, self.out = path, {}, "GET", None

    def respond(self, code, data, *a, **k):
        self.out = (code, data)

    def authorized(self, *a, **k):
        return True


class BootTest(unittest.TestCase):
    """The app opens with one request on one connection (sir, 29 Nov: it took 10-30 s as 15 requests)."""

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

    def get(self, path):
        h = Fake(path)
        h.do_GET()
        return h.out

    def test_one_request_returns_what_the_fifteen_did(self):
        code, boot = self.get("/api/boot")
        self.assertEqual(code, 200)
        self.assertEqual(sorted(boot), ["budget", "email_day", "email_plans", "growth", "icp", "lead_states", "leads", "playbook"])
        self.assertEqual(sorted(boot["icp"]), sorted(server.SERVICES))
        self.assertEqual(boot["growth"], self.get("/api/growth")[1] | {"worker": boot["growth"]["worker"]})
        for s in server.SERVICES:
            self.assertEqual(boot["leads"][s], self.get(f"/api/services/{s}/leads")[1])
            self.assertEqual(boot["icp"][s], self.get(f"/api/services/{s}/icp")[1])
        self.assertEqual(boot["playbook"]["plays"], self.get("/api/playbook")[1]["plays"])


if __name__ == "__main__":
    unittest.main()

"""Running on Vercel: the scheduled tick replaces the worker thread, and sign-ins work on any copy of the app."""
import importlib.util
import io
import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import server


class VercelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(data or b"")), **(headers or {})}
        handler.rfile = io.BytesIO(data or b"")
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        sent = {}
        handler.send_header = lambda name, value: sent.__setitem__(name, value)
        handler.end_headers = lambda: None
        getattr(handler, "do_" + method)()
        self.last_headers = sent
        raw = handler.wfile.getvalue()
        return handler.response_code, (json.loads(raw) if raw else None)

    def test_tick_needs_the_cron_secret(self):
        with patch.dict("os.environ", {"CRON_SECRET": "s3cret"}), patch.object(server, "worker_tick") as tick:
            self.assertEqual(self.request("GET", "/api/cron/tick")[0], 401)
            self.assertEqual(self.request("GET", "/api/cron/tick", headers={"Authorization": "Bearer wrong"})[0], 401)
            tick.assert_not_called()
            code, body = self.request("GET", "/api/cron/tick", headers={"Authorization": "Bearer s3cret"})
            self.assertEqual((code, body), (200, {"ran": True}))
            tick.assert_called_once()
        with patch.dict("os.environ", {"CRON_SECRET": ""}), patch.object(server, "worker_tick") as tick:
            # No secret set: nobody can start a tick, not even with an empty bearer.
            self.assertEqual(self.request("GET", "/api/cron/tick", headers={"Authorization": "Bearer "})[0], 401)
            tick.assert_not_called()

    def test_two_ticks_never_run_at_once(self):
        started, finish = threading.Event(), threading.Event()
        calls = []

        def slow_tick():
            calls.append(1)
            started.set()
            finish.wait(5)

        with patch.object(server, "worker_tick", slow_tick):
            first = threading.Thread(target=server.cron_tick)
            first.start()
            self.assertTrue(started.wait(5))
            self.assertEqual(server.cron_tick(), {"ran": False, "reason": "The previous tick is still running."})
            finish.set()
            first.join(5)
            self.assertEqual(server.cron_tick(), {"ran": True})  # released when the first one finished
        self.assertEqual(len(calls), 2)

    def test_a_tick_cut_off_by_the_time_limit_frees_the_lease_later(self):
        self.assertTrue(server.take_lease())
        self.assertFalse(server.take_lease())
        with closing(server.connect()) as db, db:
            past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(timespec="seconds")
            server.run(db, "UPDATE worker_lease SET held_until=? WHERE name='tick'", (past,))
        self.assertTrue(server.take_lease())

    def test_tick_marks_jobs_cut_off_long_ago_and_leaves_recent_ones(self):
        old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(timespec="seconds")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO agent_jobs (service, day, job, state, updated_at) VALUES ('bim', '2026-11-07', 'old', 'running', ?)", (old,))
            server.run(db, "INSERT INTO agent_jobs (service, day, job, state, updated_at) VALUES ('bim', '2026-11-07', 'new', 'running', ?)", (server.now(),))
            server.run(db, "INSERT INTO outlook_queue (id, service, recipient, subject, body, timezone, state, attempted_at, created_at) VALUES ('q1', 'bim', 'a@b.c', 's', 'b', 'UTC', 'sending', ?, ?)", (old, old))
        with patch.object(server, "worker_tick"):
            server.cron_tick()
        with closing(server.connect()) as db:
            jobs = {r["job"]: r["state"] for r in server.run(db, "SELECT job, state FROM agent_jobs")}
            mail = server.run(db, "SELECT state FROM outlook_queue WHERE id='q1'").fetchone()["state"]
        self.assertEqual(jobs, {"old": "interrupted", "new": "running"})
        self.assertEqual(mail, "uncertain")

    def test_signed_sign_in_works_on_any_copy_of_the_app(self):
        site = {"Host": "growth.vercel.app", "Origin": "https://growth.vercel.app"}
        with patch.object(server, "PUBLIC_NO_AUTH", False), patch.object(server, "AUTH_USER", "team"), \
                patch.object(server, "AUTH_PASSWORD", "secret"), patch.object(server, "SESSION_SECRET", "k" * 32):
            server.sessions.clear()
            code, _ = self.request("POST", "/api/login", {"username": "team", "password": "secret"}, site)
            self.assertEqual(code, 200)
            cookie = self.last_headers["Set-Cookie"].split(";", 1)[0]
            self.assertEqual(server.sessions, {})  # nothing kept in this copy's memory
            self.assertEqual(self.request("GET", "/api/services/training/leads", headers={"Cookie": cookie})[0], 200)
            token = cookie.split("=", 1)[1]
            expires, signature = token.split(".")
            forged = f"voxel1_session={int(expires) + 999}.{signature}"
            self.assertEqual(self.request("GET", "/api/services/training/leads", headers={"Cookie": forged})[0], 401)
            self.assertFalse(server.signed_session_ok(server.signed_session(int(time.time()) - 1)))
            with patch.object(server, "AUTH_PASSWORD", "changed"):
                self.assertEqual(self.request("GET", "/api/services/training/leads", headers={"Cookie": cookie})[0], 401)
            with patch.object(server, "SESSION_SECRET", ""):
                self.assertEqual(self.request("GET", "/api/services/training/leads", headers={"Cookie": cookie})[0], 401)
            server.failed_logins.clear()

    def test_every_request_reaches_the_page_it_asked_for(self):
        root = Path(server.__file__).resolve().parent
        # The "Python" preset ignores api/index.py and treats the whole repo as one app, so every page answers 401.
        self.assertIsNone(json.loads((root / "vercel.json").read_text(encoding="utf-8"))["framework"])
        spec = importlib.util.spec_from_file_location("vercel_index", root / "api" / "index.py")
        index = importlib.util.module_from_spec(spec)
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://x", "CRON_SECRET": "c"}), patch.object(server, "init_db"),                 patch.object(server, "PUBLIC_NO_AUTH", False), patch.object(server, "AUTH_USER", "u"),                 patch.object(server, "AUTH_PASSWORD", "p"), patch.object(server, "SESSION_SECRET", "s"):
            spec.loader.exec_module(index)
        self.assertEqual(index.original_path("/api/index?__path=api/x&a=1"), "/api/x?a=1")
        self.assertEqual(index.original_path("/api/index?__path="), "/")
        self.assertEqual(index.original_path("/login?__path=login"), "/login")
        self.assertEqual(index.original_path("/login"), "/login")

    def test_vercel_reports_its_commit(self):
        with patch.object(server, "_commit", None), patch.dict("os.environ", {"RENDER_GIT_COMMIT": "", "VERCEL_GIT_COMMIT_SHA": "abc1234"}):
            self.assertEqual(server.git_commit(), "abc1234")
        server._commit = None


class SignInSurvivesDeploysTest(unittest.TestCase):
    def test_a_sign_in_survives_a_new_server_copy_without_a_session_secret(self):
        # Sir, 30 Nov: the app kept signing out after every deploy; without VOXEL1_SESSION_SECRET a sign-in lived in one copy's memory.
        import importlib
        import time
        env = {"VOXEL1_AUTH_USER": "voxel1", "VOXEL1_AUTH_PASSWORD": "pw", "VOXEL1_SESSION_SECRET": ""}
        with patch.dict("os.environ", env):
            first = importlib.reload(server)
            token = first.signed_session(int(time.time()) + 3600)
            second = importlib.reload(server)  # a new copy, as after a deploy
            self.assertTrue(second.SESSION_SECRET)
            self.assertTrue(second.signed_session_ok(token))
        with patch.dict("os.environ", {**env, "VOXEL1_AUTH_PASSWORD": "changed"}):
            self.assertFalse(importlib.reload(server).signed_session_ok(token))  # a new password signs everyone out
        importlib.reload(server)


if __name__ == "__main__":
    unittest.main()

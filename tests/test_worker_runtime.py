"""A busy worker is distinct from a missing completed heartbeat."""
import threading
import os
import unittest
from unittest.mock import patch

import server
import content_rhythm


class WorkerRuntimeTest(unittest.TestCase):
    def test_content_only_mode_does_not_start_other_sales_workers(self):
        with patch.dict(os.environ,{"VOXEL1_CONTENT_ONLY_WORKER":"1"}), patch.object(server,"_tick_rhythms") as tasks, patch.object(server.automation,"tick") as sales, patch.object(content_rhythm,"prepare_approved") as content, patch.object(server,"record_heartbeat"):
            server.worker_tick()
            content.assert_called_once_with(server)
            tasks.assert_not_called()
            sales.assert_not_called()
    def test_queued_emails_go_out_in_content_only_mode_on_the_signed_in_app_only(self):
        quiet = [patch.object(content_rhythm, "prepare_approved"), patch.object(server, "record_heartbeat"),
                 patch.object(server.lead_fit, "tick"), patch.object(server, "_playbook_tick")]
        for p in quiet:
            p.start()
            self.addCleanup(p.stop)
        for public, user, runs in ((False, "owner", True), (True, "owner", False), (False, "", False)):
            with patch.dict(os.environ, {"VOXEL1_CONTENT_ONLY_WORKER": "1"}), patch.object(server, "PUBLIC_NO_AUTH", public),                     patch.object(server, "AUTH_USER", user), patch.object(server, "AUTH_PASSWORD", "x" if user else ""),                     patch.object(server.outlook, "tick") as sender:
                server.worker_tick()
            self.assertEqual(sender.called, runs, (public, user))

    def test_runtime_reports_busy_during_tick_and_stopped_after_shutdown(self):
        entered, release, stop = threading.Event(), threading.Event(), threading.Event()

        def tick():
            entered.set()
            release.wait(3)

        with patch.object(server, "worker_tick", side_effect=tick):
            worker = threading.Thread(target=server.rhythm_worker, args=(stop,))
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                with server.worker_runtime_lock:
                    status = dict(server.worker_runtime)
                self.assertTrue(status["running"])
                self.assertTrue(status["busy"])
                self.assertTrue(status["started_at"])
            finally:
                stop.set()
                release.set()
                worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(server.worker_runtime["running"])
        self.assertFalse(server.worker_runtime["busy"])

    def test_failed_tick_does_not_leave_busy_state(self):
        stop = threading.Event()

        def fail():
            stop.set()
            raise RuntimeError("fixture failure")

        with patch.object(server, "worker_tick", side_effect=fail), self.assertLogs(level="ERROR"):
            server.rhythm_worker(stop)
        self.assertFalse(server.worker_runtime["running"])
        self.assertFalse(server.worker_runtime["busy"])

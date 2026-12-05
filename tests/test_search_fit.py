import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

import play_engine
import provider_search
import server as real_server


class FakeServer:
    BudgetBlocked = real_server.BudgetBlocked

    def __init__(self, left):
        self.left = left

    @contextmanager
    def connect(self):
        yield None

    def budget_status(self, db, estimate):
        return {"limits": {"apollo": 5000}, "used": {"apollo": 5000 - self.left}, "held": {"apollo": 0}}


LAST_DAY = datetime(2026, 12, 31, 9, tzinfo=timezone.utc)   # one day left: the whole remainder is today's
FIRST_DAY = datetime(2026, 12, 2, 9, tzinfo=timezone.utc)   # 30 days left


class SearchFitTest(unittest.TestCase):
    def test_fewer_leads_when_apollo_is_short(self):
        need = provider_search.estimate_requests(want=30)["apollo"]
        with patch.object(play_engine, "_apollo_today", return_value=0):
            want = play_engine._fit(FakeServer(need - 19), 30, LAST_DAY)
            self.assertLess(want, 30)
            self.assertLessEqual(provider_search.estimate_requests(want=want)["apollo"], need - 19)
            self.assertEqual(play_engine._fit(FakeServer(need + 50), 30, LAST_DAY), 30)
            self.assertEqual(play_engine._fit(FakeServer(0), 30, LAST_DAY), 1)  # nothing left: the reserve says so

    def test_a_day_gets_only_its_share_of_the_month(self):
        with patch.object(play_engine, "_apollo_today", return_value=0):
            want = play_engine._fit(FakeServer(3000), 30, FIRST_DAY)   # 100 a day
            self.assertLessEqual(provider_search.estimate_requests(want=want)["apollo"], 100)
        with patch.object(play_engine, "_apollo_today", return_value=95):
            with self.assertRaises(real_server.BudgetBlocked):
                play_engine._fit(FakeServer(2905), 30, FIRST_DAY)       # today's 100 already spent

    def test_apollo_cap_is_at_least_the_plan(self):
        import os
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_APOLLO_REQUESTS": "300"}):
            self.assertEqual(real_server.budget_limits()["apollo"], real_server.APOLLO_PLAN)
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_APOLLO_REQUESTS": "9000"}):
            self.assertEqual(real_server.budget_limits()["apollo"], 9000)

    def test_brave_is_the_5_dollar_plan_spread_over_the_month(self):
        import os
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_BRAVE_REQUESTS": "300"}):
            self.assertEqual(real_server.budget_limits()["brave"], 1000)   # never below the plan
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_BRAVE_REQUESTS": "1800"}):
            self.assertEqual(real_server.budget_limits()["brave"], 1800)   # raised on purpose (an old key's requests are counted too)

        class Brave(FakeServer):
            def budget_status(self, db, estimate):
                return {"limits": {"brave": 1000}, "used": {"brave": 1000 - self.left}, "held": {"brave": 0}}

        with patch.object(play_engine, "_used_today", return_value=0):
            self.assertEqual(play_engine._brave_share(Brave(900), FIRST_DAY), 30)   # 900 over 30 days
            self.assertEqual(play_engine._brave_share(Brave(5), LAST_DAY), 5)
        with patch.object(play_engine, "_used_today", return_value=30):
            with self.assertRaises(real_server.BudgetBlocked):
                play_engine._brave_share(Brave(870), FIRST_DAY)             # today's 30 already spent

    def test_events_and_the_web_watch_do_not_use_the_lead_searches_daily_share(self):
        """5 Dec: B2 was blocked every day because the event jobs spent the day's Brave share first."""
        import json, os, tempfile
        from pathlib import Path
        d = tempfile.mkdtemp()  # left behind: Windows keeps the database file open
        with patch.object(real_server, "DB_PATH", Path(d) / "t.db"), patch.dict(os.environ, {"VOXEL1_MONTHLY_BRAVE_REQUESTS": "1800"}):
            real_server.init_db()
            now = datetime.now(timezone.utc)
            with real_server.connect() as db:
                for service, brave in (("event_finder", 40), ("web_watch", 10), ("rebar", 5)):
                    real_server.run(db, "INSERT INTO search_runs (service, month, status, estimate_json, actual_json, started_at) VALUES (?, ?, 'completed', '{}', ?, ?)",
                                    (service, real_server.month_key(), json.dumps({"brave": brave}), now.isoformat()))
            self.assertEqual(play_engine._used_today(real_server, now, "brave"), 55)
            self.assertEqual(play_engine._used_today(real_server, now, "brave", play_engine.OTHER_JOBS), 5)  # only the lead search
            self.assertGreater(play_engine._brave_share(real_server, now), 0)


if __name__ == "__main__":
    unittest.main()

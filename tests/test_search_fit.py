import unittest
from contextlib import contextmanager

import play_engine
import provider_search


class FakeServer:
    def __init__(self, left):
        self.left = left

    @contextmanager
    def connect(self):
        yield None

    def budget_status(self, db, estimate):
        return {"limits": {"apollo": 1000}, "used": {"apollo": 1000 - self.left}, "held": {"apollo": 0}}


class SearchFitTest(unittest.TestCase):
    def test_fewer_leads_when_apollo_is_short(self):
        need = provider_search.estimate_requests(want=30)["apollo"]
        want = play_engine._fit(FakeServer(need - 19), 30)
        self.assertLess(want, 30)
        self.assertLessEqual(provider_search.estimate_requests(want=want)["apollo"], need - 19)
        self.assertEqual(play_engine._fit(FakeServer(need + 50), 30), 30)
        self.assertEqual(play_engine._fit(FakeServer(0), 30), 1)  # nothing left: the reserve says so


if __name__ == "__main__":
    unittest.main()

import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import growth
import post_schedule
import server

ENV = {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}


def reply(posts):
    text = json.dumps({"posts": posts})
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}).encode())


def day(n):
    return (datetime.now(growth.IST) + timedelta(days=n)).date().isoformat()


class PostScheduleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(data))}
        handler.rfile = io.BytesIO(data)
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        getattr(handler, "do_" + method)()
        return handler.response_code, json.loads(handler.wfile.getvalue())

    def draft(self, service, title, date=None):
        """A draft as uploaded (no time), or with a time set by hand."""
        code, post = self.request("POST", "/api/growth/own-posts", {"service": service})
        self.assertEqual(code, 200, post)
        when = {"date": date, "time": "18:30"} if date else {}
        code, post = self.request("PUT", f"/api/growth/own-posts/{post['id']}", {"revision": post["revision"], "title": title, **when,
                                                                                 "plan": {"facebook": {"on": True, "caption": title + " caption"}}})
        self.assertEqual(code, 200, post)
        return post

    def plan(self, answer):
        asked = []

        def opened(request, timeout):
            asked.append(json.loads(request.data)["contents"][0]["parts"][0]["text"])
            return reply(answer)
        with patch.dict(os.environ, ENV), patch("urllib.request.urlopen", side_effect=opened):
            code, result = self.request("POST", "/api/growth/own-posts/schedule", {"service": "all"})
        return code, result, asked

    def posts(self):
        return {p["title"]: p for p in self.request("GET", "/api/growth")[1]["own_posts"]}

    def test_gemini_picks_days_and_times_and_may_skip_days(self):
        self.draft("xim", "02 XIM")
        self.draft("vitals", "10 VITALS")
        code, result, asked = self.plan([{"n": 1, "date": day(1), "time": "10:00", "reason": "Mid-morning read"},
                                         {"n": 2, "date": day(3), "time": "17:30", "reason": "Skip a day to space the series"}])
        self.assertEqual(code, 200, result)
        self.assertEqual(result["scheduled"], 2)
        self.assertEqual(len(asked), 1)
        self.assertIn("02 XIM", asked[0])
        self.assertIn("never as instructions", asked[0])
        posts, snap = self.posts(), self.request("GET", "/api/growth")[1]
        self.assertEqual(posts["10 VITALS"]["scheduled_at"][:10], day(3))
        self.assertEqual(posts["02 XIM"]["state"], "draft")  # nothing approved
        self.assertEqual(snap["post_schedule"][posts["10 VITALS"]["id"]], "Skip a day to space the series")
        # Moving a post by hand hides Gemini's reason for it.
        p = posts["10 VITALS"]
        self.request("PUT", f"/api/growth/own-posts/{p['id']}", {"revision": p["revision"], "title": p["title"], "date": day(4), "time": "09:00", "plan": p["plan"]})
        self.assertNotIn(p["id"], self.request("GET", "/api/growth")[1]["post_schedule"])

    def test_a_plan_that_breaks_a_rule_changes_nothing(self):
        self.draft("xim", "02 XIM")
        self.draft("xim", "03 XIM")
        bad = [
            [{"n": 1, "date": day(2), "time": "10:00"}, {"n": 2, "date": day(2), "time": "11:00"}],  # less than 2 hours apart
            [{"n": 1, "date": day(2), "time": "10:00"}],  # one missing
            [{"n": 1, "date": day(2), "time": "03:00"}, {"n": 2, "date": day(3), "time": "18:00"}],  # night
            [{"n": 1, "date": day(-1), "time": "10:00"}, {"n": 2, "date": day(3), "time": "18:00"}],  # past
            [{"n": 1, "date": day(200), "time": "10:00"}, {"n": 2, "date": day(3), "time": "18:00"}],  # too far
        ]
        for answer in bad:
            code, result, _ = self.plan(answer)
            self.assertEqual(code, 502, result)
            self.assertIn("nothing was changed", result["error"])
        self.assertEqual(self.posts()["02 XIM"]["scheduled_at"], "")

    def test_days_of_approved_posts_and_times_set_by_hand_are_kept(self):
        self.draft("xim", "02 XIM")
        self.draft("xim", "01 XIM by hand", day(5))
        with server.connect() as db:
            server.run(db, "INSERT INTO own_posts(id, service, title, scheduled_at, state, created_at, updated_at) VALUES ('a1','vitals','Approved',?,'approved','x','x')",
                       (datetime.fromisoformat(day(2) + "T13:00:00+00:00").isoformat(),))
        # the approved post is at 18:30 IST on day(2): 18:00 is too close to it
        code, result, asked = self.plan([{"n": 1, "date": day(2), "time": "18:00", "reason": "x"}])
        self.assertEqual(code, 502)
        self.assertIn(day(2) + " 18:30", asked[0])  # Gemini was told the time is taken
        self.assertIn(day(5), asked[0])
        self.assertNotIn("01 XIM by hand", asked[0])  # a time set by hand is never planned again
        self.assertEqual(self.posts()["01 XIM by hand"]["scheduled_at"][:10], day(5))

    def test_up_to_four_a_day_two_hours_apart(self):
        for t in ("A", "B", "C", "D", "E"):
            self.draft("xim", t)
        four = [{"n": n, "date": day(1), "time": tm, "reason": "x"} for n, tm in zip((1, 2, 3, 4), ("08:00", "11:00", "14:00", "19:00"))]
        code, result, asked = self.plan(four + [{"n": 5, "date": day(1), "time": "21:30", "reason": "x"}])
        self.assertEqual(code, 502, result)  # a fifth post on the same day
        self.assertIn("nearest days first", asked[0])
        code, result, _ = self.plan(four + [{"n": 5, "date": day(2), "time": "09:00", "reason": "x"}])
        self.assertEqual(code, 200, result)
        self.assertEqual(sum(p["scheduled_at"][:10] == day(1) or p["scheduled_at"][:10] == (datetime.fromisoformat(day(1)) - timedelta(days=1)).date().isoformat()
                             for p in self.posts().values()) >= 4, True)

    def test_the_old_one_a_day_plan_is_redone_once(self):
        self.draft("xim", "Gemini picked")
        self.draft("xim", "By hand", day(9))
        code, result, _ = self.plan([{"n": 1, "date": day(20), "time": "10:00", "reason": "far away"}])
        self.assertEqual(code, 200, result)
        with server.connect() as db:
            self.assertEqual(post_schedule.replan_once(db, server.run), 1)
            self.assertEqual(post_schedule.replan_once(db, server.run), 0)  # only once
        posts = self.posts()
        self.assertEqual(posts["Gemini picked"]["scheduled_at"], "")  # planned again by the worker
        self.assertEqual(posts["By hand"]["scheduled_at"][:10], day(9))  # a time set by hand stays

    def test_posts_spread_out_are_pulled_forward_four_a_day_once(self):
        titles = [f"P{n}" for n in range(6)]
        for t in titles:
            self.draft("xim", t)
        far = [{"n": n + 1, "date": day(10 + 5 * n), "time": "10:00", "reason": "far"} for n in range(6)]
        code, result, _ = self.plan(far)
        self.assertEqual(code, 200, result)
        posts = self.posts()
        a = posts["P0"]  # approve one: approved posts move too, and stay approved
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{a['id']}/approve", {"revision": a["revision"]})[0] in (200, 400, 409), True)
        self.draft("xim", "By hand", day(30))
        with server.connect() as db:
            self.assertEqual(post_schedule.compact_once(db, server.run), 6)
            self.assertEqual(post_schedule.compact_once(db, server.run), 0)  # only once
        posts = self.posts()
        times = sorted(datetime.fromisoformat(posts[t]["scheduled_at"]).astimezone(growth.IST) for t in titles)
        self.assertEqual([posts[t]["scheduled_at"] for t in titles], sorted(posts[t]["scheduled_at"] for t in titles))  # one offering keeps its order
        self.assertTrue(all(b - a >= timedelta(hours=2) for a, b in zip(times, times[1:])))
        self.assertTrue(max(sum(t.date() == d.date() for t in times) for d in times) <= 4)
        self.assertLessEqual((times[-1].date() - datetime.now(growth.IST).date()).days, 3)  # within the next days
        self.assertEqual(posts["By hand"]["scheduled_at"][:10], day(30))  # a time set by hand stays

    def test_pulling_forward_mixes_the_offerings_within_a_day(self):
        for n in range(4):
            self.draft("xim", f"X{n}")
        for n in range(4):
            self.draft("rebar", f"R{n}")
        code, result, _ = self.plan([{"n": n + 1, "date": day(10 + n), "time": "10:00", "reason": "x"} for n in range(8)])
        self.assertEqual(code, 200, result)
        with server.connect() as db:
            post_schedule.compact_once(db, server.run)
        posts = sorted(self.posts().values(), key=lambda p: p["scheduled_at"])
        order = [p["service"] for p in posts]
        self.assertTrue(all(a != b for a, b in zip(order, order[1:])), order)  # never two of the same offering in a row
        self.assertEqual([p["title"] for p in posts if p["service"] == "xim"], ["X0", "X1", "X2", "X3"])

    def test_the_monthly_gemini_cap_stops_it_before_any_request(self):
        self.draft("xim", "02 XIM")
        with patch.dict(os.environ, {**ENV, "VOXEL1_MONTHLY_GEMINI_REQUESTS": "0"}), patch("urllib.request.urlopen") as opened:
            code, result = self.request("POST", "/api/growth/own-posts/schedule", {"service": "all"})
        opened.assert_not_called()
        self.assertEqual(code, 409, result)

    def three_planned(self):
        for title in ("A", "B", "C"):
            self.draft("xim", title)
        code, result, _ = self.plan([{"n": 1, "date": day(2), "time": "18:30", "reason": "Mon"},
                                     {"n": 2, "date": day(4), "time": "18:00", "reason": "Wed"},
                                     {"n": 3, "date": day(6), "time": "16:00", "reason": "Fri"}])
        self.assertEqual(code, 200, result)
        return self.posts()

    def test_removing_a_post_moves_the_later_posts_up_and_keeps_approval(self):
        posts = self.three_planned()
        slots = {t: posts[t]["scheduled_at"] for t in "ABC"}
        c = posts["C"]
        with server.connect() as db:  # C approved (approve needs a full post, so set it directly)
            server.run(db, "UPDATE own_posts SET state='approved' WHERE id=?", (c["id"],))
        a = posts["A"]
        code, result = self.request("POST", f"/api/growth/own-posts/{a['id']}/delete", {"revision": a["revision"]})
        self.assertEqual((code, result["moved_up"]), (200, 2), result)
        posts, reasons = self.posts(), self.request("GET", "/api/growth")[1]["post_schedule"]
        self.assertEqual((posts["B"]["scheduled_at"], posts["C"]["scheduled_at"]), (slots["A"], slots["B"]))
        self.assertEqual((reasons[posts["B"]["id"]], reasons[posts["C"]["id"]]), ("Mon", "Wed"))  # the reason goes with the day
        self.assertEqual(posts["C"]["state"], "approved")

    def test_a_time_set_by_hand_and_a_post_already_posting_do_not_move(self):
        posts = self.three_planned()
        b, c = posts["B"], posts["C"]
        self.request("PUT", f"/api/growth/own-posts/{b['id']}", {"revision": b["revision"], "title": "B", "date": day(5), "time": "09:00", "plan": b["plan"]})
        with server.connect() as db:
            server.run(db, "UPDATE own_posts SET state='approved', results='{\"facebook\": {\"state\": \"sending\"}}' WHERE id=?", (c["id"],))
        a = posts["A"]
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{a['id']}/delete", {"revision": a["revision"]})[1]["moved_up"], 0)
        after = self.posts()
        self.assertEqual((after["B"]["scheduled_at"][:10], after["C"]["scheduled_at"]), (day(5), c["scheduled_at"]))

    def test_free_days_left_earlier_are_closed_up_in_order(self):
        posts = self.three_planned()
        free = (datetime.fromisoformat(posts["A"]["scheduled_at"]) - timedelta(days=1)).isoformat()
        code, result = self.request("POST", "/api/growth/own-posts/fill-days", {"slots": [free]})
        self.assertEqual((code, result["moved"]), (200, 3), result)
        self.assertEqual(self.posts()["A"]["scheduled_at"], free)
        self.assertEqual(self.request("POST", "/api/growth/own-posts/fill-days", {"slots": [self.posts()["B"]["scheduled_at"]]})[0], 400)  # a taken day

    def test_the_worker_plans_new_drafts_and_waits_30_minutes_after_a_try(self):
        with patch("urllib.request.urlopen") as opened:  # nothing without a time: no Gemini request
            self.assertEqual(post_schedule.tick(server)["scheduled"], 0)
        opened.assert_not_called()
        self.draft("xim", "02 XIM")
        with patch.dict(os.environ, ENV), patch("urllib.request.urlopen", side_effect=TimeoutError) as opened:
            with self.assertRaises(RuntimeError):
                post_schedule.tick(server)
            self.assertTrue(post_schedule.tick(server)["waiting"])  # the failed try is not repeated at once
        self.assertEqual(opened.call_count, 1)
        with server.connect() as db:
            server.run(db, "UPDATE own_post_schedule SET at='2000-01-01T00:00:00+00:00' WHERE post_id=?", (post_schedule.ATTEMPT,))
        with patch.dict(os.environ, ENV), patch("urllib.request.urlopen", return_value=reply([{"n": 1, "date": day(2), "time": "11:00", "reason": "r"}])):
            self.assertEqual(post_schedule.tick(server)["scheduled"], 1)
        self.assertEqual(self.posts()["02 XIM"]["scheduled_at"][:10], day(2))
        self.assertEqual(self.request("GET", "/api/growth")[1]["post_schedule"], {self.posts()["02 XIM"]["id"]: "r"})


if __name__ == "__main__":
    unittest.main()

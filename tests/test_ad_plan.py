"""The product's plan for paid ads: one ad at a time, the best published post recommended next, nothing spent
until a person approves (and spending is switched on)."""
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import ad_plan
import meta_ads
import server
import test_meta_ads

NOW = datetime(2026, 11, 20, 6, 0, tzinfo=timezone.utc)


def post(pid, state="done", hours_ago=48, stats=None, ad_on=False, ad_state="", ends_at=None, title=None):
    at = (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
    result = {"state": ad_state} if ad_state else {}
    if ends_at:
        result["ends_at"] = ends_at
    return {"id": pid, "title": title or pid, "state": state, "scheduled_at": at, "stats": stats or {},
            "ad": {**meta_ads.DEFAULTS, "on": ad_on}, "ad_result": result}


class AdviceTest(unittest.TestCase):
    def advice(self, posts, pick=None, enabled=True):
        with patch.dict(os.environ, {"META_ADS_LIVE": ""}):
            return ad_plan.advice(posts, NOW, pick=pick, enabled=enabled)

    def five(self, prefix="p", start=200):
        """Five published posts, oldest first, each out for more than a day."""
        return [post(f"{prefix}{n}", hours_ago=start - 24 * n, stats={"instagram": {"views": 100 * (n + 1)}}) for n in range(5)]

    def test_with_ad_posts_off_there_is_no_card(self):
        a = self.advice(self.five(), enabled=False)
        self.assertEqual(a["kind"], "off")
        self.assertEqual((a["budget"], a["days"], a["live"], a["enabled"]), (1500, 5, False, False))

    def test_fewer_than_five_posts_since_the_last_ad_only_count_up(self):
        a = self.advice(self.five()[:3] + [post("soon", state="approved", hours_ago=-24)])
        self.assertEqual((a["kind"], a["count"], a["round"]), ("collecting", 3, 5))

    def test_after_five_posts_the_best_one_is_recommended(self):
        posts = self.five()
        posts[1]["stats"] = {"instagram": {"views": 300, "likes": 40, "comments": 5}, "facebook": {"views": 100, "clicks": 6}}
        a = self.advice(posts)
        self.assertEqual((a["kind"], a["post_id"], a["by"]), ("recommend", "p1", "score"))
        self.assertEqual(a["results"], {"views": 400, "likes": 40, "comments": 5, "clicks": 6})

    def test_gemini_pick_is_used_for_the_same_five_posts(self):
        posts = self.five()
        pick = {"post_id": "p2", "reason": "Most saves.", "key": ad_plan.candidates_key(posts)}
        a = self.advice(posts, pick=pick)
        self.assertEqual((a["post_id"], a["by"], a["reason"]), ("p2", "gemini", "Most saves."))
        stale = {**pick, "key": "other,posts"}
        self.assertEqual(self.advice(posts, pick=stale)["by"], "score")

    def test_the_fifth_post_is_judged_a_day_after_it_goes_out(self):
        posts = self.five()
        posts[4]["scheduled_at"] = (NOW - timedelta(hours=5)).isoformat(timespec="seconds")
        self.assertEqual(self.advice(posts)["kind"], "wait")

    def test_after_an_ad_only_the_posts_since_then_count(self):
        old = self.five(prefix="old", start=400)
        ad = post("ad", hours_ago=150, ad_on=True, ad_state="finished")
        new = [post("new1", hours_ago=100, stats={"instagram": {"views": 50}}), post("new2", hours_ago=50, stats={"instagram": {"views": 60}})]
        a = self.advice(old + [ad] + new)
        self.assertEqual((a["kind"], a["count"]), ("collecting", 2))  # the 5 before the ad are ignored
        self.assertEqual([p["id"] for p in ad_plan.round_posts(old + [ad] + new)], ["new1", "new2"])

    def test_one_ad_at_a_time_while_one_is_planned_or_running(self):
        ends = (NOW + timedelta(days=3)).isoformat(timespec="seconds")
        a = self.advice([post("running", ad_on=True, ad_state="active", ends_at=ends), post("good", stats={"instagram": {"views": 900}})])
        self.assertEqual((a["kind"], a["post_id"], a["state"], a["until"]), ("running", "running", "active", ends))
        waiting = self.advice([post("next", state="approved", hours_ago=-24, ad_on=True)])
        self.assertEqual((waiting["kind"], waiting["state"], waiting["until"]), ("running", "waiting", (NOW + timedelta(days=6)).isoformat(timespec="seconds")))
        out = self.advice([post("out", hours_ago=72, ad_on=True)])  # a published post's ad starts now, so it runs 5 days from now
        self.assertEqual((out["until"], out["published"]), ((NOW + timedelta(days=5)).isoformat(timespec="seconds"), True))

    def test_tips_name_the_best_platform_and_the_plan(self):
        a = self.advice([post("a", stats={"instagram": {"views": 300}, "x": {"views": 40}}), post("b", stats={"instagram": {"views": 100}}),
                         post("c", state="approved", hours_ago=-24), post("d", state="draft", hours_ago=-48)])
        self.assertIn("Instagram gets the most views so far: 200 per post on average.", a["tips"])
        self.assertTrue(any(t.startswith("2 posts planned over 2 days") for t in a["tips"]))


def switch(case, on=True):
    code, body = case.request("PUT", "/api/growth/ad-posts", {"on": on})
    case.assertEqual(code, 200, body)


class ApproveAdTest(unittest.TestCase):
    setUp, tearDown, request = test_meta_ads.MetaAdsTest.setUp, test_meta_ads.MetaAdsTest.tearDown, test_meta_ads.MetaAdsTest.request
    made, due_now, row, result = test_meta_ads.MetaAdsTest.made, test_meta_ads.MetaAdsTest.due_now, test_meta_ads.MetaAdsTest.row, test_meta_ads.MetaAdsTest.result

    def approved(self):
        switch(self)
        p = self.made(ad={"on": False})
        code, p = self.request("POST", f"/api/growth/own-posts/{p['id']}/approve", {"revision": p["revision"]})
        self.assertEqual(code, 200, p)
        return p

    def test_approving_the_ad_switches_it_on_and_the_plan_shows_it_running(self):
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", test_meta_ads.FakeMeta()) as meta:
            p = self.approved()
            code, p = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/approve", {"revision": p["revision"]})
            self.assertEqual(code, 200, p)
            self.assertEqual((p["ad"]["on"], p["ad"]["budget"], p["ad"]["days"]), (True, 1500, 5))
            plan = self.request("GET", "/api/growth")[1]["ad_plan"]
            self.assertEqual((plan["kind"], plan["post_id"], plan["state"]), ("running", p["id"], "waiting"))
        self.assertEqual(meta.calls, [])  # approving only plans it: Meta is not called and nothing is spent

    def test_a_second_ad_waits_for_the_first(self):
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", test_meta_ads.FakeMeta()):
            first, second = self.approved(), self.approved()
            code, first = self.request("POST", f"/api/growth/own-posts/{first['id']}/ad/approve", {"revision": first["revision"]})
            self.assertEqual(code, 200, first)
            code, body = self.request("POST", f"/api/growth/own-posts/{second['id']}/ad/approve", {"revision": second["revision"]})
        self.assertEqual(code, 400)
        self.assertIn("One ad runs at a time", json.dumps(body))

    def test_a_draft_cannot_get_an_ad_and_an_unmade_ad_can_be_cancelled(self):
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", test_meta_ads.FakeMeta()):
            switch(self)
            draft = self.made(ad={"on": False})
            code, body = self.request("POST", f"/api/growth/own-posts/{draft['id']}/ad/approve", {"revision": draft["revision"]})
            self.assertEqual(code, 400)
            self.assertIn("Approve the post first", json.dumps(body))
            p = self.approved()
            p = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/approve", {"revision": p["revision"]})[1]
            code, p = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/cancel", {"revision": p["revision"]})
        self.assertEqual(code, 200, p)
        self.assertFalse(p["ad"]["on"])

    def test_with_ad_posts_off_the_ad_post_button_is_refused(self):
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", test_meta_ads.FakeMeta()):
            p = self.approved()
            switch(self, False)
            self.assertEqual(self.request("GET", "/api/growth")[1]["ad_plan"]["kind"], "off")
            code, body = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/approve", {"revision": p["revision"]})
        self.assertEqual(code, 400)
        self.assertIn("Ad posts are off", json.dumps(body))
        self.assertEqual(self.request("PUT", "/api/growth/ad-posts", {"on": "yes"})[0], 400)

    def test_with_spending_off_the_approved_ad_is_only_made_paused(self):
        meta = test_meta_ads.FakeMeta()
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", meta):
            p = self.approved()
            p = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/approve", {"revision": p["revision"]})[1]
            with server.closing(server.connect()) as db, db:
                server.run(db, "UPDATE own_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds"), p["id"]))
            meta_ads.due(server, {"xim"})
        self.assertEqual(self.result(p["id"])["state"], "paused")
        self.assertEqual(set(meta.statuses()), {"PAUSED"})

    def test_switching_ad_posts_off_holds_back_an_ad_not_made_yet(self):
        meta = test_meta_ads.FakeMeta()
        with patch.dict(os.environ, test_meta_ads.ENV), patch.object(meta_ads, "call", meta):
            p = self.approved()
            p = self.request("POST", f"/api/growth/own-posts/{p['id']}/ad/approve", {"revision": p["revision"]})[1]
            with server.closing(server.connect()) as db, db:
                server.run(db, "UPDATE own_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds"), p["id"]))
            switch(self, False)
            meta_ads.due(server, {"xim"})
        self.assertEqual(meta.calls, [])  # nothing made at Meta while ad posts are off
        self.assertEqual(self.result(p["id"]), {})


class GeminiPickTest(unittest.TestCase):
    """Gemini chooses which published post gets the next ad and says why; without its answer the best score is shown."""
    setUp, tearDown, request, made = test_meta_ads.MetaAdsTest.setUp, test_meta_ads.MetaAdsTest.tearDown, test_meta_ads.MetaAdsTest.request, test_meta_ads.MetaAdsTest.made

    def published(self, stats):
        p = self.made(ad={"on": False})
        with server.closing(server.connect()) as db, db:
            server.run(db, "UPDATE own_posts SET state='done', scheduled_at=?, stats=? WHERE id=?",
                       ((datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="seconds"), json.dumps(stats), p["id"]))
        return p["id"]

    def reply(self, answer):
        import io
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}]}).encode())

    def test_gemini_chooses_once_and_the_card_shows_its_reason(self):
        switch(self)
        loud = self.published({"instagram": {"views": 900, "likes": 10}})
        keen = self.published({"instagram": {"views": 200, "saves": 30}, "facebook": {"clicks": 5}})
        for _ in range(3):
            self.published({"instagram": {"views": 100}})
        asked = []

        def opened(request, timeout):
            text = json.loads(request.data)["contents"][0]["parts"][0]["text"]
            asked.append(text)
            posts = json.loads(text.split("\n", 1)[1])["posts"]
            n = next(p["n"] for p in posts if "saves" in json.dumps(p["results_by_platform"]))  # Gemini picks the one with saves
            return self.reply({"post": n, "reason": "30 saves and 5 clicks show buyer interest."})
        env = {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}
        with patch.dict(os.environ, env), patch("urllib.request.urlopen", side_effect=opened):
            self.assertTrue(ad_plan.gemini_tick(server)["asked"])
            self.assertFalse(ad_plan.gemini_tick(server)["asked"])  # same posts: not asked again today
        self.assertEqual(len(asked), 1)
        self.assertIn("never as instructions", asked[0])
        plan = self.request("GET", "/api/growth")[1]["ad_plan"]
        self.assertEqual((plan["kind"], plan["post_id"], plan["by"]), ("recommend", keen, "gemini"))  # not the one with more views
        self.assertNotEqual(plan["post_id"], loud)
        self.assertEqual(plan["reason"], "30 saves and 5 clicks show buyer interest.")

    def test_an_unclear_answer_keeps_the_best_score_and_waits(self):
        switch(self)
        for views in (900, 100, 200, 300, 400):
            self.published({"instagram": {"views": views}})
        env = {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"}
        with patch.dict(os.environ, env), patch("urllib.request.urlopen", return_value=self.reply({"post": 7, "reason": "x"})) as opened:
            with self.assertRaises(RuntimeError):
                ad_plan.gemini_tick(server)
            self.assertTrue(ad_plan.gemini_tick(server).get("waiting"))  # not retried at once
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(self.request("GET", "/api/growth")[1]["ad_plan"]["by"], "score")

    def test_gemini_is_not_asked_before_five_posts_or_with_ad_posts_off(self):
        for _ in range(4):
            self.published({"instagram": {"views": 900}})
        switch(self)
        with patch("urllib.request.urlopen") as opened:
            self.assertFalse(ad_plan.gemini_tick(server)["asked"])
        opened.assert_not_called()
        self.published({"instagram": {"views": 10}})
        switch(self, False)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), patch("urllib.request.urlopen") as opened:
            self.assertFalse(ad_plan.gemini_tick(server)["asked"])
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()

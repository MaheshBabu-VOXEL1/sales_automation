"""Approved posts as Meta ads: always made paused, started only with the spending switch, never over budget."""
import json
import os
import unittest
import urllib.error
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import meta_ads
import own_posts
import server
import test_own_posts
import test_social_publish

ENV = {"FACEBOOK_PAGE_ID": "123", "FACEBOOK_PAGE_ACCESS_TOKEN": "page-token", "META_AD_ACCOUNT_ID": "999",
       "META_ADS_TOKEN": "ads-token", "INSTAGRAM_ACCOUNT_ID": "456", "META_ADS_LIVE": "", "META_ADS_MAX_BUDGET": "", "META_ADS_MIN_CLICKS": ""}
AD = {"on": True, "budget": 1500, "days": 5, "countries": "IN, AE, SG"}


class FakeMeta:
    """Stands in for Meta and records every request."""

    def __init__(self, clicks=0, fail_on=None, recommend=None):
        self.calls, self.clicks, self.fail_on, self.recommend = [], clicks, fail_on, recommend

    def __call__(self, method, path, fields=None):
        self.calls.append((method, path, fields or {}))
        edge = path.rsplit("/", 1)[-1]
        if edge == self.fail_on:
            self.fail_on = None
            raise urllib.error.URLError("down")
        if edge == "adimages":
            return {"images": {"bytes": {"hash": f"hash{len(self.calls)}"}}}
        if edge == "insights":
            return {"data": [{"impressions": "1000", "reach": "800", "inline_link_clicks": str(self.clicks), "spend": "600.5", "actions": [{"action_type": "post_reaction", "value": "40"}, {"action_type": "comment", "value": "3"}, {"action_type": "post", "value": "2"}]}]}
        if edge == "dsa_recommendations":
            return {"data": [{"recommendations": [self.recommend]}]} if self.recommend else {"data": []}
        if method == "GET":
            return {"preview_shareable_link": "https://fb.me/preview"}
        return {"id": edge + "-id", "success": True}

    def to(self, edge):
        return [f for m, p, f in self.calls if p.endswith("/" + edge)]

    def statuses(self):
        return [f["status"] for m, p, f in self.calls if m == "POST" and "status" in f]


class MetaAdsTest(unittest.TestCase):
    tearDown, request = test_social_publish.FacebookPublishTest.tearDown, test_social_publish.FacebookPublishTest.request

    def setUp(self):
        test_social_publish.FacebookPublishTest.setUp(self)
        # These tests are about making ads, so "Ad posts" (off by default) is switched on.
        code, body = self.request("PUT", "/api/growth/ad-posts", {"on": True})
        self.assertEqual(code, 200, body)

    def made(self, ad=AD, story=False, link="https://voxel1.com/live/"):
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        at = datetime.now(own_posts.growth.IST) + timedelta(days=1)
        body = {"revision": post["revision"], "title": "XIM launch", "link": link, "date": at.strftime("%Y-%m-%d"), "time": at.strftime("%H:%M"), "ad": ad,
                "plan": {"facebook": {"on": True, "image": "portrait", "caption": "BIM had its time.", "comment": ""}, "instagram": {"on": False, "image": "portrait", "caption": ""}}}
        code, post = self.request("PUT", f"/api/growth/own-posts/{post['id']}", body)
        self.assertEqual(code, 200, post)
        code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait", test_own_posts.picture(), "image/png")
        self.assertEqual(code, 200, post)
        if story:
            code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/story", test_own_posts.picture((1080, 1920)), "image/png")
            self.assertEqual(code, 200, post)
        return post

    def row(self, post_id):
        with closing(server.connect()) as db:
            return own_posts.get(db, server.run, post_id)

    def result(self, post_id):
        return json.loads(self.row(post_id)["ad_result"])

    def due_now(self, post):
        """Approve the post, then move its time into the past."""
        code, approved = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})
        self.assertEqual(code, 200, approved)
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE own_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds"), post["id"]))

    def set_result(self, post_id, **changes):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE own_posts SET ad_result=? WHERE id=?", (json.dumps({**self.result(post_id), **changes}), post_id))

    def running(self, meta, age_days):
        with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
            post = self.made()
            self.due_now(post)
            meta_ads.due(server, {"xim"})
        now = datetime.now(timezone.utc)
        self.set_result(post["id"], started_at=(now - timedelta(days=age_days)).isoformat(timespec="seconds"), ends_at=(now + timedelta(days=5 - age_days)).isoformat(timespec="seconds"))
        return post

    def test_ads_are_off_unless_a_post_asks_for_one(self):
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", FakeMeta()) as meta:
            post = self.made(ad={"on": False})
            self.due_now(post)
            meta_ads.due(server, {"xim"})
        self.assertEqual(meta.calls, [])
        self.assertEqual(self.result(post["id"]), {})

    def test_the_ad_is_made_paused_with_a_sign_up_button_in_feed_only_without_a_story_image(self):
        meta = FakeMeta()
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made()
            code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/ad/create", {})
        self.assertEqual(code, 200, body)
        self.assertEqual(set(body["ad_result"]), {"state", "preview"})  # no Meta IDs reach the browser
        self.assertEqual(body["ad"]["budget"], 1500)
        self.assertEqual(set(meta.statuses()), {"PAUSED"})
        adset = meta.to("adsets")[0]
        self.assertEqual(adset["lifetime_budget"], 150000)  # Rs. 1,500 in paise
        self.assertEqual((adset["billing_event"], adset["optimization_goal"]), ("IMPRESSIONS", "LINK_CLICKS"))
        self.assertEqual((adset["dsa_beneficiary"], adset["dsa_payor"]), ("Voxel1 Solutions Pvt. Ltd.", "Voxel1 Solutions Pvt. Ltd."))
        self.assertEqual(adset["targeting"]["geo_locations"], {"countries": ["IN", "AE"]})  # SG needs advertiser verification there
        self.assertEqual((adset["targeting"]["facebook_positions"], adset["targeting"]["instagram_positions"]), (["feed", "facebook_reels"], ["stream", "reels"]))
        spec = meta.to("adcreatives")[0]["object_story_spec"]
        self.assertEqual((spec["page_id"], spec["instagram_user_id"]), ("123", "456"))
        self.assertEqual(spec["link_data"]["call_to_action"], {"type": "LEARN_MORE", "value": {"link": "https://voxel1.com/live/"}})
        result = self.result(post["id"])
        self.assertEqual((result["state"], result["preview"]), ("paused", "https://fb.me/preview"))

    def test_a_story_image_adds_stories_with_the_tall_image(self):
        meta = FakeMeta()
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made(story=True)
            meta_ads.create_paused(server, post["id"])
        positions = meta.to("adsets")[0]["targeting"]
        self.assertEqual((positions["facebook_positions"], positions["instagram_positions"]), (["feed", "facebook_reels", "story"], ["stream", "reels", "story"]))
        feed = meta.to("adcreatives")[0]["asset_feed_spec"]
        self.assertEqual(feed["call_to_action_types"], ["LEARN_MORE"])
        self.assertEqual(feed["link_urls"], [{"website_url": "https://voxel1.com/live/"}])
        self.assertEqual([r["image_label"]["name"] for r in feed["asset_customization_rules"]], ["feed", "story"])
        self.assertEqual(feed["asset_customization_rules"][1]["customization_spec"]["instagram_positions"], ["story"])

    def test_ads_show_worldwide_unless_told_otherwise(self):
        self.assertEqual(meta_ads.settings("{}")["countries"], "worldwide")
        self.assertEqual(meta_ads.clean({"on": True})["countries"], "worldwide")

    def test_worldwide_is_one_setting(self):
        self.assertEqual(meta_ads.targeting({**AD, "countries": "worldwide"}, False)["geo_locations"], {"country_groups": ["worldwide"]})
        self.assertEqual(meta_ads.targeting({**AD, "countries": "worldwide"}, False)["excluded_geo_locations"], {"countries": ["TW", "SG", "TH"]})

    def test_without_the_spending_switch_the_worker_never_starts_an_ad(self):
        meta = FakeMeta()
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made()
            self.due_now(post)
            for _ in range(3):
                meta_ads.due(server, {"xim"})
        self.assertEqual(set(meta.statuses()), {"PAUSED"})
        self.assertEqual(len(meta.to("campaigns")), 1)
        self.assertEqual(self.result(post["id"])["state"], "paused")

    def test_activate_refuses_without_the_switch(self):
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", FakeMeta()) as meta:
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            with self.assertRaises(ValueError):
                meta_ads.activate(server, self.row(post["id"]))
        self.assertNotIn("ACTIVE", meta.statuses())

    def test_auto_publish_off_means_no_ad(self):
        meta = FakeMeta()
        with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
            post = self.made()
            self.due_now(post)
            meta_ads.due(server, set())
        self.assertEqual(meta.calls, [])

    def test_with_the_switch_on_the_ad_starts_at_its_time_and_the_campaign_goes_last(self):
        meta = FakeMeta()
        with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
            post = self.made()
            meta_ads.due(server, {"xim"})
            self.assertEqual(meta.calls, [])  # not approved yet
            self.due_now(post)
            meta_ads.due(server, {"xim"})
        started = [p for m, p, f in meta.calls if f.get("status") == "ACTIVE"]
        self.assertEqual(started, ["ads-id", "adsets-id", "campaigns-id"])
        self.assertEqual(self.result(post["id"])["state"], "active")

    def test_a_failed_attempt_carries_on_without_making_a_second_campaign(self):
        meta = FakeMeta(fail_on="adcreatives")
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            self.assertEqual(self.result(post["id"])["state"], "failed")
            self.assertIn("at the creative step", self.result(post["id"])["error"])
            meta_ads.create_paused(server, post["id"])
        self.assertEqual(self.result(post["id"])["state"], "paused")
        self.assertEqual((len(meta.to("campaigns")), len(meta.to("adsets")), len(meta.to("adimages"))), (1, 1, 1))

    def test_europe_advertiser_name_is_the_one_meta_suggests(self):
        meta = FakeMeta(recommend="VOXEL1 SOLUTIONS PRIVATE LIMITED")
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            meta_ads.create_paused(server, self.made()["id"])
        adset = meta.to("adsets")[0]
        self.assertEqual((adset["dsa_beneficiary"], adset["dsa_payor"]), ("VOXEL1 SOLUTIONS PRIVATE LIMITED",) * 2)

    def test_a_second_click_makes_no_second_ad(self):
        meta = FakeMeta()
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            with self.assertRaises(ValueError):
                meta_ads.create_paused(server, post["id"])
        self.assertEqual(len(meta.to("ads")), 1)

    def test_approval_checks_the_ad_settings(self):
        with patch.dict(os.environ, ENV):
            for ad, message in (({**AD, "budget": 999999}, "budget"), ({**AD, "budget": "lots"}, "budget"), ({**AD, "days": 0}, "1 to 30"), ({**AD, "countries": "India!"}, "two-letter")):
                post = self.made(ad=ad)
                code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})
                self.assertEqual(code, 400, ad)
                self.assertIn(message, body["error"])
            post = self.made(link="")
            self.assertIn("registration link", self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]["error"])
        with patch.dict(os.environ, {**ENV, "META_ADS_TOKEN": ""}):
            post = self.made()
            self.assertIn("not connected", self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]["error"])

    def test_the_budget_cap_can_be_set_on_the_server(self):
        with patch.dict(os.environ, {**ENV, "META_ADS_MAX_BUDGET": "1000"}):
            post = self.made()
            self.assertIn("Rs. 1000", self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]["error"])

    def test_low_clicks_after_two_days_stops_the_ad(self):
        meta = FakeMeta(clicks=3)
        post = self.running(meta, 2.1)
        with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
            meta_ads.due(server, {"xim"})
        result = self.result(post["id"])
        self.assertEqual(result["state"], "stopped")
        self.assertIn("fewer than 10 clicks", result["reason"])
        self.assertEqual(meta.calls[-1], ("POST", "campaigns-id", {"status": "PAUSED"}))

    def test_enough_clicks_keeps_it_running_and_early_low_clicks_are_left_alone(self):
        for clicks, age in ((50, 2.1), (0, 1)):
            meta = FakeMeta(clicks=clicks)
            post = self.running(meta, age)
            with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
                meta_ads.due(server, {"xim"})
            result = self.result(post["id"])
            self.assertEqual(result["state"], "active")
            self.assertEqual((result["numbers"]["clicks"], result["numbers"]["spent"]), (clicks, 600.5))
            self.assertEqual([result["numbers"][k] for k in ("views", "reached", "likes", "comments", "shares", "saves")], [1000, 800, 40, 3, 2, 0])

    def test_an_ended_ad_is_closed(self):
        meta = FakeMeta(clicks=50)
        post = self.running(meta, 2)
        self.set_result(post["id"], ends_at=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds"))
        with patch.dict(os.environ, {**ENV, "META_ADS_LIVE": "1"}), patch.object(meta_ads, "call", meta):
            meta_ads.due(server, {"xim"})
        self.assertEqual(self.result(post["id"])["state"], "finished")

    def test_stop_works_even_with_spending_switched_off(self):
        meta = FakeMeta()
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", meta):
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            code, _ = self.request("POST", f"/api/growth/own-posts/{post['id']}/ad/stop", {})
        self.assertEqual(code, 200)
        self.assertEqual(self.result(post["id"])["state"], "stopped")

    def test_editing_a_post_forgets_its_paused_test_ad(self):
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", FakeMeta()):
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            current = self.row(post["id"])
            code, _ = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait", test_own_posts.picture(), "image/png")
        self.assertEqual(code, 200)
        self.assertEqual(self.result(current["id"]), {})

    def test_an_active_ad_blocks_undoing_the_approval(self):
        meta = FakeMeta(clicks=50)
        post = self.running(meta, 1)
        current = self.row(post["id"])
        code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/unapprove", {"revision": current["revision"]})
        self.assertEqual(code, 400, body)

    def test_the_screen_never_gets_metas_ids_or_the_token(self):
        with patch.dict(os.environ, ENV), patch.object(meta_ads, "call", FakeMeta()):
            post = self.made()
            meta_ads.create_paused(server, post["id"])
            with closing(server.connect()) as db:
                shown = next(p for p in own_posts.snapshot(db, server.run) if p["id"] == post["id"])
        self.assertEqual(set(shown["ad_result"]), {"state", "preview"})
        self.assertNotIn("ads-token", json.dumps(shown["ad_status"]))

    def test_normal_posts_go_out_before_ads_are_touched(self):
        source = open(os.path.join(os.path.dirname(server.__file__), "content_rhythm.py"), encoding="utf-8").read()
        self.assertLess(source.index("own_posts.publish_due(api, released)"), source.index("meta_ads.due(api, released)"))


if __name__ == "__main__":
    unittest.main()

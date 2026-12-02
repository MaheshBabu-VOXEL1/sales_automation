import io
import json
import os
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from PIL import Image

import content_rhythm
import own_posts
import server
import test_social_publish

FB, FacebookPublishTest = test_social_publish.FB, test_social_publish.FacebookPublishTest


def picture(size=(1080, 1350), fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", size, (20, 60, 140)).save(out, fmt)
    return out.getvalue()


class OwnPostsTest(unittest.TestCase):
    """Posts from our own images: drafted, tested without posting, approved, then published once per platform."""
    setUp, tearDown, request = FacebookPublishTest.setUp, FacebookPublishTest.tearDown, FacebookPublishTest.request

    def made(self, when=timedelta(days=1), **plan):
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        at = datetime.now(own_posts.growth.IST) + when
        body = {"revision": post["revision"], "title": "XIM launch", "link": "https://voxel1.com/live/",
                "date": at.strftime("%Y-%m-%d"), "time": at.strftime("%H:%M"),
                "plan": {"facebook": {"on": True, "image": "portrait", "caption": "BIM had its time. #XIM", "comment": "Register for the live session: {link}"},
                         "instagram": {"on": True, "image": "portrait", "caption": "Link in bio #XIM"}, **plan}}
        code, post = self.request("PUT", f"/api/growth/own-posts/{post['id']}", body)
        self.assertEqual(code, 200, post)
        code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait", picture(), "image/png")
        self.assertEqual(code, 200, post)
        return post

    def approve(self, post):
        return self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})

    def test_draft_needs_captions_images_and_a_future_time_before_approval(self):
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        code, body = self.approve(post)
        self.assertEqual(code, 400)
        self.assertIn("Set the date and time", body["error"])
        post = self.made(instagram={"on": False})
        self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait", b"not an image", "image/png")
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait", b"not an image", "image/png")[0], 400)
        past = self.made(when=-timedelta(hours=1), instagram={"on": False})
        code, body = self.approve(past)
        # Sir, 30 Nov: a post whose time has passed takes the next free slot instead of asking for a time; it never posts at once.
        self.assertEqual((code, body["state"]), (200, "approved"))
        self.assertGreater(datetime.fromisoformat(body["moved_to"]), datetime.now(timezone.utc) + timedelta(minutes=59))
        self.assertEqual(body["scheduled_at"], body["moved_to"])
        self.assertIn(datetime.fromisoformat(body["moved_to"]).astimezone(timezone(timedelta(hours=5, minutes=30))).hour, (9, 12, 15, 18))
        code, approved = self.approve(post)
        self.assertEqual((code, approved["state"]), (200, "approved"))
        self.assertEqual(self.request("PUT", f"/api/growth/own-posts/{post['id']}", {"revision": approved["revision"], "title": "x"})[0], 400)

    def test_approved_post_can_move_to_another_future_time_and_stays_approved(self):
        code, post = self.approve(self.made(instagram={"on": False}))
        self.assertEqual(code, 200, post)
        at = datetime.now(own_posts.growth.IST) + timedelta(days=3)
        move = {"revision": post["revision"], "date": at.strftime("%Y-%m-%d"), "time": "18:30"}
        code, moved = self.request("POST", f"/api/growth/own-posts/{post['id']}/reschedule", move)
        self.assertEqual((code, moved["state"]), (200, "approved"))
        self.assertEqual(moved["scheduled_at"], at.replace(hour=18, minute=30, second=0, microsecond=0).astimezone(timezone.utc).isoformat(timespec="seconds"))
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{post['id']}/reschedule", move)[0], 409)  # stale revision
        code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/reschedule", {**move, "revision": moved["revision"], "date": "2020-01-01"})
        self.assertIn("future", body["error"])

    def test_test_shows_what_each_platform_gets_and_posts_nothing(self):
        post = self.made()
        with patch.dict(os.environ, {**FB, "VOXEL1_PUBLIC_URL": "https://example.test"}), \
             patch.object(own_posts.social_publish, "check_connection", return_value={"page_name": "Voxel1 BIM"}), \
             patch("social_accounts.check_instagram", return_value={"username": "voxel1bim"}), \
             patch.object(own_posts, "graph") as graph:
            code, result = self.request("POST", f"/api/growth/own-posts/{post['id']}/test")
        graph.assert_not_called()
        self.assertEqual(code, 200, result)
        self.assertEqual(result["problems"], {})
        self.assertEqual(result["platforms"]["facebook"]["account"], "Facebook Page Voxel1 BIM")
        self.assertEqual(result["platforms"]["facebook"]["comment"], "Register for the live session: https://voxel1.com/live/")
        self.assertEqual(result["platforms"]["instagram"]["size"], "1080 × 1350")

    def test_instagram_needs_a_feed_shaped_image_and_the_public_address(self):
        post = self.made(instagram={"on": True, "image": "story", "caption": "x"})
        self.request("POST", f"/api/growth/own-posts/{post['id']}/image/story", picture((1080, 1920)), "image/png")
        with patch.dict(os.environ, {"VOXEL1_PUBLIC_URL": "", "RENDER_EXTERNAL_URL": ""}):
            post = self.request("GET", "/api/growth")[1]["own_posts"][0]
            code, body = self.approve(post)
        self.assertEqual(code, 400)
        self.assertIn("4:5 portrait", body["error"])
        self.assertIn("public address", body["error"])

    def publish(self, post, released=("xim",)):
        with closing_db() as db, db:
            server.run(db, "UPDATE own_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), post["id"]))
        own_posts.publish_due(server, set(released))
        return self.request("GET", "/api/growth")[1]["own_posts"][0]

    def test_due_post_publishes_once_to_facebook_with_comment_and_to_instagram(self):
        calls = []

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append((method, path, fields))
            if path.endswith("/photos"):
                assert b"BIM had its time." in body and b"image/png" in body
                return {"id": "77", "post_id": "1234567890_77"}
            if path.endswith("/comments"):
                return {"id": "c1"}
            if "instagram_business_account" in path:
                return {"instagram_business_account": {"id": "17841"}}
            if path.endswith("/media"):
                return {"id": "555"}
            if "status_code" in path:
                return {"status_code": "FINISHED"}
            if path.endswith("/media_publish"):
                return {"id": "999"}
            return {"permalink": "https://www.instagram.com/p/abc/"}
        post = self.made()
        with patch.dict(os.environ, {**FB, "VOXEL1_PUBLIC_URL": "https://example.test"}):
            post = self.approve(post)[1]
            with patch.object(own_posts, "graph", side_effect=graph):
                self.assertEqual(self.publish(post, released=())["state"], "approved")  # Auto-publish off for XIM: held
                self.assertEqual(calls, [])
                done = self.publish(post)
                own_posts.publish_due(server, {"xim"})  # a second pass posts nothing again
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["results"]["facebook"]["url"], "https://www.facebook.com/1234567890_77")
        self.assertEqual(done["results"]["facebook"]["comment"], "added")
        self.assertEqual(done["results"]["instagram"]["url"], "https://www.instagram.com/p/abc/")
        self.assertEqual(sum(1 for c in calls if c[1].endswith("/photos")), 1)
        self.assertEqual([c[2] for c in calls if c[1].endswith("/comments")], [{"message": "Register for the live session: https://voxel1.com/live/"}])
        image_url = next(c[2]["image_url"] for c in calls if c[1].endswith("/media"))
        self.assertTrue(image_url.startswith("https://example.test/media/own/"))
        with closing_db() as db:
            jpeg = own_posts.public_jpeg(db, server.run, image_url.rsplit("/", 1)[1][:-4])
        self.assertEqual(jpeg[:2], b"\xff\xd8")

    def test_failure_is_recorded_and_never_retried_automatically(self):
        error = urllib.error.HTTPError("x", 400, "Bad", {}, io.BytesIO(b'{"error": {"message": "Invalid parameter"}}'))
        post = self.made(instagram={"on": False})
        with patch.dict(os.environ, FB):
            post = self.approve(post)[1]
            with patch.object(own_posts, "graph", side_effect=error) as graph:
                done = self.publish(post)
                own_posts.publish_due(server, {"xim"})
        self.assertEqual(graph.call_count, 1)
        self.assertEqual(done["results"]["facebook"]["state"], "failed")
        self.assertIn("Invalid parameter", done["results"]["facebook"]["error"])
        code, retried = self.request("POST", f"/api/growth/own-posts/{post['id']}/retry/facebook", {"revision": done["revision"]})
        self.assertEqual((code, retried["results"], retried["state"]), (200, {}, "approved"))

    def test_gemini_writes_both_captions_from_the_image_and_posts_nothing(self):
        post = self.made(facebook={"on": True, "image": "portrait", "caption": "", "comment": "Register for the live session: {link}"},
                         instagram={"on": True, "image": "portrait", "caption": ""})
        sent = []

        def reply(request, timeout=0):
            sent.append(json.loads(request.data))
            text = json.dumps({"facebook": "XIM launches 16 Nov.\n\nRegister for the live session: link in comments.\n\n#XIM",
                               "instagram": "XIM launches 16 Nov.\n\nLink in bio → register\n\n#XIM"})
            return io.BytesIO(json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}).encode())
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "5"}), \
             patch.object(own_posts.urllib.request, "urlopen", side_effect=reply), patch.object(own_posts, "graph") as graph:
            code, written = self.request("POST", f"/api/growth/own-posts/{post['id']}/captions", {"revision": post["revision"], "note": "Free session"})
        self.assertEqual(code, 200, written)
        graph.assert_not_called()
        self.assertEqual(written["state"], "draft")
        self.assertIn("link in comments", written["plan"]["facebook"]["caption"])
        self.assertIn("Link in bio", written["plan"]["instagram"]["caption"])
        self.assertEqual(written["plan"]["facebook"]["comment"], "Register for the live session: {link}")
        parts = sent[0]["contents"][0]["parts"]
        self.assertEqual(parts[0]["inline_data"]["mime_type"], "image/png")  # Gemini sees the uploaded image
        self.assertIn("Free session", parts[1]["text"])
        # A stale revision is refused before any Gemini request.
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "5"}), \
             patch.object(own_posts.urllib.request, "urlopen") as network:
            self.assertEqual(self.request("POST", f"/api/growth/own-posts/{post['id']}/captions", {"revision": post["revision"]})[0], 409)
        network.assert_not_called()

    def test_captions_need_an_image_first(self):
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "5"}), \
             patch.object(own_posts.urllib.request, "urlopen") as network:
            code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/captions", {"revision": post["revision"]})
        self.assertEqual(code, 400)
        self.assertIn("Upload an image first", body["error"])
        network.assert_not_called()

    def test_story_upload_turns_on_both_stories_and_x_stays_off(self):
        post = self.made()
        code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/story", picture((1080, 1920)), "image/png")
        self.assertEqual(code, 200, post)
        self.assertTrue(post["plan"]["instagram_story"]["on"] and post["plan"]["facebook_story"]["on"])
        self.assertFalse(post["plan"]["x"]["on"])

    def test_stories_and_x_publish_once_each_with_the_right_image(self):
        calls, x_calls = [], []

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append((method, path, fields))
            if path.endswith("/photos"):
                return {"id": "88"} if b'name="published"\r\n\r\nfalse' in body else {"id": "77", "post_id": "1234567890_77"}
            if path.endswith("/photo_stories"):
                return {"success": True, "post_id": "1234567890_99"}
            if "instagram_business_account" in path:
                return {"instagram_business_account": {"id": "17841"}}
            if path.endswith("/comments"):
                return {"id": "c1"}
            if path.endswith("/media"):
                return {"id": "555"}
            if "status_code" in path:
                return {"status_code": "FINISHED"}
            if path.endswith("/media_publish"):
                return {"id": "999"}
            return {"permalink": "https://www.instagram.com/p/abc/"}

        def x_call(url, body, content_type, keys):
            x_calls.append((url, body, content_type))
            return {"data": {"id": "321"}} if url == own_posts.X_UPLOAD else {"data": {"id": "456"}}
        post = self.made(x={"on": True, "image": "landscape", "caption": "XIM launches 16 Nov. https://voxel1.com/live/ #XIM"})
        self.request("POST", f"/api/growth/own-posts/{post['id']}/image/story", picture((1080, 1920)), "image/png")
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/landscape", picture((1600, 900)), "image/png")[1]
        xkeys = {"X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}
        with patch.dict(os.environ, {**FB, **xkeys, "VOXEL1_PUBLIC_URL": "https://example.test"}):
            code, approved = self.approve(post)
            self.assertEqual(code, 200, approved)
            with patch.object(own_posts, "graph", side_effect=graph), patch.object(own_posts, "x_call", side_effect=x_call):
                done = self.publish(approved)
                own_posts.publish_due(server, {"xim"})  # nothing posts twice
        self.assertEqual(done["state"], "done", done["results"])
        self.assertEqual(done["results"]["instagram_story"]["state"], "sent", done["results"]["instagram_story"])
        self.assertEqual(done["results"]["facebook_story"]["url"], "https://www.facebook.com/1234567890_99")
        self.assertEqual(done["results"]["x"]["url"], "https://x.com/i/web/status/456")
        self.assertEqual([c[2] for c in calls if c[1].endswith("/photo_stories")], [{"photo_id": "88"}])
        stories = [c[2] for c in calls if c[1].endswith("/media") and c[2].get("media_type") == "STORIES"]
        self.assertEqual(len(stories), 1)
        self.assertNotIn("caption", stories[0])
        self.assertEqual(len(x_calls), 2)
        self.assertEqual(json.loads(x_calls[1][1]), {"text": "XIM launches 16 Nov. https://voxel1.com/live/ #XIM", "media": {"media_ids": ["321"]}})

    def carousel(self, count=5, size=(1080, 1350), **extra_plan):
        """A draft whose Instagram, Facebook and X all take the carousel of `count` slides (extra_plan: more platforms)."""
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        for n in range(1, count + 1):
            post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/slide{n}", picture(size), "image/png")[1]
        at = datetime.now(own_posts.growth.IST) + timedelta(days=1)
        body = {"revision": post["revision"], "title": "Carousel", "link": "https://www.voxel1.com/#contact",
                "date": at.strftime("%Y-%m-%d"), "time": at.strftime("%H:%M"),
                "plan": {"facebook": {"on": True, "image": "carousel", "caption": "Five steps to XIM.", "comment": "Contact us: {link}"},
                         "instagram": {"on": True, "image": "carousel", "caption": "Five steps to XIM. Link in bio"},
                         "x": {"on": True, "image": "carousel", "caption": "Five steps to XIM #XIM"}, **extra_plan}}
        code, post = self.request("PUT", f"/api/growth/own-posts/{post['id']}", body)
        self.assertEqual(code, 200, post)
        return post

    def test_each_slide_becomes_a_tall_story_picture(self):
        for size in ((1080, 1350), (1080, 1080), (900, 1800)):
            with Image.open(io.BytesIO(own_posts.story_jpeg(picture(size)))) as story:
                self.assertEqual((story.format, story.size), ("JPEG", (1080, 1920)))
                top, middle = story.getpixel((540, 5)), story.getpixel((540, 960))
            self.assertTrue(all(abs(a - b) < 6 for a, b in zip(top, (20, 60, 140))), top)  # the slide's own colour fills the bars
            self.assertTrue(all(abs(a - b) < 6 for a, b in zip(middle, (20, 60, 140))), middle)

    def test_a_carousel_also_goes_as_one_story_per_slide_on_instagram_and_facebook(self):
        calls, counter = [], iter(range(100, 300))

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append((method, path, fields, body))
            if path.endswith("/photos"):
                return {"id": str(next(counter))}
            if path.endswith("/photo_stories"):
                return {"success": True, "post_id": f"1234567890_{next(counter)}"}
            if path.endswith("/feed"):
                return {"id": "1234567890_55"}
            if path.endswith("/comments"):
                return {"id": "c1"}
            if "instagram_business_account" in path:
                return {"instagram_business_account": {"id": "17841"}}
            if path.endswith("/media"):
                return {"id": str(next(counter))}
            if "status_code" in path:
                return {"status_code": "FINISHED"}
            if path.endswith("/media_publish"):
                return {"id": str(next(counter))}
            return {"permalink": "https://www.instagram.com/p/car/"}
        post = self.carousel(3, x={"on": False, "image": "carousel", "caption": ""},
                             instagram_story={"on": True, "image": "slides"}, facebook_story={"on": True, "image": "slides"})
        self.assertEqual((post["plan"]["instagram_story"]["image"], post["plan"]["facebook_story"]["on"]), ("slides", True))
        with patch.dict(os.environ, {**FB, "VOXEL1_PUBLIC_URL": "https://example.test"}):
            with patch.object(own_posts.social_publish, "check_connection", return_value={"page_name": "Voxel1 BIM"}), \
                 patch("social_accounts.check_instagram", return_value={"username": "voxel1bim"}), \
                 patch("social_accounts.check_x", return_value={"username": "Voxel1Bim"}):
                test = self.request("POST", f"/api/growth/own-posts/{post['id']}/test")[1]
            self.assertEqual(test["problems"].get("instagram_story"), None)
            self.assertEqual(test["platforms"]["instagram_story"]["size"], "3 stories, one per slide, each made 1080 × 1920")
            code, approved = self.approve(post)
            self.assertEqual(code, 200, approved)
            with patch.object(own_posts, "graph", side_effect=graph):
                done = self.publish(approved)
                own_posts.publish_due(server, {"xim"})  # nothing posts twice
        stories = [c[2] for c in calls if c[1].endswith("/media") and c[2].get("media_type") == "STORIES"]
        self.assertEqual(len(stories), 3)
        self.assertTrue(all("/media/own/story/" in s["image_url"] and "caption" not in s for s in stories))
        self.assertEqual(len({s["image_url"] for s in stories}), 3)  # one picture per slide
        self.assertEqual(sum(1 for c in calls if c[1].endswith("/photo_stories")), 3)
        story_photos = [c for c in calls if c[1].endswith("/photos") and b"post.jpg" in c[3]]
        self.assertEqual(len(story_photos), 3)  # Facebook gets each slide as a made story picture (JPEG)
        for result in (done["results"]["instagram_story"], done["results"]["facebook_story"]):
            self.assertEqual((result["state"], result["stories"], result["of"], len(result["ids"])), ("sent", 3, 3, 3), result)
        with closing_db() as db:
            jpeg = own_posts.public_jpeg(db, server.run, stories[0]["image_url"].rsplit("/", 1)[1][:-4], story=True)
        with Image.open(io.BytesIO(jpeg)) as story:
            self.assertEqual(story.size, (1080, 1920))

    def test_a_story_failing_after_the_first_keeps_the_rest_sent_and_says_which(self):
        sent = []

        def one(item):
            if item == "c":
                raise RuntimeError("Instagram could not process the image.")
            sent.append(item)
            return {"state": "sent", "id": str(len(sent)), "url": "u", "at": "now"}
        result = own_posts.publish_stories(["a", "b", "c", "d"], one)
        self.assertEqual((result["state"], result["stories"], result["of"], result["ids"]), ("sent", 2, 4, ["1", "2"]))
        self.assertIn("Stories 1–2 of 4 are out, but story 3 did not go", result["story_error"])
        self.assertEqual(sent, ["a", "b"])  # it stopped at the failure; nothing was posted twice
        with self.assertRaises(RuntimeError):
            own_posts.publish_stories(["c", "a"], one)  # the first failing is an ordinary failure

    def test_removing_every_slide_switches_the_slide_stories_off(self):
        post = self.carousel(2, instagram_story={"on": True, "image": "slides"}, facebook_story={"on": True, "image": "slides"})
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/slide3", picture(), "image/png")[1]
        for slot in ("slide1", "slide2", "slide3"):
            code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/{slot}/remove", {"revision": post["revision"]})
            self.assertEqual(code, 200, post)
        self.assertEqual([post["plan"][n]["on"] for n in ("instagram", "instagram_story", "facebook_story")], [False, False, False])

    def test_carousel_posts_all_slides_to_instagram_and_facebook_and_four_to_x(self):
        calls, x_calls, counter = [], [], iter(range(100, 200))

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append((method, path, fields, body))
            if path.endswith("/photos"):
                assert b'name="published"\r\n\r\nfalse' in body  # slides are uploaded unpublished first
                return {"id": str(next(counter))}
            if path.endswith("/feed"):
                return {"id": "1234567890_55"}
            if path.endswith("/comments"):
                return {"id": "c1"}
            if "instagram_business_account" in path:
                return {"instagram_business_account": {"id": "17841"}}
            if path.endswith("/media"):
                return {"id": str(next(counter))}
            if "status_code" in path:
                return {"status_code": "FINISHED"}
            if path.endswith("/media_publish"):
                return {"id": "999"}
            return {"permalink": "https://www.instagram.com/p/car/"}

        def x_call(url, body, content_type, keys):
            x_calls.append((url, body))
            return {"data": {"id": str(300 + len(x_calls))}} if url == own_posts.X_UPLOAD else {"data": {"id": "456"}}
        post = self.carousel(5)
        xkeys = {"X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}
        with patch.dict(os.environ, {**FB, **xkeys, "VOXEL1_PUBLIC_URL": "https://example.test"}):
            with patch.object(own_posts.social_publish, "check_connection", return_value={"page_name": "Voxel1 BIM"}), \
                 patch("social_accounts.check_instagram", return_value={"username": "voxel1bim"}), \
                 patch("social_accounts.check_x", return_value={"username": "Voxel1Bim"}):
                test = self.request("POST", f"/api/growth/own-posts/{post['id']}/test")[1]
            self.assertEqual(test["problems"], {})
            self.assertEqual((test["platforms"]["instagram"]["size"], test["platforms"]["x"]["size"]), ("5 slides of 1080 × 1350", "5 slides of 1080 × 1350 (slide 5 goes as a reply)"))
            code, approved = self.approve(post)
            self.assertEqual(code, 200, approved)
            with patch.object(own_posts, "graph", side_effect=graph), patch.object(own_posts, "x_call", side_effect=x_call):
                done = self.publish(approved)
                own_posts.publish_due(server, {"xim"})  # nothing posts twice
        self.assertEqual(done["state"], "done", done["results"])
        # Facebook: 5 unpublished photos, then one post that shows them all, then the link comment.
        self.assertEqual(sum(1 for c in calls if c[1].endswith("/photos")), 5)
        feed = next(c[2] for c in calls if c[1].endswith("/feed"))
        self.assertEqual(feed["message"], "Five steps to XIM.")
        self.assertEqual([json.loads(feed[f"attached_media[{n}]"])["media_fbid"] for n in range(5)], ["100", "101", "102", "103", "104"])
        self.assertEqual((done["results"]["facebook"]["url"], done["results"]["facebook"]["slides"], done["results"]["facebook"]["comment"]),
                         ("https://www.facebook.com/1234567890_55", 5, "added"))
        # Instagram: one item per slide, in order, then the carousel with the caption.
        media = [c[2] for c in calls if c[1].endswith("/media")]
        items = [m for m in media if m.get("is_carousel_item") == "true"]
        self.assertEqual(len(items), 5)
        self.assertTrue(all(m["image_url"].startswith("https://example.test/media/own/") and "caption" not in m for m in items))
        parent = next(m for m in media if m.get("media_type") == "CAROUSEL")
        self.assertEqual((parent["children"], parent["caption"]), ("105,106,107,108,109", "Five steps to XIM. Link in bio"))
        self.assertEqual(done["results"]["instagram"]["url"], "https://www.instagram.com/p/car/")
        # X: its limit is 4 images, so slides 1-4 are one post and slide 5 follows as a reply to it.
        uploads = [c for c in x_calls if c[0] == own_posts.X_UPLOAD]
        self.assertEqual(len(uploads), 5)
        tweets = [json.loads(c[1]) for c in x_calls if c[0] == own_posts.X_TWEETS]
        self.assertEqual(len(tweets), 2)
        self.assertEqual(tweets[0], {"text": "Five steps to XIM #XIM", "media": {"media_ids": ["301", "302", "303", "304"]}})
        self.assertEqual(tweets[1], {"text": "Slide 5 of 5", "reply": {"in_reply_to_tweet_id": "456"}, "media": {"media_ids": ["306"]}})
        self.assertEqual(done["results"]["x"]["replies"], ["456"])
        self.assertNotIn("reply_error", done["results"]["x"])

    def test_x_reply_failure_keeps_the_post_sent(self):
        pics = [(b"x", "image/jpeg")] * 6
        post = {"plan": {"x": {"caption": "Six steps"}}}
        tweets = []

        def x_call(url, body, content_type, keys):
            if url == own_posts.X_UPLOAD:
                return {"data": {"id": "77"}}
            tweets.append(json.loads(body))
            if len(tweets) == 2:
                raise ValueError("X said no")
            return {"data": {"id": "900"}}
        with patch.object(own_posts, "x_keys", return_value=["a", "b", "c", "d"]), patch.object(own_posts, "x_call", side_effect=x_call), \
             patch.object(own_posts, "multipart", return_value=(b"", "m")):
            result = own_posts.publish_x(pics, post)
        self.assertEqual((result["state"], result["id"]), ("sent", "900"))
        self.assertEqual(tweets[1]["text"], "Slides 5–6 of 6")
        self.assertIn("slides 5–6 did not go", result["reply_error"])
        self.assertNotIn("replies", result)

    def test_a_carousel_needs_two_slides_of_instagram_shape(self):
        one = self.carousel(1)
        code, body = self.approve(one)
        self.assertEqual(code, 400)
        self.assertIn("at least 2 slides", body["error"])
        tall = self.carousel(3, size=(1080, 1920))
        with patch.dict(os.environ, {"VOXEL1_PUBLIC_URL": "https://example.test"}):
            code, body = self.approve(tall)
        self.assertEqual(code, 400)
        self.assertIn("Every Instagram carousel slide", body["error"])
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{one['id']}/image/slide11", picture(), "image/png")[0], 400)  # at most 10

    def test_a_wrong_image_can_be_taken_off_a_draft(self):
        post = self.made(x={"on": True, "image": "landscape", "caption": "X text"})
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/landscape", picture((1600, 900)), "image/png")[1]
        code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/landscape/remove", {"revision": post["revision"]})
        self.assertEqual(code, 200, post)
        listed = self.request("GET", "/api/growth")[1]["own_posts"][0]
        self.assertEqual(set(listed["images"]), {"portrait"})  # only the wrong image went
        self.assertFalse(listed["plan"]["x"]["on"])  # X used it, so X is switched off
        self.assertTrue(listed["plan"]["facebook"]["on"] and listed["plan"]["instagram"]["on"])
        self.assertEqual(self.request("POST", f"/api/growth/own-posts/{post['id']}/image/landscape/remove", {"revision": listed["revision"]})[0], 404)
        with patch.dict(os.environ, {"VOXEL1_PUBLIC_URL": "https://example.test"}):
            code, approved = self.approve(listed)
        self.assertEqual(code, 200, approved)
        code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/portrait/remove", {"revision": approved["revision"]})
        self.assertEqual(code, 400)  # an approved post keeps its images
        self.assertIn("Undo the approval", body["error"])

    def test_x_text_over_280_and_missing_keys_block_approval(self):
        post = self.made(x={"on": True, "image": "portrait", "caption": "x" * 281})
        with patch.dict(os.environ, {"X_API_KEY": "", "X_API_SECRET": "", "X_ACCESS_TOKEN": "", "X_ACCESS_TOKEN_SECRET": ""}):
            code, body = self.approve(post)
        self.assertEqual(code, 400)
        self.assertIn("280 characters", body["error"])
        self.assertIn("X is not connected", body["error"])

    def published(self, minutes_ago=30):
        """A post as if it went out minutes ago on all five platforms."""
        post = self.made()
        at = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")
        results = {"facebook": {"state": "sent", "id": "107_1", "url": "https://www.facebook.com/107_1", "at": at},
                   "instagram": {"state": "sent", "id": "555", "url": "https://www.instagram.com/p/abc/", "at": at},
                   "instagram_story": {"state": "sent", "id": "556", "url": "", "at": at},
                   "facebook_story": {"state": "sent", "url": "https://www.facebook.com/107_9", "at": at},  # older result: ID from the link
                   "x": {"state": "sent", "id": "456", "url": "https://x.com/i/web/status/456", "at": at}}
        with closing_db() as db, db:
            server.run(db, "UPDATE own_posts SET state='done', results=? WHERE id=?", (json.dumps(results), post["id"]))
        return post

    def test_results_are_read_from_every_platform_and_kept(self):
        post, calls, x_urls = self.published(), [], []

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append(path)
            if path.startswith(("556", "107_9")):
                raise AssertionError("Stories are not monitored: " + path)
            if path.startswith("107_1/insights"):
                return {"data": [{"name": "post_media_view", "period": "lifetime", "values": [{"value": 470}]},
                                 {"name": "post_total_media_view_unique", "period": "lifetime", "values": [{"value": 130}]},
                                 {"name": "post_total_media_view_unique", "period": "day", "values": [{"value": 2}]},
                                 {"name": "post_clicks", "period": "lifetime", "values": [{"value": 12}]}]}
            if path.startswith("107_1?fields="):
                return {"shares": {"count": 3}, "reactions": {"summary": {"total_count": 21}}, "comments": {"summary": {"total_count": 4}}}
            if path.startswith("555/insights"):
                return {"data": [{"name": n, "period": "lifetime", "values": [{"value": v}]} for n, v in
                                 (("views", 900), ("reach", 600), ("likes", 50), ("comments", 5), ("shares", 7), ("saved", 9))]}
            raise AssertionError(path)

        def urlopen(request, timeout=None):
            x_urls.append((request.full_url, request.get_header("Authorization")))
            return io.BytesIO(json.dumps({"data": {"public_metrics": {"impression_count": 300, "like_count": 8, "reply_count": 1,
                                                                      "retweet_count": 2, "quote_count": 1, "bookmark_count": 4}}}).encode())
        xkeys = {"X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}
        with patch.dict(os.environ, {**FB, **xkeys}), patch.object(own_posts, "graph", side_effect=graph), \
             patch.object(own_posts.urllib.request, "urlopen", side_effect=urlopen):
            own_posts.refresh_stats(server)
            reads = len(calls)
            own_posts.refresh_stats(server)  # read again only when its time comes
        self.assertEqual(len(calls), reads)
        stats = self.request("GET", "/api/growth")[1]["own_posts"][0]["stats"]
        self.assertEqual({k: v for k, v in stats["facebook"].items() if k != "at"},
                         {"views": 470, "reached": 130, "clicks": 12, "likes": 21, "comments": 4, "shares": 3})
        self.assertEqual({k: v for k, v in stats["instagram"].items() if k != "at"},
                         {"views": 900, "reached": 600, "likes": 50, "comments": 5, "shares": 7, "saves": 9})
        self.assertNotIn("instagram_story", stats)  # stories are not monitored
        self.assertNotIn("facebook_story", stats)
        self.assertEqual({k: v for k, v in stats["x"].items() if k != "at"}, {"views": 300, "likes": 8, "comments": 1, "shares": 3, "saves": 4})
        self.assertEqual(x_urls[0][0], "https://api.x.com/2/tweets/456?tweet.fields=public_metrics")
        self.assertTrue(x_urls[0][1].startswith("OAuth "))
        # A failed later read keeps the last numbers and says why.
        with closing_db() as db, db:
            old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="seconds")
            server.run(db, "UPDATE own_posts SET stats=? WHERE id=?", (json.dumps({"instagram": {**stats["instagram"], "at": old}}), post["id"]))
        with patch.dict(os.environ, {**FB, "X_API_KEY": ""}), patch.object(own_posts, "graph", side_effect=urllib.error.URLError("down")):
            own_posts.refresh_stats(server)
        stats = self.request("GET", "/api/growth")[1]["own_posts"][0]["stats"]
        self.assertEqual(stats["instagram"]["views"], 900)
        self.assertIn("No answer from Instagram", stats["instagram"]["error"])
        self.assertIn("X is not connected", stats["x"]["error"])
        # A refused token is an error, not a missing metric: it is reported and the numbers are kept.
        def denied(*args, **kwargs):
            raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b'{"error":{"message":"An access token is required","code":104}}'))
        with closing_db() as db, db:
            server.run(db, "UPDATE own_posts SET stats=? WHERE id=?", (json.dumps({"instagram": {**stats["instagram"], "at": old}}), post["id"]))
        with patch.dict(os.environ, FB), patch.object(own_posts, "graph", side_effect=denied):
            own_posts.refresh_stats(server)
        stats = self.request("GET", "/api/growth")[1]["own_posts"][0]["stats"]
        self.assertEqual(stats["instagram"]["views"], 900)
        self.assertIn("access token", stats["instagram"]["error"])
        # A post Meta cannot find (deleted on the app) refuses every metric: reported, numbers kept.
        def gone(*args, **kwargs):
            raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b'{"error":{"message":"Object with ID 555 does not exist","code":100}}'))
        with closing_db() as db, db:
            server.run(db, "UPDATE own_posts SET stats=? WHERE id=?", (json.dumps({"instagram": {**stats["instagram"], "at": old}}), post["id"]))
        with patch.dict(os.environ, FB), patch.object(own_posts, "graph", side_effect=gone):
            own_posts.refresh_stats(server)
        stats = self.request("GET", "/api/growth")[1]["own_posts"][0]["stats"]
        self.assertEqual(stats["instagram"]["views"], 900)
        self.assertIn("does not exist", stats["instagram"]["error"])

    def test_refresh_button_reads_now_but_not_twice_in_five_minutes(self):
        post, calls = self.published(minutes_ago=3 * 24 * 60), []

        def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
            calls.append(path)
            return {"data": []} if "/insights" in path else {}
        with patch.dict(os.environ, {**FB, "X_API_KEY": ""}), patch.object(own_posts, "graph", side_effect=graph):
            code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/stats")
            reads = len(calls)
            self.request("POST", f"/api/growth/own-posts/{post['id']}/stats")
        self.assertEqual(code, 200, body)
        self.assertGreater(reads, 0)
        self.assertEqual(len(calls), reads)
        self.assertEqual(body["stats"]["facebook"]["shares"], 0)

    def test_results_timetable(self):
        now = datetime.now(timezone.utc)
        sent = lambda hours: {"at": (now - timedelta(hours=hours)).isoformat()}
        checked = lambda hours: (now - timedelta(hours=hours)).isoformat()
        due = own_posts.stats_due
        self.assertTrue(due("instagram", sent(1), None, now))
        self.assertFalse(due("instagram", sent(5), checked(0.5), now))   # hourly on the first day
        self.assertTrue(due("instagram", sent(5), checked(1), now))
        self.assertFalse(due("instagram", sent(48), checked(3), now))    # then every 6 hours
        self.assertTrue(due("instagram", sent(48), checked(6), now))
        self.assertFalse(due("instagram", sent(40 * 24), checked(7), now))  # stops after 30 days
        self.assertFalse(due("instagram_story", sent(2), None, now))        # stories are never read
        self.assertFalse(due("facebook_story", sent(2), None, now))
        self.assertFalse(due("x", sent(20), checked(6), now))            # X costs per read: every 12 hours
        self.assertFalse(due("x", sent(10 * 24), checked(13), now))      # for a week
        self.assertFalse(due("linkedin", sent(5 / 60), None, now))       # LinkedIn can't count a post for a few minutes
        self.assertTrue(due("linkedin", sent(11 / 60), None, now))
        self.assertTrue(due("facebook", sent(1 / 60), None, now))

    def test_image_is_public_only_while_approved(self):
        post = self.made()
        with closing_db() as db:
            token = server.run(db, "SELECT token FROM own_post_images WHERE post_id=?", (post["id"],)).fetchone()["token"]
            with self.assertRaises(LookupError):
                own_posts.public_jpeg(db, server.run, token)


def closing_db():
    from contextlib import closing
    return closing(server.connect())


if __name__ == "__main__":
    unittest.main()

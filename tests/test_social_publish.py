import io
import json
import os
import struct
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import patch

import server
import social_publish

FB = {"FACEBOOK_PAGE_ID": "1234567890", "FACEBOOK_PAGE_ACCESS_TOKEN": "TEST-PAGE-TOKEN-xyz"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 1080, 1080) + b"\x08\x06\x00\x00\x00" + b"\x00" * 64


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FacebookPublishTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db = server.DB_PATH
        server.DB_PATH = Path(self.temp.name) / "test.db"
        server.init_db()

    def tearDown(self):
        server.DB_PATH = self.old_db
        self.temp.cleanup()

    def request(self, method, path, body=None, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(data)), "Content-Type": content_type}
        handler.rfile = io.BytesIO(data)
        handler.wfile = io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "response_code", code)
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        getattr(handler, "do_" + method)()
        return handler.response_code, json.loads(handler.wfile.getvalue())

    def approved_post(self, channel="Facebook"):
        code, item = self.request("POST", "/api/growth/items", {"service": "bim", "kind": "content", "title": "Clash detection",
                                                               "body": "Caption for the Page.", "channel": channel})
        self.assertEqual(code, 200, item)
        item = self.request("PATCH", f"/api/growth/content/{item['id']}", {"action": "review", "revision": item["revision"]})[1]
        return self.request("PATCH", f"/api/growth/items/{item['id']}", {"action": "approve", "revision": item["revision"]})[1]

    def publish(self, item, png=PNG, revision=None, confirm=False):
        query = f"?revision={item['revision'] if revision is None else revision}" + ("&confirm_unposted=1" if confirm else "")
        return self.request("POST", f"/api/growth/content/{item['id']}/facebook/publish{query}", png, "image/png")

    def state(self, item_id):
        snap = self.request("GET", "/api/growth")[1]
        return next(i for i in snap["items"] if i["id"] == item_id), next(m for m in snap["content_workflow"] if m["item_id"] == item_id)

    def test_not_connected_never_calls_facebook(self):
        post = self.approved_post()
        with patch.dict(os.environ, {}, clear=False), patch.object(social_publish.urllib.request, "urlopen") as call:
            os.environ.pop("FACEBOOK_PAGE_ACCESS_TOKEN", None)
            code, body = self.publish(post)
            self.assertEqual(code, 400)
            self.assertIn("not connected", body["error"])
            self.assertEqual(self.request("POST", "/api/growth/facebook/check")[0], 400)
            call.assert_not_called()
        self.assertEqual(self.request("GET", "/api/growth")[1]["facebook"], {"configured": False, "graph_version": "v23.0"})

    def test_successful_publish_records_post_and_keeps_token_private(self):
        post = self.approved_post()
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen",
                                                      return_value=Reply(b'{"id": "55", "post_id": "1234567890_99"}')) as call:
            code, body = self.publish(post)
            self.assertEqual((code, body["posted_url"]), (200, "https://www.facebook.com/1234567890_99"))
            sent = call.call_args.args[0]
            self.assertEqual(sent.full_url, "https://graph.facebook.com/v23.0/1234567890/photos")
            self.assertNotIn("TOKEN", sent.full_url)
            self.assertIn(b"Caption for the Page.", sent.data)
            self.assertIn(PNG, sent.data)
            self.assertEqual(call.call_count, 1)
            item, meta = self.state(post["id"])
            self.assertEqual((item["state"], meta["publish_state"], meta["posted_url"]), ("done", "sent", "https://www.facebook.com/1234567890_99"))
            self.assertTrue(meta["published_at"])
            # Published posts are locked, and a second click cannot post again.
            self.assertEqual(self.publish(item)[0], 400)
            self.assertEqual(call.call_count, 1)
            snapshot = json.dumps(self.request("GET", "/api/growth")[1])
            self.assertNotIn("TEST-PAGE-TOKEN", snapshot)
            self.assertNotIn("1234567890\"", snapshot.replace("facebook.com/1234567890", ""))  # The page ID is not exposed as a setting.

    def test_only_reviewed_approved_current_facebook_posts_can_publish(self):
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen") as call:
            linkedin = self.approved_post("LinkedIn")
            self.assertEqual(self.publish(linkedin)[0], 400)
            code, pending = self.request("POST", "/api/growth/items", {"service": "bim", "kind": "content", "title": "T", "body": "B", "channel": "Facebook"})
            self.assertEqual(self.publish(pending)[0], 400)
            post = self.approved_post()
            self.assertEqual(self.publish(post, revision=post["revision"] - 1)[0], 409)
            for bad in (b"not a png", PNG[:16] + struct.pack(">II", 800, 800) + PNG[24:]):
                self.assertEqual(self.publish(post, png=bad)[0], 400)
            self.assertEqual(self.request("POST", f"/api/growth/content/{post['id']}/facebook/publish?revision={post['revision']}", PNG, "text/plain")[0], 400)
            self.request("PUT", "/api/growth/settings/bim", {"paused": True})
            self.assertEqual(self.publish(post)[0], 400)
            call.assert_not_called()

    def test_failure_keeps_post_approved_and_unknown_outcome_needs_confirmation(self):
        post = self.approved_post()
        error = urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b'{"error": {"message": "Invalid token TEST-PAGE-TOKEN-xyz"}}'))
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen", side_effect=error):
            code, body = self.publish(post)
        self.assertEqual(code, 502)
        self.assertNotIn("TEST-PAGE-TOKEN", body["error"])
        item, meta = self.state(post["id"])
        self.assertEqual((item["state"], meta["publish_state"]), ("approved", "failed"))
        self.assertNotIn("TEST-PAGE-TOKEN", meta["publish_error"])
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen", side_effect=TimeoutError()):
            self.assertEqual(self.publish(item)[0], 502)  # A failed attempt may be retried once the person presses again.
        item, meta = self.state(post["id"])
        self.assertEqual(meta["publish_state"], "uncertain")
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen",
                                                      return_value=Reply(b'{"post_id": "1234567890_7"}')) as call:
            code, body = self.publish(item)
            self.assertEqual(code, 400)  # Might already be on the Page.
            self.assertIn("Check the Facebook Page", body["error"])
            call.assert_not_called()
            self.assertEqual(self.publish(item, confirm=True)[0], 200)

    def test_connection_check_reads_page_name_only(self):
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen", return_value=Reply(b'{"name": "Voxel1 Test", "id": "1"}')) as call:
            code, body = self.request("POST", "/api/growth/facebook/check")
        self.assertEqual((code, body), (200, {"page_name": "Voxel1 Test"}))
        sent = call.call_args.args[0]
        self.assertIsNone(sent.data)  # A read, not a post.
        self.assertNotIn("TOKEN", sent.full_url)


class CarouselTest(unittest.TestCase):
    """A carousel is a cover plus one slide per key point, approved together and published as one post."""
    setUp, tearDown = FacebookPublishTest.setUp, FacebookPublishTest.tearDown
    request, state, publish = FacebookPublishTest.request, FacebookPublishTest.state, FacebookPublishTest.publish

    def carousel(self, approved=True):
        from contextlib import closing
        import content_rhythm
        code, item = self.request("POST", "/api/growth/items", {"service": "bim", "kind": "content", "title": "Three checks",
            "body": "Federate weekly. Assign every clash. Re-run after each freeze.", "channel": "Facebook", "due": "2026-10-27", "due_time": "10:00"})
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO content_rhythm_posts(item_id, idea_approved, preparation, format) VALUES (?, 1, 'ready', 'carousel')", (item["id"],))
            if approved:  # the real final-approval path, with a distinct image per slide
                item = content_rhythm.approve_final(db, server.run, item["id"], item["revision"], [PNG, PNG + b"slide2", PNG + b"slide3", PNG + b"slide4"])
        return item

    def test_carousel_publishes_every_slide_as_one_post(self):
        post = self.carousel()
        replies = [Reply(b'{"id": "701"}'), Reply(b'{"id": "702"}'), Reply(b'{"id": "703"}'), Reply(b'{"id": "704"}'), Reply(b'{"id": "1234567890_88"}')]
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen", side_effect=replies) as call:
            code, body = self.publish(post)
        self.assertEqual((code, body["posted_url"]), (200, "https://www.facebook.com/1234567890_88"))
        sent = [c.args[0] for c in call.call_args_list]
        self.assertEqual([r.full_url.rsplit("/", 1)[1] for r in sent], ["photos"] * 4 + ["feed"])
        self.assertTrue(all(b'name="published"\r\n\r\nfalse' in r.data for r in sent[:4]))
        self.assertIn(b"slide4", sent[3].data)
        feed = urllib.parse.parse_qs(sent[4].data.decode())
        self.assertEqual([json.loads(feed[f"attached_media[{n}]"][0])["media_fbid"] for n in range(4)], ["701", "702", "703", "704"])
        self.assertEqual(feed["message"][0], post["body"])
        self.assertTrue(all("TOKEN" not in r.full_url for r in sent))
        self.assertEqual(self.state(post["id"])[1]["publish_state"], "sent")

    def test_slide_upload_failure_posts_nothing_and_stays_retryable(self):
        post = self.carousel()
        with patch.dict(os.environ, FB), patch.object(social_publish.urllib.request, "urlopen", side_effect=[Reply(b'{"id": "701"}'), TimeoutError()]) as call:
            code, _ = self.publish(post)
        self.assertEqual((code, call.call_count), (502, 2))  # no feed post was attempted
        self.assertEqual(self.state(post["id"])[1]["publish_state"], "failed")

    def test_final_approval_needs_every_slide_and_format_switch_remakes_approved_post(self):
        from contextlib import closing
        import content_rhythm
        import draft_outputs
        post = self.carousel(approved=False)
        self.assertEqual(len(draft_outputs.carousel_points({}, post["body"])), 3)
        self.assertIn("2 / 4", draft_outputs.slide_svg(post["title"], post["body"], None, "bim", 2))
        with self.assertRaises(ValueError):
            draft_outputs.slide_svg(post["title"], post["body"], None, "bim", 5)
        with closing(server.connect()) as db, db:
            with self.assertRaises(ValueError):
                content_rhythm.approve_final(db, server.run, post["id"], post["revision"], [PNG])
            approved = content_rhythm.approve_final(db, server.run, post["id"], post["revision"], [PNG] * 4)
            saved = server.run(db, "SELECT approved_slides FROM content_rhythm_posts WHERE item_id=?", (post["id"],)).fetchone()
            self.assertEqual((approved["state"], len(json.loads(saved["approved_slides"]))), ("approved", 3))
            with self.assertRaises(ValueError):  # already a carousel
                content_rhythm.set_format(db, server.run, post["id"], {"format": "carousel", "revision": approved["revision"]})
            item = content_rhythm.set_format(db, server.run, post["id"], {"format": "single", "note": "Keep it short", "revision": approved["revision"]})
            meta = server.run(db, "SELECT p.format, p.preparation, p.approved_slides, w.brief, w.scheduled_at FROM content_rhythm_posts p JOIN content_workflow w ON w.item_id=p.item_id WHERE p.item_id=?", (post["id"],)).fetchone()
        self.assertEqual((item["state"], item["body"]), ("pending", ""))  # unscheduled, remade, back for approval
        self.assertEqual((meta["format"], meta["preparation"], meta["approved_slides"], meta["scheduled_at"]), ("single", "", "", ""))
        self.assertIn("Change requested: Make this post a single image. Keep it short", meta["brief"])

    def test_format_switch_before_idea_approval_keeps_the_idea(self):
        from contextlib import closing
        import content_rhythm
        idea = self.carousel(approved=False)
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE content_rhythm_posts SET idea_approved=0 WHERE item_id=?", (idea["id"],))
            item = content_rhythm.set_format(db, server.run, idea["id"], {"format": "single", "revision": idea["revision"]})
            meta = server.run(db, "SELECT format, idea_approved FROM content_rhythm_posts WHERE item_id=?", (idea["id"],)).fetchone()
        self.assertEqual((item["state"], item["revision"], meta["format"], meta["idea_approved"]), ("pending", idea["revision"] + 1, "single", 0))


    def test_change_note_remakes_post_or_rewrites_idea(self):
        from contextlib import closing
        import content_rhythm
        post = self.carousel()  # approved and scheduled
        with closing(server.connect()) as db, db:
            with self.assertRaises(ValueError):
                content_rhythm.request_changes(db, server.run, post["id"], {"note": "", "revision": post["revision"]})
            item = content_rhythm.request_changes(db, server.run, post["id"], {"note": "Shorter, mention Riyadh", "revision": post["revision"]})
            meta = server.run(db, "SELECT p.preparation, p.approved_slides, w.brief, w.scheduled_at FROM content_rhythm_posts p JOIN content_workflow w ON w.item_id=p.item_id WHERE p.item_id=?", (post["id"],)).fetchone()
        self.assertEqual((item["state"], item["body"]), ("pending", ""))  # back for approval, caption to be remade
        self.assertEqual((meta["preparation"], meta["approved_slides"], meta["scheduled_at"]), ("", "", ""))
        self.assertIn("Change requested: Shorter, mention Riyadh", meta["brief"])
        idea = self.carousel(approved=False)
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE content_rhythm_posts SET idea_approved=0, preparation='' WHERE item_id=?", (idea["id"],))
            content_rhythm.request_changes(db, server.run, idea["id"], {"note": "A post about Revit families", "revision": idea["revision"]})
            brief = server.run(db, "SELECT brief FROM content_workflow WHERE item_id=?", (idea["id"],)).fetchone()["brief"]
        self.assertTrue(brief.endswith("Change requested: A post about Revit families"))  # added to the idea, not replacing it

if __name__ == "__main__":
    unittest.main()

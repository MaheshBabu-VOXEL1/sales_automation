import io
import json
import os
import struct
import tempfile
import unittest
import urllib.error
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


if __name__ == "__main__":
    unittest.main()

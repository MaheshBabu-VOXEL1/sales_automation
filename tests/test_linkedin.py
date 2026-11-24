"""The company LinkedIn Page: connected once by a page admin, posts only approved posts as the Page, reads their numbers."""
import json
import os
import time
import unittest
import urllib.error
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from cryptography.fernet import Fernet

import linkedin
import own_posts
import server
import test_own_posts
import test_social_publish

ENV = {"LINKEDIN_CLIENT_ID": "client-id", "LINKEDIN_CLIENT_SECRET": "client-secret", "LINKEDIN_TOKEN_KEY": Fernet.generate_key().decode(),
       "LINKEDIN_REDIRECT_URI": "https://example.test/api/linkedin/callback", "LINKEDIN_ORGANIZATION_ID": "", "LINKEDIN_VERSION": ""}
ORG = "urn:li:organization:35917912"


class FakeLinkedIn:
    """Stands in for LinkedIn and records every request."""

    def __init__(self, admin_of=ORG, refresh=True, fail_post=None):
        self.calls, self.admin_of, self.refresh, self.fail_post = [], admin_of, refresh, fail_post

    def __call__(self, method, url, token=None, body=None, form=None, raw=None, content_type=None, timeout=60):
        self.calls.append({"method": method, "url": url, "token": token, "body": body, "form": form, "raw": raw})
        if url == linkedin.TOKEN:
            tokens = {"access_token": "access-" + form["grant_type"], "expires_in": 5184000, "scope": linkedin.SCOPES.replace(" ", ",")}
            if self.refresh:
                tokens.update(refresh_token="refresh-1", refresh_token_expires_in=31536000)
            return {}, tokens
        if "organizationAcls" in url:
            return {}, {"elements": [{"organization": self.admin_of, "role": "ADMINISTRATOR", "state": "APPROVED"}]}
        if "/organizations/" in url:
            return {}, {"localizedName": "Voxel1 BIM"}
        if "initializeUpload" in url:
            return {}, {"value": {"uploadUrl": "https://upload.example/abc", "image": "urn:li:image:C4D"}}
        if url.startswith("https://upload.example/"):
            return {}, {}
        if url.endswith("/rest/posts"):
            if self.fail_post:
                raise self.fail_post
            return {"x-restli-id": "urn:li:share:7001"}, {}
        if "organizationalEntityShareStatistics" in url:
            return {}, {"elements": [{"totalShareStatistics": {"impressionCount": 1200, "uniqueImpressionsCount": 900, "clickCount": 31,
                                                                "likeCount": 44, "commentCount": 5, "shareCount": 3, "engagement": 0.07}}]}
        raise AssertionError("unexpected LinkedIn request " + url)

    def to(self, part):
        return [c for c in self.calls if part in c["url"]]


class Private:
    """The server as seen with private sign-in on (connecting LinkedIn needs it)."""
    AUTH_USER, AUTH_PASSWORD, PUBLIC_NO_AUTH = "owner", "secret", False

    def __getattr__(self, name):
        return getattr(server, name)


class LinkedInTest(unittest.TestCase):
    setUp_base, tearDown, request = test_social_publish.FacebookPublishTest.setUp, test_social_publish.FacebookPublishTest.tearDown, test_social_publish.FacebookPublishTest.request

    def setUp(self):
        self.setUp_base()
        self.env = patch.dict(os.environ, ENV)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        test_social_publish.FacebookPublishTest.tearDown(self)

    def connect(self, fake):
        url, browser = linkedin.begin(Private())
        query = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
        with patch.object(linkedin, "call", side_effect=fake):
            linkedin.callback(Private(), {"state": [query["state"]], "code": ["the-code"]}, browser)
        return url

    def status(self):
        return self.request("GET", "/api/growth")[1]["linkedin"]

    def made(self, caption="BIM had its time. Register: https://voxel1.com/live #XIM #BIM"):
        post = self.request("POST", "/api/growth/own-posts", {"service": "xim"})[1]
        at = datetime.now(own_posts.growth.IST) + timedelta(days=1)
        body = {"revision": post["revision"], "title": "XIM launch", "link": "https://voxel1.com/live", "date": at.strftime("%Y-%m-%d"), "time": at.strftime("%H:%M"),
                "plan": {"facebook": {"on": False}, "instagram": {"on": False}, "linkedin": {"on": True, "image": "square", "caption": caption}}}
        code, post = self.request("PUT", f"/api/growth/own-posts/{post['id']}", body)
        self.assertEqual(code, 200, post)
        code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/image/square", test_own_posts.picture((1200, 1200)), "image/png")
        self.assertEqual(code, 200, post)
        return post

    def test_connect_asks_only_for_company_page_permissions_and_stores_the_token_encrypted(self):
        self.assertEqual(self.status(), {"configured": True, "connected": False, "page": "", "until": "", "renews": False})
        fake = FakeLinkedIn()
        url = self.connect(fake)
        self.assertIn("scope=w_organization_social+r_organization_social+rw_organization_admin", url)
        self.assertNotIn("w_member_social", url)
        state = self.status()
        self.assertEqual((state["connected"], state["page"], state["renews"]), (True, "Voxel1 BIM", True))
        with closing(server.connect()) as db:
            saved = server.run(db, "SELECT tokens FROM linkedin_account").fetchone()["tokens"]
        self.assertNotIn("access-", saved)  # encrypted at rest
        self.assertEqual(fake.to(linkedin.TOKEN)[0]["form"]["redirect_uri"], ENV["LINKEDIN_REDIRECT_URI"])

    def test_connect_is_refused_for_a_stolen_state_or_someone_who_is_not_a_page_admin(self):
        url, browser = linkedin.begin(Private())
        state = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))["state"]
        with patch.object(linkedin, "call", side_effect=FakeLinkedIn()):
            with self.assertRaises(ValueError):
                linkedin.callback(Private(), {"state": [state], "code": ["c"]}, "another-browser")
        with self.assertRaisesRegex(ValueError, "not an admin"):
            self.connect(FakeLinkedIn(admin_of="urn:li:organization:1"))
        self.assertFalse(self.status()["connected"])

    def test_without_sign_in_or_keys_nothing_connects(self):
        with patch.multiple(server, AUTH_USER="", AUTH_PASSWORD=""):
            with self.assertRaisesRegex(ValueError, "sign-in"):
                linkedin.begin(server)  # private sign-in off
        with patch.dict(os.environ, {"LINKEDIN_CLIENT_SECRET": ""}):
            self.assertEqual(self.status()["configured"], False)
            with self.assertRaisesRegex(ValueError, "LINKEDIN_CLIENT_SECRET"):
                linkedin.begin(Private())

    def test_a_post_cannot_be_approved_for_linkedin_until_it_is_connected(self):
        post = self.made()
        code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})
        self.assertEqual(code, 400)
        self.assertIn("Connect LinkedIn", body["error"])
        self.connect(FakeLinkedIn())
        code, body = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})
        self.assertEqual((code, body["state"]), (200, "approved"), body)

    def publish(self, post, fake, released=("xim",)):
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE own_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), post["id"]))
        with patch.object(linkedin, "call", side_effect=fake):
            own_posts.publish_due(server, set(released))
        return self.request("GET", "/api/growth")[1]["own_posts"][0]

    def test_due_post_goes_to_the_page_once_with_its_image_and_hashtags(self):
        self.connect(FakeLinkedIn())
        post = self.made()
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]
        fake = FakeLinkedIn()
        self.assertEqual(self.publish(post, fake, released=())["state"], "approved")  # Auto-publish off: nothing sent
        self.assertEqual(fake.calls, [])
        done = self.publish(post, fake)
        with patch.object(linkedin, "call", side_effect=fake):
            own_posts.publish_due(server, {"xim"})  # a second pass posts nothing again
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["results"]["linkedin"]["url"], "https://www.linkedin.com/feed/update/urn:li:share:7001/")
        sent = fake.to("/rest/posts")
        self.assertEqual(len(sent), 1)
        body = sent[0]["body"]
        self.assertEqual((body["author"], body["visibility"], body["content"]["media"]["id"]), (ORG, "PUBLIC", "urn:li:image:C4D"))
        self.assertEqual(body["commentary"], "BIM had its time. Register: https://voxel1.com/live {hashtag|\\#|XIM} {hashtag|\\#|BIM}")
        self.assertEqual(fake.to("initializeUpload")[0]["body"], {"initializeUploadRequest": {"owner": ORG}})
        self.assertTrue(fake.to("upload.example")[0]["raw"].startswith(b"\x89PNG"))

    def test_a_refused_post_is_failed_and_a_lost_answer_is_unclear_never_retried(self):
        self.connect(FakeLinkedIn())
        refused = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
        refused.read = lambda: json.dumps({"message": "Not enough permissions"}).encode()
        post = self.made()
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]
        result = self.publish(post, FakeLinkedIn(fail_post=refused))["results"]["linkedin"]
        self.assertEqual(result["state"], "failed")
        self.assertIn("HTTP 403: Not enough permissions", result["error"])
        self.assertIn("Community Management API", result["error"])
        with closing(server.connect()) as db, db:
            server.run(db, "DELETE FROM own_posts")
        post = self.made()
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]
        fake = FakeLinkedIn(fail_post=urllib.error.URLError("timeout"))
        self.assertEqual(self.publish(post, fake)["results"]["linkedin"]["state"], "uncertain")
        self.publish(post, fake)
        self.assertEqual(len(fake.to("/rest/posts")), 1)

    def test_numbers_are_read_for_the_page_post(self):
        self.connect(FakeLinkedIn())
        post = self.made()
        post = self.request("POST", f"/api/growth/own-posts/{post['id']}/approve", {"revision": post["revision"]})[1]
        fake = FakeLinkedIn()
        post = self.publish(post, fake)
        with patch.object(linkedin, "call", side_effect=fake):
            # Just posted: LinkedIn can't count it yet, so nothing is asked (no "Unable to get activityIds" error).
            code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/stats")
            self.assertNotIn("linkedin", post["stats"])
            self.assertEqual(fake.to("organizationalEntityShareStatistics"), [])
            with patch.object(own_posts, "LINKEDIN_SETTLE", 0):  # 10 minutes later
                code, post = self.request("POST", f"/api/growth/own-posts/{post['id']}/stats")
        self.assertEqual(code, 200, post)
        numbers = post["stats"]["linkedin"]
        self.assertEqual([numbers[k] for k in ("views", "reached", "clicks", "likes", "comments", "shares")], [1200, 900, 31, 44, 5, 3])
        self.assertIn("shares=List(urn%3Ali%3Ashare%3A7001)", fake.to("organizationalEntityShareStatistics")[0]["url"])

    def test_an_expired_access_token_is_renewed_and_without_a_refresh_token_it_asks_to_reconnect(self):
        self.connect(FakeLinkedIn())
        with closing(server.connect()) as db, db:
            account = linkedin.stored(db, server.run)
            account["expires_at"] = time.time() - 10
            tokens = {k: account[k] for k in ("access_token", "expires_at", "refresh_token", "refresh_expires_at")}
            server.run(db, "UPDATE linkedin_account SET tokens=?", (linkedin.cipher().encrypt(json.dumps(tokens).encode()).decode(),))
        fake = FakeLinkedIn()
        with patch.object(linkedin, "call", side_effect=fake):
            self.assertEqual(linkedin.access_token(server), "access-refresh_token")
        self.assertEqual(fake.to(linkedin.TOKEN)[0]["form"]["refresh_token"], "refresh-1")
        self.connect(FakeLinkedIn(refresh=False))
        with closing(server.connect()) as db, db:
            account = linkedin.stored(db, server.run)
            server.run(db, "UPDATE linkedin_account SET tokens=?", (linkedin.cipher().encrypt(json.dumps({"access_token": "a", "expires_at": time.time() - 10}).encode()).decode(),))
        self.assertFalse(self.status()["connected"])
        with self.assertRaisesRegex(ValueError, "run out"):
            linkedin.access_token(server)

    def test_post_text_escapes_linkedin_markup(self):
        self.assertEqual(linkedin.commentary("Faster (90%) delivery_now @team #XIM"), "Faster \\(90%\\) delivery\\_now \\@team {hashtag|\\#|XIM}")

    def test_disconnect_forgets_the_connection(self):
        self.connect(FakeLinkedIn())
        linkedin.disconnect(server)
        self.assertFalse(self.status()["connected"])


if __name__ == "__main__":
    unittest.main()

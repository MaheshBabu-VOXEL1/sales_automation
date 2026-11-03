import os
import unittest
from unittest.mock import patch

import social_accounts
from test_social_publish import FB, FacebookPublishTest, Reply

X = {"X_API_KEY": "KEY-abc", "X_API_SECRET": "SECRET-abc", "X_ACCESS_TOKEN": "TOKEN-abc", "X_ACCESS_TOKEN_SECRET": "TSECRET-abc"}
CLEAR = {k: "" for k in ("FACEBOOK_PAGE_ID", "FACEBOOK_PAGE_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID", "INSTAGRAM_ACCESS_TOKEN", *X)}


class SocialAccountsTest(unittest.TestCase):
    """Instagram and X are connect-only: a check reads the username and never posts."""
    setUp, tearDown, request = FacebookPublishTest.setUp, FacebookPublishTest.tearDown, FacebookPublishTest.request

    def test_not_set_up_never_calls_out(self):
        with patch.dict(os.environ, CLEAR), patch.object(social_accounts.urllib.request, "urlopen") as call:
            self.assertEqual(self.request("GET", "/api/growth")[1]["social"],
                             {"instagram": {"configured": False, "publishing": False}, "x": {"configured": False, "publishing": False}})
            for account in ("instagram", "x"):
                code, body = self.request("POST", f"/api/growth/{account}/check")
                self.assertEqual(code, 400)
                self.assertIn("not connected", body["error"])
            call.assert_not_called()

    def test_instagram_is_read_through_the_facebook_page(self):
        reply = Reply(b'{"instagram_business_account": {"username": "voxel1", "id": "17"}, "id": "1"}')
        with patch.dict(os.environ, {**CLEAR, **FB}), patch.object(social_accounts.urllib.request, "urlopen", return_value=reply) as call:
            self.assertTrue(self.request("GET", "/api/growth")[1]["social"]["instagram"]["configured"])
            self.assertEqual(self.request("POST", "/api/growth/instagram/check"), (200, {"username": "voxel1"}))
        sent = call.call_args.args[0]
        self.assertIsNone(sent.data)  # A read, not a post.
        self.assertIn("/1234567890?fields=instagram_business_account", sent.full_url)
        self.assertNotIn("TOKEN", sent.full_url)

    def test_instagram_without_a_linked_account_says_so(self):
        with patch.dict(os.environ, {**CLEAR, **FB}), patch.object(social_accounts.urllib.request, "urlopen", return_value=Reply(b'{"id": "1"}')):
            code, body = self.request("POST", "/api/growth/instagram/check")
        self.assertEqual(code, 502)
        self.assertIn("No Instagram professional account", body["error"])

    def test_x_check_reads_username_with_a_signed_request(self):
        with patch.dict(os.environ, {**CLEAR, **X}), patch.object(social_accounts.urllib.request, "urlopen",
                                                                  return_value=Reply(b'{"data": {"id": "9", "username": "voxel1hq"}}')) as call:
            self.assertTrue(self.request("GET", "/api/growth")[1]["social"]["x"]["configured"])
            self.assertEqual(self.request("POST", "/api/growth/x/check"), (200, {"username": "voxel1hq"}))
        sent = call.call_args.args[0]
        self.assertIsNone(sent.data)
        self.assertEqual(sent.full_url, "https://api.x.com/2/users/me")
        auth = sent.get_header("Authorization")
        self.assertTrue(auth.startswith("OAuth "))
        self.assertIn('oauth_consumer_key="KEY-abc"', auth)
        self.assertIn('oauth_signature="', auth)
        self.assertNotIn("SECRET", auth)

    def test_errors_never_echo_secrets(self):
        import io
        import urllib.error
        error = urllib.error.HTTPError(social_accounts.X_ME, 401, "Unauthorized", {}, io.BytesIO(b'{"title": "Unauthorized TOKEN-abc"}'))
        with patch.dict(os.environ, {**CLEAR, **X}), patch.object(social_accounts.urllib.request, "urlopen", side_effect=error):
            code, body = self.request("POST", "/api/growth/x/check")
        self.assertEqual(code, 502)
        self.assertEqual(body["error"], "X returned HTTP 401: Unauthorized [secret]")


if __name__ == "__main__":
    unittest.main()

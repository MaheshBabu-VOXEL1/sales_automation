"""Connect the company Instagram and X (Twitter) accounts. Connect only: nothing here can post.

Configuration (server environment, never sent to the browser):
  Instagram: the professional account linked to the Facebook Page. Uses FACEBOOK_PAGE_ID and
    FACEBOOK_PAGE_ACCESS_TOKEN (needs instagram_basic); optional INSTAGRAM_ACCOUNT_ID, INSTAGRAM_ACCESS_TOKEN.
  X: X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET (the app's keys and the company
    account's access token, OAuth 1.0a).

A check reads the account's username only, so a person can confirm the right account is connected.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import social_publish

X_ME = "https://api.x.com/2/users/me"
X_KEYS = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")


def env(name):
    return os.environ.get(name, "").strip()


def instagram_config():
    fb = social_publish.config()
    account = env("INSTAGRAM_ACCOUNT_ID")
    return {"account": account if account.isdigit() else "", "page": fb["page"],
            "token": env("INSTAGRAM_ACCESS_TOKEN") or fb["token"], "version": fb["version"]}


def status():
    """Readiness for the UI: whether settings exist. Never includes tokens or account IDs."""
    ig = instagram_config()
    return {"instagram": {"configured": bool(ig["token"] and (ig["account"] or ig["page"])), "publishing": False},
            "x": {"configured": all(env(k) for k in X_KEYS), "publishing": False}}


def safe_error(name, exc, secrets_=()):
    """A UI-safe reason, with any secret stripped just in case."""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = json.loads(exc.read().decode("utf-8", "replace"))
            message = str((body.get("error") or {}).get("message", "") if isinstance(body.get("error"), dict)
                          else body.get("detail") or body.get("title") or "")[:300]
        except (ValueError, AttributeError):
            message = ""
        for secret in secrets_:
            if secret:
                message = message.replace(secret, "[secret]")
        return f"{name} returned HTTP {exc.code}" + (f": {message}" if message else "")
    return f"{name} could not be reached"


def read_json(request, name, secrets_):
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError(safe_error(name, exc, secrets_)) from None


def check_instagram():
    """Read the Instagram username: directly, or through the account linked to the Facebook Page."""
    c = instagram_config()
    if not (c["token"] and (c["account"] or c["page"])):
        raise ValueError("Instagram is not connected. Connect Facebook first, or add INSTAGRAM_ACCOUNT_ID and INSTAGRAM_ACCESS_TOKEN to the server environment.")
    base = f"https://graph.facebook.com/{c['version']}/"
    url = base + (f"{c['account']}?fields=username" if c["account"] else f"{c['page']}?fields=instagram_business_account%7Busername%7D")
    data = read_json(urllib.request.Request(url, headers={"Authorization": "Bearer " + c["token"]}), "Instagram", (c["token"],))
    username = data.get("username") if c["account"] else (data.get("instagram_business_account") or {}).get("username")
    if not username:
        raise RuntimeError("No Instagram professional account is linked to the Facebook Page. Link it in the Page's settings (and give the token instagram_basic), then check again.")
    return {"username": str(username)[:100]}


def oauth1_header(method, url, key, secret, token, token_secret, params=None):
    """OAuth 1.0a header; params are the request's query fields, which are part of the signature."""
    q = lambda s: urllib.parse.quote(str(s), safe="~")
    oauth = {"oauth_consumer_key": key, "oauth_nonce": secrets.token_hex(16), "oauth_signature_method": "HMAC-SHA1",
             "oauth_timestamp": str(int(time.time())), "oauth_token": token, "oauth_version": "1.0"}
    params = "&".join(f"{q(k)}={q(v)}" for k, v in sorted({**(params or {}), **oauth}.items()))
    base = "&".join((method, q(url), q(params)))
    digest = hmac.new(f"{q(secret)}&{q(token_secret)}".encode(), base.encode(), hashlib.sha1).digest()
    oauth["oauth_signature"] = base64.b64encode(digest).decode()
    return "OAuth " + ", ".join(f'{q(k)}="{q(v)}"' for k, v in sorted(oauth.items()))


def check_x():
    """Read the X username of the account the access token belongs to."""
    keys = [env(k) for k in X_KEYS]
    if not all(keys):
        raise ValueError("X is not connected. Add X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN and X_ACCESS_TOKEN_SECRET to the server environment.")
    request = urllib.request.Request(X_ME, headers={"Authorization": oauth1_header("GET", X_ME, *keys)})
    data = read_json(request, "X", keys)
    username = (data.get("data") or {}).get("username")
    if not username:
        raise RuntimeError("X did not return the account name. Check the keys and try again.")
    return {"username": str(username)[:100]}


CHECKS = {"instagram": check_instagram, "x": check_x}

"""Publish one approved, reviewed post to the company Facebook Page, only when a person asks.

Configuration (server environment, never sent to the browser):
  FACEBOOK_PAGE_ID, FACEBOOK_PAGE_ACCESS_TOKEN (needs pages_manage_posts), optional FACEBOOK_GRAPH_VERSION.

Safety: one post per click; no automatic retry. A post is claimed ('sending') before the request so a
second click cannot post twice. If the outcome is unknown (timeout), the post is marked 'uncertain' and
can only be retried after the person confirms they checked the Page.
"""
import json
import os
import re
import struct
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from datetime import datetime, timezone

import growth

GRAPH = "https://graph.facebook.com/"
DEFAULT_VERSION = "v23.0"
MAX_PNG = 5 * 1024 * 1024


def config():
    page, token = os.environ.get("FACEBOOK_PAGE_ID", "").strip(), os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN", "").strip()
    version = os.environ.get("FACEBOOK_GRAPH_VERSION", "").strip() or DEFAULT_VERSION
    if not re.fullmatch(r"v\d+\.\d+", version):
        version = DEFAULT_VERSION
    return {"page": page if page.isdigit() else "", "token": token, "version": version}


def status():
    """Readiness for the UI: whether settings exist. Never includes the token or the page ID."""
    c = config()
    return {"configured": bool(c["page"] and c["token"]), "graph_version": c["version"]}


def safe_error(exc):
    """A UI-safe reason. Graph error messages are short and do not contain the token; strip any just in case."""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            error = json.loads(exc.read().decode("utf-8", "replace")).get("error", {})
            message = str(error.get("message", ""))[:300]
        except (ValueError, AttributeError):
            message = ""
        token = config()["token"]
        if token:
            message = message.replace(token, "[token]")
        return f"Facebook returned HTTP {exc.code}" + (f": {message}" if message else "")
    return "Facebook could not be reached"


def check_png(data):
    """A real 1080 × 1080 PNG under the size limit."""
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= MAX_PNG or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Send the post's graphic as a PNG up to 5 MB.")
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) != (1080, 1080):
        raise ValueError("The graphic must be 1080 × 1080 pixels.")


def check_connection():
    """Read the Page name with the configured token: confirms the settings without posting anything."""
    c = config()
    if not (c["page"] and c["token"]):
        raise ValueError("Facebook is not connected. Add FACEBOOK_PAGE_ID and FACEBOOK_PAGE_ACCESS_TOKEN to the server environment.")
    request = urllib.request.Request(f"{GRAPH}{c['version']}/{c['page']}?fields=name", headers={"Authorization": "Bearer " + c["token"]})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return {"page_name": str(json.load(response).get("name", ""))[:200]}
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError(safe_error(exc)) from None


def multipart(fields, png):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode() for name, value in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="source"; filename="post.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + bytes(png) + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), boundary


def publish_facebook(api, item_id, revision, png, confirm_unposted=False):
    c = config()
    if not (c["page"] and c["token"]):
        raise ValueError("Facebook is not connected. Add FACEBOOK_PAGE_ID and FACEBOOK_PAGE_ACCESS_TOKEN to the server environment.")
    check_png(png)
    # 1. Claim the post in its own transaction so a second click or tab cannot publish it again.
    with closing(api.connect()) as db, db:
        row = api.run(db, "SELECT * FROM growth_items WHERE id=? AND kind='content'" + (" FOR UPDATE" if hasattr(db,"info") else ""), (item_id,)).fetchone()
        if not row:
            raise ValueError("Content item not found.")
        item = dict(row)
        meta = api.run(db, "SELECT reviewed, publish_state FROM content_workflow WHERE item_id=?", (item_id,)).fetchone()
        if type(revision) is not int or revision != item["revision"]:
            raise growth.Conflict("This post changed. Reload and check the latest version before publishing.")
        if item["channel"] != "Facebook":
            raise ValueError("Only posts planned for Facebook can be published to the Facebook Page.")
        if item["state"] != "approved" or not meta or not meta["reviewed"] or not item["body"].strip():
            raise ValueError("Review and approve the current caption and graphic before publishing.")
        if growth.is_paused(db, api.run, item["service"]):
            raise ValueError("Resume the workspace before publishing.")
        if meta["publish_state"] == "sending" and not confirm_unposted:
            raise ValueError("This post is already being published. If that was more than a few minutes ago, check the Facebook Page, then confirm it is not there.")
        if meta["publish_state"] == "uncertain" and not confirm_unposted:
            raise ValueError("The last attempt may have been posted. Check the Facebook Page first, then confirm it is not there.")
        claimed = api.run(db, "UPDATE content_workflow SET publish_state='sending', publish_error='' WHERE item_id=? AND publish_state=? AND EXISTS (SELECT 1 FROM growth_items WHERE id=? AND revision=? AND state='approved')", (item_id, meta["publish_state"],item_id,revision))
        if claimed.rowcount != 1:
            raise growth.Conflict("Another worker already claimed this post. Reload before retrying.")
        growth.event(db, api.run, item["service"], item_id, None, "facebook_publish_started", {"title": item["title"]})
    # 2. One request to the Graph API; the token goes in the form body, never in the URL.
    body, boundary = multipart({"caption": item["body"], "published": "true", "access_token": c["token"]}, png)
    request = urllib.request.Request(f"{GRAPH}{c['version']}/{c['page']}/photos", data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.load(response)
        post_id = str(result.get("post_id") or result.get("id") or "")
        if not re.fullmatch(r"[0-9_]+", post_id):
            raise ValueError("Facebook did not return a post ID")
    except urllib.error.HTTPError as exc:
        return finish_failure(api, item, "failed", safe_error(exc))  # Facebook answered: the post was not created.
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return finish_failure(api, item, "uncertain", "No clear answer from Facebook. Check the Page before trying again.")
    # 3. Record the real post: link, time and locked caption, exactly like a manually recorded post.
    url = "https://www.facebook.com/" + post_id
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE growth_items SET state='done', revision=revision+1, updated_at=? WHERE id=?", (stamp, item_id))
        api.run(db, "UPDATE content_workflow SET publish_state='sent', publish_error='', posted_url=?, published_at=? WHERE item_id=?",
                (url, stamp, item_id))
        growth.event(db, api.run, item["service"], item_id, None, "facebook_published", {"title": item["title"], "posted_url": url})
    return {"message": "Published to the Facebook Page.", "posted_url": url}


def finish_failure(api, item, state, reason):
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE content_workflow SET publish_state=?, publish_error=? WHERE item_id=?", (state, reason[:500], item["id"]))
        growth.event(db, api.run, item["service"], item["id"], None, "facebook_publish_" + state, {"title": item["title"], "error": reason[:500]})
    raise RuntimeError(reason + (" The post stays approved." if state == "failed" else ""))

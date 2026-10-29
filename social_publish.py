"""Publish one approved, reviewed post (one graphic, or a carousel of slides) to the company Facebook Page.

Configuration (server environment, never sent to the browser):
  FACEBOOK_PAGE_ID, FACEBOOK_PAGE_ACCESS_TOKEN (needs pages_manage_posts), optional FACEBOOK_GRAPH_VERSION.

Safety: one post per click; no automatic retry. A post is claimed ('sending') before the request so a
second click cannot post twice. If the outcome is unknown (timeout), the post is marked 'uncertain' and
can only be retried after the person confirms they checked the Page.
"""
import base64
import json
import os
import re
import struct
import urllib.error
import urllib.parse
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


IMAGE_SIZES = ((1080, 1080), (1080, 1350), (1080, 1920), (1200, 628))


def check_png(data):
    """A real PNG under the size limit: a 1080 × 1080 card or an AI image in one of the Agent settings sizes."""
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= MAX_PNG or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Send the post's graphic as a PNG up to 5 MB.")
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) not in IMAGE_SIZES:
        raise ValueError("The graphic must be 1080 × 1080, 1080 × 1350, 1080 × 1920 or 1200 × 628 pixels.")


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
        # An approved carousel publishes the exact slides saved at final approval, whatever image the caller sent.
        slides = api.run(db, "SELECT format, approved_png, approved_slides, approved_revision FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
        images = [png]
        if slides and slides["format"] == "carousel" and slides["approved_slides"] and slides["approved_revision"] == item["revision"]:
            images = [base64.b64decode(slides["approved_png"])] + [base64.b64decode(s) for s in json.loads(slides["approved_slides"])]
        growth.event(db, api.run, item["service"], item_id, None, "facebook_publish_started", {"title": item["title"], "images": len(images)})
    # 2. Requests to the Graph API; the token goes in the form body, never in the URL.
    if len(images) == 1:
        body, boundary = multipart({"caption": item["body"], "published": "true", "access_token": c["token"]}, images[0])
        try:
            post_id = graph_post(c, "photos", body, f"multipart/form-data; boundary={boundary}", ("post_id", "id"))
        except urllib.error.HTTPError as exc:
            return finish_failure(api, item, "failed", safe_error(exc))  # Facebook answered: the post was not created.
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return finish_failure(api, item, "uncertain", "No clear answer from Facebook. Check the Page before trying again.")
    else:
        # Carousel: upload each slide unpublished (never shown on the Page), then create one post attaching them all.
        media = []
        for image in images:
            body, boundary = multipart({"published": "false", "access_token": c["token"]}, image)
            try:
                media.append(graph_post(c, "photos", body, f"multipart/form-data; boundary={boundary}", ("id",)))
            except urllib.error.HTTPError as exc:
                return finish_failure(api, item, "failed", safe_error(exc) + " (while uploading slides; nothing was posted)")
            except (urllib.error.URLError, TimeoutError, ValueError, OSError):
                return finish_failure(api, item, "failed", "Facebook could not be reached while uploading slides; nothing was posted.")
        fields = {"message": item["body"], "access_token": c["token"],
                  **{f"attached_media[{n}]": json.dumps({"media_fbid": fbid}) for n, fbid in enumerate(media)}}
        try:
            post_id = graph_post(c, "feed", urllib.parse.urlencode(fields).encode(), "application/x-www-form-urlencoded", ("id",))
        except urllib.error.HTTPError as exc:
            return finish_failure(api, item, "failed", safe_error(exc))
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


def graph_post(c, edge, body, content_type, id_fields):
    """One POST to the Page's Graph edge; returns the created object's ID or raises."""
    request = urllib.request.Request(f"{GRAPH}{c['version']}/{c['page']}/{edge}", data=body, method="POST", headers={"Content-Type": content_type})
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)
    found = next((str(result[k]) for k in id_fields if result.get(k)), "")
    if not re.fullmatch(r"[0-9_]+", found):
        raise ValueError("Facebook did not return an ID")
    return found


def finish_failure(api, item, state, reason):
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE content_workflow SET publish_state=?, publish_error=? WHERE item_id=?", (state, reason[:500], item["id"]))
        growth.event(db, api.run, item["service"], item["id"], None, "facebook_publish_" + state, {"title": item["title"], "error": reason[:500]})
    raise RuntimeError(reason + (" The post stays approved." if state == "failed" else ""))

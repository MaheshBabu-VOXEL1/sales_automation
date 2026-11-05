"""Posts made from our own images (sir: images made in another AI tool, not Gemini), with a caption per platform.

A post is drafted, approved by a person, then published at its scheduled time to the Facebook Page feed (with the
registration link as the first comment) and the Instagram feed. Publishing needs approval, the content worker on
(VOXEL1_CONTENT_AUTOMATION=1) and Auto-publish on in the offering's saved Agent settings. Test shows exactly what each
platform would get and posts nothing. Each platform is attempted once; a failure is never retried automatically.

Instagram fetches the image from a public, unguessable address on this site (VOXEL1_PUBLIC_URL, else Render's
RENDER_EXTERNAL_URL), served only while the post is approved.
"""
import base64
import io
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import closing
from datetime import datetime, timezone

import growth
import social_publish

SLOTS = {"square": "Square", "portrait": "Portrait 4:5", "story": "Story 9:16", "landscape": "Landscape"}
PLATFORMS = {"facebook": "Facebook Page", "instagram": "Instagram"}
DEFAULT_COMMENT = "Register for the live session: {link}"
MAX_IMAGE = 8 * 1024 * 1024
IG_CAPTION = 2200
DONE = ("sending", "sent", "uncertain", "failed")


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS own_posts (
        id TEXT PRIMARY KEY, service TEXT NOT NULL, title TEXT NOT NULL, scheduled_at TEXT NOT NULL DEFAULT '',
        link TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL DEFAULT 'draft',
        results TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    run(db, """CREATE TABLE IF NOT EXISTS own_post_images (
        post_id TEXT NOT NULL, slot TEXT NOT NULL, image TEXT NOT NULL, mime TEXT NOT NULL, width INTEGER NOT NULL,
        height INTEGER NOT NULL, token TEXT NOT NULL, PRIMARY KEY(post_id, slot))""")


def blank_plan():
    return {"facebook": {"on": True, "image": "portrait", "caption": "", "comment": DEFAULT_COMMENT},
            "instagram": {"on": True, "image": "portrait", "caption": ""}}


def snapshot(db, run):
    images = {}
    for r in run(db, "SELECT post_id, slot, width, height FROM own_post_images"):
        images.setdefault(r["post_id"], {})[r["slot"]] = {"width": r["width"], "height": r["height"]}
    return [{**dict(r), "plan": json.loads(r["plan"]), "results": json.loads(r["results"]), "images": images.get(r["id"], {})}
            for r in run(db, "SELECT * FROM own_posts ORDER BY scheduled_at DESC, created_at DESC")]


def get(db, run, post_id):
    row = run(db, "SELECT * FROM own_posts WHERE id=?", (post_id,)).fetchone()
    if not row:
        raise LookupError("Post not found.")
    return {**dict(row), "plan": json.loads(row["plan"]), "results": json.loads(row["results"])}


def check_revision(post, payload):
    if type(payload.get("revision")) is not int or payload["revision"] != post["revision"]:
        raise growth.Conflict("This post changed. Reload and try again.")


def create(db, run, payload):
    service = payload.get("service")
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    post_id, stamp = uuid.uuid4().hex, growth.stamp()
    run(db, "INSERT INTO own_posts(id, service, title, plan, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (post_id, service, "New post", json.dumps(blank_plan()), stamp, stamp))
    growth.event(db, run, service, None, None, "own_post_created", {"id": post_id})
    return get(db, run, post_id)


def save(db, run, post_id, payload):
    post = get(db, run, post_id)
    check_revision(post, payload)
    if post["state"] != "draft":
        raise ValueError("Undo the approval before editing this post.")
    title = growth.text(payload, "title", 200, True)
    link = growth.text(payload, "link", 500)
    if link and not re.fullmatch(r"https?://[^\s<>\"']+", link):
        raise ValueError("The link must start with https://")
    scheduled = ""
    if payload.get("date") or payload.get("time"):
        try:
            scheduled = datetime.fromisoformat(f"{payload.get('date')}T{payload.get('time')}").replace(tzinfo=growth.IST).astimezone(timezone.utc).isoformat(timespec="seconds")
        except (TypeError, ValueError):
            raise ValueError("Use a valid date and time.") from None
    plan, given = blank_plan(), payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
    for name, default in plan.items():
        p = given.get(name) if isinstance(given.get(name), dict) else {}
        default["on"] = p.get("on", default["on"]) is True
        default["image"] = p.get("image") if p.get("image") in SLOTS else default["image"]
        default["caption"] = growth.text(p, "caption", IG_CAPTION if name == "instagram" else 5000)
        if "comment" in default:
            default["comment"] = growth.text(p, "comment", 1000)
    changed = run(db, "UPDATE own_posts SET title=?, link=?, scheduled_at=?, plan=?, revision=revision+1, updated_at=? WHERE id=? AND revision=?",
                  (title, link, scheduled, json.dumps(plan), growth.stamp(), post_id, post["revision"]))
    if changed.rowcount != 1:
        raise growth.Conflict("This post changed. Reload and try again.")
    return get(db, run, post_id)


def add_image(db, run, post_id, slot, data):
    """Store one image exactly as uploaded (PNG or JPEG, up to 8 MB); its public token changes with every upload."""
    from PIL import Image
    post = get(db, run, post_id)
    if post["state"] != "draft":
        raise ValueError("Undo the approval before changing images.")
    if slot not in SLOTS:
        raise ValueError("Choose an image slot.")
    if not isinstance(data, (bytes, bytearray)) or not 0 < len(data) <= MAX_IMAGE:
        raise ValueError("Send a PNG or JPEG image up to 8 MB.")
    try:
        with Image.open(io.BytesIO(data)) as im:
            mime = {"PNG": "image/png", "JPEG": "image/jpeg"}.get(im.format)
            width, height = im.size
            im.verify()
    except Exception:
        mime = None
    if not mime:
        raise ValueError("Send a PNG or JPEG image up to 8 MB.")
    run(db, "DELETE FROM own_post_images WHERE post_id=? AND slot=?", (post_id, slot))
    run(db, "INSERT INTO own_post_images(post_id, slot, image, mime, width, height, token) VALUES (?,?,?,?,?,?,?)",
        (post_id, slot, base64.b64encode(data).decode("ascii"), mime, width, height, secrets.token_hex(24)))
    run(db, "UPDATE own_posts SET revision=revision+1, updated_at=? WHERE id=?", (growth.stamp(), post_id))
    return get(db, run, post_id)


def image(db, run, post_id, slot):
    row = run(db, "SELECT image, mime FROM own_post_images WHERE post_id=? AND slot=?", (post_id, slot)).fetchone()
    if not row:
        raise LookupError("Image not found.")
    return base64.b64decode(row["image"]), row["mime"]


def public_jpeg(db, run, token):
    """The JPEG Instagram fetches; only for an approved or published post."""
    from PIL import Image
    row = run(db, "SELECT i.image FROM own_post_images i JOIN own_posts p ON p.id=i.post_id WHERE i.token=? AND p.state IN ('approved','done')", (token,)).fetchone()
    if not row or not re.fullmatch(r"[0-9a-f]{48}", token):
        raise LookupError("Not found.")
    out = io.BytesIO()
    with Image.open(io.BytesIO(base64.b64decode(row["image"]))) as im:
        im.convert("RGB").save(out, "JPEG", quality=92)
    return out.getvalue()


def public_url():
    base = (os.environ.get("VOXEL1_PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    return base if base.startswith("https://") else ""


def problems(db, run, post):
    """Everything that would stop this post from publishing, per platform; empty when it is ready."""
    found = {}
    images = {r["slot"]: dict(r) for r in run(db, "SELECT slot, width, height FROM own_post_images WHERE post_id=?", (post["id"],))}
    on = [name for name, p in post["plan"].items() if p.get("on")]
    if not on:
        found["post"] = ["Turn on at least one platform."]
    if not post["scheduled_at"]:
        found.setdefault("post", []).append("Set the date and time to post.")
    for name in on:
        p, issues = post["plan"][name], []
        if not p["caption"].strip():
            issues.append("Add the caption.")
        picture = images.get(p["image"])
        if not picture:
            issues.append(f"Upload the {SLOTS[p['image']]} image.")
        elif name == "instagram" and not 0.8 <= picture["width"] / picture["height"] <= 1.91:
            issues.append("Instagram feed images must be between 4:5 portrait and 1.91:1 landscape; use the Portrait or Square image.")
        if name == "instagram" and len(re.findall(r"#\w", p["caption"])) > 30:
            issues.append("Instagram allows at most 30 hashtags.")
        if name == "instagram" and not public_url():
            issues.append("Instagram needs this site's public address (VOXEL1_PUBLIC_URL) to fetch the image.")
        if name == "facebook" and p.get("comment", "").strip() and "{link}" in p["comment"] and not post["link"]:
            issues.append("Add the link, or remove {link} from the first comment.")
        if issues:
            found[name] = issues
    return found


def comment_text(post):
    return post["plan"]["facebook"].get("comment", "").replace("{link}", post["link"]).strip()


def preview(db, run, post_id):
    """Test: exactly what each platform would receive and where, checked against the live accounts. Posts nothing."""
    post = get(db, run, post_id)
    images = {r["slot"]: dict(r) for r in run(db, "SELECT slot, width, height FROM own_post_images WHERE post_id=?", (post_id,))}
    accounts = {}
    try:
        accounts["facebook"] = "Facebook Page " + social_publish.check_connection()["page_name"]
    except (ValueError, RuntimeError) as exc:
        accounts["facebook"] = "Not connected: " + str(exc)
    try:
        import social_accounts
        accounts["instagram"] = "Instagram @" + social_accounts.check_instagram()["username"]
    except (ValueError, RuntimeError) as exc:
        accounts["instagram"] = "Not connected: " + str(exc)
    out = {"scheduled_at": post["scheduled_at"], "problems": problems(db, run, post), "platforms": {}}
    for name, p in post["plan"].items():
        if p.get("on"):
            picture = images.get(p["image"])
            out["platforms"][name] = {"account": accounts[name], "image": p["image"],
                                      "size": f"{picture['width']} × {picture['height']}" if picture else "",
                                      "caption": p["caption"], "comment": comment_text(post) if name == "facebook" else ""}
    return out


def approve(db, run, post_id, payload):
    post = get(db, run, post_id)
    check_revision(post, payload)
    if post["state"] != "draft":
        raise ValueError("This post is already approved.")
    found = problems(db, run, post)
    if found:
        raise ValueError(" ".join(i for issues in found.values() for i in issues))
    if datetime.fromisoformat(post["scheduled_at"]) <= datetime.now(timezone.utc):
        raise ValueError("Choose a time in the future, so approving never posts at once.")
    changed = run(db, "UPDATE own_posts SET state='approved', results='{}', revision=revision+1, updated_at=? WHERE id=? AND revision=?",
                  (growth.stamp(), post_id, post["revision"]))
    if changed.rowcount != 1:
        raise growth.Conflict("This post changed. Reload and try again.")
    growth.event(db, run, post["service"], None, None, "own_post_approved", {"id": post_id, "title": post["title"]})
    return get(db, run, post_id)


def unapprove(db, run, post_id, payload):
    post = get(db, run, post_id)
    check_revision(post, payload)
    if post["state"] != "approved" or any(r.get("state") in DONE for r in post["results"].values()):
        raise ValueError("Only an approved post that has not started publishing can be taken back.")
    run(db, "UPDATE own_posts SET state='draft', revision=revision+1, updated_at=? WHERE id=?", (growth.stamp(), post_id))
    return get(db, run, post_id)


def delete(db, run, post_id, payload):
    post = get(db, run, post_id)
    check_revision(post, payload)
    if post["state"] != "draft":
        raise ValueError("Undo the approval before deleting this post.")
    run(db, "DELETE FROM own_post_images WHERE post_id=?", (post_id,))
    run(db, "DELETE FROM own_posts WHERE id=?", (post_id,))
    return {"deleted": post_id}


def retry(db, run, post_id, platform, payload):
    """Allow one more attempt on a platform that failed; an unclear result needs the person to have checked first."""
    post = get(db, run, post_id)
    check_revision(post, payload)
    result = post["results"].get(platform, {})
    if result.get("state") not in ("failed", "uncertain") or (result["state"] == "uncertain" and payload.get("checked") is not True):
        raise ValueError("Only a failed attempt can be tried again; for an unclear one, check the account first and confirm.")
    results = {k: v for k, v in post["results"].items() if k != platform}
    run(db, "UPDATE own_posts SET results=?, state='approved', revision=revision+1, updated_at=? WHERE id=?", (json.dumps(results), growth.stamp(), post_id))
    return get(db, run, post_id)


def graph(method, path, fields=None, body=None, content_type=None, timeout=60):
    c = social_publish.config()
    url = f"https://graph.facebook.com/{c['version']}/{path}"
    if body is None:
        body = urllib.parse.urlencode({**(fields or {}), "access_token": c["token"]}).encode() if method == "POST" else None
        content_type = "application/x-www-form-urlencoded"
    headers = {"Content-Type": content_type} if body is not None else {"Authorization": "Bearer " + c["token"]}
    with urllib.request.urlopen(urllib.request.Request(url, data=body, method=method, headers=headers), timeout=timeout) as response:
        return json.load(response)


def publish_facebook(db_image, post):
    """The image and caption as one Page photo post, then the first comment. Returns the result to record."""
    c = social_publish.config()
    data, mime = db_image
    boundary = uuid.uuid4().hex
    fields = {"caption": post["plan"]["facebook"]["caption"], "published": "true", "access_token": c["token"]}
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    name = "post.jpg" if mime == "image/jpeg" else "post.png"
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="source"; filename="{name}"\r\nContent-Type: {mime}\r\n\r\n'.encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    created = graph("POST", f"{c['page']}/photos", body=body, content_type=f"multipart/form-data; boundary={boundary}")
    post_id = str(created.get("post_id") or created.get("id") or "")
    if not re.fullmatch(r"[0-9_]+", post_id):
        raise ValueError("Facebook did not return an ID")
    result = {"state": "sent", "url": "https://www.facebook.com/" + post_id, "at": growth.stamp()}
    comment = comment_text(post)
    if comment:
        try:
            graph("POST", f"{post_id}/comments", {"message": comment})
            result["comment"] = "added"
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            # The post itself is live; a missing comment is reported, not retried (it may need pages_manage_engagement).
            result["comment"] = "not added: " + safe(exc)
    return result


def publish_instagram(post, token):
    """Instagram fetches the image from our public address, then the container is published."""
    c = social_publish.config()
    account = os.environ.get("INSTAGRAM_ACCOUNT_ID", "").strip() or str((graph("GET", f"{c['page']}?fields=instagram_business_account").get("instagram_business_account") or {}).get("id", ""))
    if not account.isdigit():
        raise RuntimeError("No Instagram professional account is linked to the Facebook Page.")
    container = str(graph("POST", f"{account}/media", {"image_url": f"{public_url()}/media/own/{token}.jpg", "caption": post["plan"]["instagram"]["caption"]}).get("id", ""))
    for _ in range(20):
        status = graph("GET", f"{container}?fields=status_code").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram could not process the image.")
        time.sleep(3)
    media = str(graph("POST", f"{account}/media_publish", {"creation_id": container}).get("id", ""))
    if not media.isdigit():
        raise ValueError("Instagram did not return an ID")
    try:
        url = graph("GET", f"{media}?fields=permalink").get("permalink", "")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        url = ""
    return {"state": "sent", "url": url, "at": growth.stamp()}


def safe(exc):
    return social_publish.safe_error(exc).replace("Facebook", "Meta") if isinstance(exc, urllib.error.HTTPError) else (str(exc)[:300] if isinstance(exc, (ValueError, RuntimeError)) else "no clear answer")


def record(api, post_id, platform, result):
    with closing(api.connect()) as db, db:
        post = get(db, api.run, post_id)
        results = {**post["results"], platform: result}
        finished = all(results.get(n, {}).get("state") in ("sent", "failed", "uncertain") for n, p in post["plan"].items() if p.get("on"))
        api.run(db, "UPDATE own_posts SET results=?, state=?, revision=revision+1, updated_at=? WHERE id=?",
                (json.dumps(results), "done" if finished else post["state"], growth.stamp(), post_id))
        growth.event(db, api.run, post["service"], None, None, f"own_post_{platform}_{result['state']}", {"id": post_id, "title": post["title"], **{k: v for k, v in result.items() if k != "state"}})


def publish_due(api, released):
    """Publish approved posts whose time has come, for offerings with Auto-publish on. One attempt per platform."""
    now = datetime.now(timezone.utc)
    with closing(api.connect()) as db:
        due = [get(db, api.run, r["id"]) for r in api.run(db, "SELECT id FROM own_posts WHERE state='approved' AND scheduled_at<>''")]
    for post in due:
        if post["service"] not in released or datetime.fromisoformat(post["scheduled_at"]) > now:
            continue
        for platform, p in post["plan"].items():
            if not p.get("on") or post["results"].get(platform, {}).get("state"):
                continue
            with closing(api.connect()) as db, db:
                # Claim the platform first, so a second worker or a restart never posts twice.
                current = get(db, api.run, post["id"])
                if current["state"] != "approved" or current["results"].get(platform, {}).get("state"):
                    continue
                claimed = api.run(db, "UPDATE own_posts SET results=?, revision=revision+1 WHERE id=? AND revision=?",
                                  (json.dumps({**current["results"], platform: {"state": "sending"}}), post["id"], current["revision"]))
                if claimed.rowcount != 1:
                    continue
                picture = image(db, api.run, post["id"], p["image"])
                token = api.run(db, "SELECT token FROM own_post_images WHERE post_id=? AND slot=?", (post["id"], p["image"])).fetchone()["token"]
            try:
                result = publish_facebook(picture, current) if platform == "facebook" else publish_instagram(current, token)
            except urllib.error.HTTPError as exc:
                result = {"state": "failed", "error": safe(exc), "at": growth.stamp()}
            except (ValueError, RuntimeError) as exc:
                result = {"state": "failed", "error": str(exc)[:300], "at": growth.stamp()}
            except (urllib.error.URLError, TimeoutError, OSError):
                result = {"state": "uncertain", "error": f"No clear answer from {PLATFORMS[platform]}. Check the account before trying again.", "at": growth.stamp()}
            record(api, post["id"], platform, result)

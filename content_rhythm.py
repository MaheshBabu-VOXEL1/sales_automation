"""AI daily content, two approvals, custom graphics and opt-in scheduled delivery."""
import json
import base64
import io
import logging
import os
import re
from contextlib import closing
from datetime import date, datetime, timezone, timedelta

import draft_outputs
import growth
import provider_search
import social_publish
import content_images
import own_posts

DEFAULT_RHYTHM = {"ideas": "09:00", "graphics": "10:00", "publish": "16:00", "results": "17:00"}


def automation_enabled():
    return os.environ.get("VOXEL1_CONTENT_AUTOMATION") == "1"


def ai_posts():
    """Gemini-made posts and images (sir: replaced by our own images, see own_posts); on only with VOXEL1_AI_POSTS=1."""
    return os.environ.get("VOXEL1_AI_POSTS") == "1"


def save_rhythm(db, run, service, payload):
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    current = run(db, "SELECT revision FROM content_rhythm_config WHERE service=?", (service,)).fetchone()
    if type(payload.get("revision")) is not int or payload["revision"] != current["revision"]:
        raise growth.Conflict("The rhythm changed. Reload before saving.")
    config = {}
    for key in DEFAULT_RHYTHM:
        value = payload.get(key)
        if not isinstance(value, str) or datetime.strptime(value, "%H:%M").strftime("%H:%M") != value:
            raise ValueError("Use a valid HH:MM time for every activity.")
        config[key] = value
    if list(config.values()) != sorted(set(config.values())):
        raise ValueError("Use distinct times in order: ideas, graphics, publishing, results.")
    config["graphic_style"] = payload.get("graphic_style", "Architectural diagram")
    config["image_quality"] = payload.get("image_quality", "1K")
    config["graphic_direction"] = growth.text(payload, "graphic_direction", 1000)
    if config["graphic_style"] not in ("Architectural diagram", "Editorial illustration", "Photorealistic concept") or config["image_quality"] not in ("1K", "2K"):
        raise ValueError("Choose a supported graphic style and resolution.")
    updated = run(db, "UPDATE content_rhythm_config SET config=?, revision=revision+1 WHERE service=? AND revision=?", (json.dumps(config), service, current["revision"]))
    if updated.rowcount != 1:
        raise growth.Conflict("The rhythm changed. Reload before saving.")
    growth.event(db, run, service, None, None, "content_rhythm_edited", config)
    return {"service": service, "revision": current["revision"] + 1, **config}


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS content_rhythm_config (
        service TEXT PRIMARY KEY, config TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1)""")
    for service in growth.SERVICES:
        run(db, "INSERT INTO content_rhythm_config(service,config) VALUES (?,?) ON CONFLICT(service) DO NOTHING", (service, json.dumps(DEFAULT_RHYTHM)))
    run(db, """CREATE TABLE IF NOT EXISTS content_rhythm_days (
        service TEXT NOT NULL, day TEXT NOT NULL, state TEXT NOT NULL,
        error TEXT NOT NULL DEFAULT '', PRIMARY KEY(service, day))""")
    run(db, """CREATE TABLE IF NOT EXISTS content_rhythm_posts (
        item_id BIGINT PRIMARY KEY, idea_approved INTEGER NOT NULL DEFAULT 0,
        preparation TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '')""")
    columns = [c[0] for c in run(db, "SELECT * FROM content_rhythm_posts LIMIT 0").description]
    if "approved_png" not in columns:
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN approved_png TEXT NOT NULL DEFAULT ''")
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN approved_revision INTEGER NOT NULL DEFAULT 0")
    if "image_data" not in columns:
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN image_data TEXT NOT NULL DEFAULT ''")
    if "started_at" not in columns:
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN started_at TEXT NOT NULL DEFAULT ''")
    if "format" not in columns:
        # single = one graphic; carousel = a cover plus one slide per key point (published as one multi-photo post).
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN format TEXT NOT NULL DEFAULT 'single'")
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN approved_slides TEXT NOT NULL DEFAULT ''")
    if "samples" not in columns:
        # Sample screenshots sent with a change note: a JSON list of base64 JPEGs, used as a style example.
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN samples TEXT NOT NULL DEFAULT ''")
    if "edit_image" not in columns:
        # A change note on a made post edits its graphic (sir): the image it had and the latest note, until it is remade.
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN edit_image TEXT NOT NULL DEFAULT ''")
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN edit_note TEXT NOT NULL DEFAULT ''")
    if "slide_images" not in columns:
        # Carousel slides 2 onwards as AI images made from the cover (sir: the same background on every slide); a JSON list.
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN slide_images TEXT NOT NULL DEFAULT ''")
    if "rule_warning" not in columns:
        # The Instructions-box rules a finished post still missed after one fix, shown on the post before approval.
        run(db, "ALTER TABLE content_rhythm_posts ADD COLUMN rule_warning TEXT NOT NULL DEFAULT ''")
    run(db, """CREATE TABLE IF NOT EXISTS content_style_samples (
        id TEXT PRIMARY KEY, service TEXT NOT NULL, image TEXT NOT NULL, created_at TEXT NOT NULL)""")
    day_columns = [c[0] for c in run(db, "SELECT * FROM content_rhythm_days LIMIT 0").description]
    if "started_at" not in day_columns:
        run(db, "ALTER TABLE content_rhythm_days ADD COLUMN started_at TEXT NOT NULL DEFAULT ''")
    recover_interrupted(db, run)


def _sample_ids(db, run):
    ids = {}
    for r in run(db, "SELECT id, service FROM content_style_samples ORDER BY created_at DESC, id"):
        ids.setdefault(r["service"], []).append(r["id"])
    return ids


def recover_interrupted(db, run):
    # Do not invalidate an active request owned by another server during startup.
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(timespec="seconds")
    run(db, "UPDATE content_rhythm_days SET state='failed',error='Preparation was interrupted. Retry today’s rhythm.' WHERE state='generating' AND (started_at='' OR started_at<?)", (cutoff,))
    run(db, "UPDATE content_rhythm_posts SET preparation='failed',error='Preparation was interrupted. Tap Changes and send to make it again.' WHERE preparation='generating' AND (started_at='' OR started_at<?)", (cutoff,))


def snapshot(db, run):
    posts, config, days = growth.fetch_many(db, run, [
        ("SELECT item_id,idea_approved,preparation,error,approved_revision,format,CASE WHEN image_data<>'' THEN 1 ELSE 0 END AS custom_graphic,CASE WHEN slide_images<>'' THEN 1 ELSE 0 END AS custom_slides,rule_warning,CASE WHEN samples<>'' THEN 1 ELSE 0 END AS has_samples FROM content_rhythm_posts",),
        ("SELECT * FROM content_rhythm_config",), ("SELECT * FROM content_rhythm_days ORDER BY day DESC LIMIT 60",)])
    return {"posts": [dict(r) for r in posts],
            "config": [{"service": r["service"], "revision": r["revision"], **json.loads(r["config"])} for r in config],
            "days": [dict(r) for r in days],
            "style_samples": {r["service"]: r["n"] for r in run(db, "SELECT service, COUNT(*) AS n FROM content_style_samples GROUP BY service")},
            "style_sample_ids": _sample_ids(db, run),
            "agents": {r["service"]: agent_of(json.loads(r["config"])) or AGENT_DEFAULTS for r in config},
            "agents_saved": [r["service"] for r in config if agent_of(json.loads(r["config"]))],
            "delivery_enabled": automation_enabled() and social_publish.status()["configured"],
            "automation_enabled": automation_enabled(), "ai_images": content_images.configured(), "ai_posts": ai_posts()}


def slide_count(db, run, item_id):
    """Images in the approved post: 1, or for a carousel the cover plus one slide per key point."""
    meta = run(db, "SELECT p.format, w.graphic, i.title, i.body FROM content_rhythm_posts p JOIN growth_items i ON i.id=p.item_id LEFT JOIN content_workflow w ON w.item_id=p.item_id WHERE p.item_id=?", (item_id,)).fetchone()
    if not meta or meta["format"] != "carousel":
        return 1
    return 1 + len(draft_outputs.carousel_points(json.loads(meta["graphic"]) if meta["graphic"] else {}, meta["body"]))


def adopt(db, run, item_id):
    """Bring a content post made before the rhythm into it, so the review feed can approve, revise and publish it.

    A post with a caption counts as an approved idea with its post ready; one without waits for idea approval.
    A post whose date has passed moves to the next publishing slot, so approving it never posts at once."""
    item = run(db, "SELECT * FROM growth_items WHERE id=? AND kind='content'", (item_id,)).fetchone()
    if not item or run(db, "SELECT item_id FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone():
        return
    caption = bool(item["body"].strip())
    run(db, "INSERT INTO content_rhythm_posts(item_id, idea_approved, preparation) VALUES (?, ?, ?)", (item_id, int(caption), "ready" if caption else ""))
    run(db, "INSERT INTO content_workflow (item_id) VALUES (?) ON CONFLICT(item_id) DO NOTHING", (item_id,))
    publish = json.loads(run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (item["service"],)).fetchone()["config"])["publish"]
    now = datetime.now(growth.IST)
    try:
        planned = datetime.fromisoformat(f"{item['due']}T{item['due_time'] or publish}").replace(tzinfo=growth.IST)
    except ValueError:
        planned = None
    if planned is None or planned <= now:
        day = now.date() if now.strftime("%H:%M") < publish else now.date() + timedelta(days=1)
        run(db, "UPDATE growth_items SET due=?, due_time=? WHERE id=?", (day.isoformat(), publish, item_id))


def unapprove(db, run, item_id, payload):
    """Take an approved post off the schedule; its caption and graphic stay ready to approve again."""
    item = run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone()
    meta = run(db, "SELECT publish_state FROM content_workflow WHERE item_id=?", (item_id,)).fetchone()
    if not item or not run(db, "SELECT item_id FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone():
        raise ValueError("Content rhythm post not found.")
    if type(payload.get("revision")) is not int or payload["revision"] != item["revision"]:
        raise growth.Conflict("This post changed. Reload and try again.")
    if item["state"] != "approved" or (meta and meta["publish_state"] in ("sending", "uncertain", "sent")):
        raise ValueError("Only an approved post that has not started publishing can be taken back.")
    changed = run(db, "UPDATE growth_items SET state='pending', revision=revision+1, updated_at=? WHERE id=? AND revision=?", (growth.stamp(), item_id, item["revision"]))
    if changed.rowcount != 1:
        raise growth.Conflict("This post changed. Reload and try again.")
    run(db, "UPDATE content_workflow SET reviewed=0, scheduled_at='', publish_state='', publish_error='' WHERE item_id=?", (item_id,))
    run(db, "UPDATE content_rhythm_posts SET approved_png='', approved_slides='', approved_revision=0 WHERE item_id=?", (item_id,))
    growth.event(db, run, item["service"], item_id, None, "content_unapproved", {"title": item["title"]})
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


def approve_final(db, run, item_id, revision, pngs):
    """Save exactly the images the person reviewed: one graphic, or every carousel slide in order."""
    adopt(db, run, item_id)
    pngs = [pngs] if isinstance(pngs, (bytes, bytearray)) else list(pngs)
    for png in pngs:
        social_publish.check_png(png)
    if len(pngs) != slide_count(db, run, item_id):
        raise ValueError("Send every slide of this post, in order, then approve again.")
    image = run(db, "SELECT image_data, slide_images FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
    if image and image["image_data"]:
        # For a custom image, the server-owned original is the approved artifact.
        pngs[0] = base64.b64decode(image["image_data"])
    if image and image["slide_images"] and len(json.loads(image["slide_images"])) == len(pngs) - 1:
        pngs[1:] = [base64.b64decode(s) for s in json.loads(image["slide_images"])]
    approved = growth.content_action(db, run, item_id, {"action": "approve-final", "revision": revision})
    encode = lambda png: base64.b64encode(png).decode("ascii")
    run(db, "UPDATE content_rhythm_posts SET approved_png=?,approved_slides=?,approved_revision=? WHERE item_id=?",
        (encode(pngs[0]), json.dumps([encode(p) for p in pngs[1:]]) if len(pngs) > 1 else "", approved["revision"], item_id))
    return approved


def request_changes(db, run, item_id, payload):
    """One note instead of an editing form.

    The note is added to the brief as a recommended edit. Idea not yet approved: it waits for approval again.
    Prepared or scheduled post: the caption and graphic are cleared and remade by the worker with it, and the
    post comes back for final approval (a scheduled post is unscheduled)."""
    note = growth.text(payload, "note", 2000, True)
    item = run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone()
    meta = run(db, "SELECT idea_approved FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
    if not item or not meta:
        raise ValueError("Content rhythm post not found.")
    if type(payload.get("revision")) is not int or payload["revision"] != item["revision"]:
        raise growth.Conflict("This post changed. Reload and try again.")
    if item["state"] not in ("pending", "approved") or growth.is_paused(db, run, item["service"]):
        raise ValueError("Only a waiting or scheduled post in an active workspace can be changed.")
    changed = run(db, "UPDATE growth_items SET state='pending', body=CASE WHEN ?=1 THEN body ELSE '' END, revision=revision+1, updated_at=? WHERE id=? AND revision=?",
                  (0 if meta["idea_approved"] else 1, growth.stamp(), item_id, item["revision"]))  # "?=1": Postgres needs a true/false test here
    if changed.rowcount != 1:
        raise growth.Conflict("This post changed. Reload and try again.")
    brief = run(db, "SELECT brief FROM content_workflow WHERE item_id=?", (item_id,)).fetchone()
    run(db, "UPDATE content_workflow SET brief=?, reviewed=0, scheduled_at='', publish_state='', publish_error='' WHERE item_id=?",
        (((brief["brief"] if brief else "") + "\n\nChange requested: " + note).strip()[:3000], item_id))
    if meta["idea_approved"]:
        # Keep the made image so the remake edits it; a post whose remake failed keeps the earlier image and adds this note.
        run(db, """UPDATE content_rhythm_posts SET edit_image=CASE WHEN image_data<>'' THEN image_data ELSE edit_image END,
            edit_note=CASE WHEN image_data<>'' OR edit_note='' THEN ? ELSE edit_note || ' ' || ? END,
            preparation='', error='', image_data='', slide_images='', rule_warning='', approved_png='', approved_slides='', approved_revision=0 WHERE item_id=?""", (note, note, item_id))
    growth.event(db, run, item["service"], item_id, None, "content_change_requested", {"note": note[:300], "stage": "post" if meta["idea_approved"] else "idea"})
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


def set_format(db, run, item_id, payload):
    """Switch a post between a single graphic and a carousel, with an optional change note.

    Idea not yet approved: only the format changes (and the note is added to the idea).
    Prepared or scheduled post: it is remade in the new format, like a change note, and comes back for approval."""
    if payload.get("format") not in ("single", "carousel"):
        raise ValueError("Choose single image or carousel.")
    note = growth.text(payload, "note", 2000)
    item = run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone()
    meta = run(db, "SELECT idea_approved, format FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
    if not item or not meta:
        raise ValueError("Content rhythm post not found.")
    if type(payload.get("revision")) is not int or payload["revision"] != item["revision"]:
        raise growth.Conflict("This post changed. Reload and review it again.")
    if item["state"] not in ("pending", "approved") or growth.is_paused(db, run, item["service"]):
        raise ValueError("Only a waiting or scheduled post in an active workspace can change format.")
    if meta["format"] == payload["format"]:
        raise ValueError("This post already has that format.")
    if meta["idea_approved"]:
        kind = "a carousel (cover plus three slides)" if payload["format"] == "carousel" else "a single image"
        item = request_changes(db, run, item_id, {"revision": item["revision"], "note": f"Make this post {kind}. {note}".strip()})
    else:
        changed = run(db, "UPDATE growth_items SET revision=revision+1, updated_at=? WHERE id=? AND revision=?", (growth.stamp(), item_id, item["revision"]))
        if changed.rowcount != 1:
            raise growth.Conflict("This post changed. Reload before changing the format.")
        if note:
            item = request_changes(db, run, item_id, {"revision": item["revision"] + 1, "note": note})
    run(db, "UPDATE content_rhythm_posts SET format=? WHERE item_id=?", (payload["format"], item_id))
    growth.event(db, run, item["service"], item_id, None, "content_format_set", {"format": payload["format"]})
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


MAX_SAMPLES = 3        # sample screenshots per change note
MAX_STYLE_SAMPLES = 6  # kept per offering for future posts
SAMPLE_GUIDE = ("The attached images are sample social posts the team likes. Follow their style: layout, colours, "
                "typography, mood, tone and length. Create original work; never copy their text, names, logos, people or claims.")


def sample_jpeg(data):
    """A screenshot as a base64 JPEG of at most 1024 px, or ValueError for anything that is not a picture."""
    from PIL import Image, ImageOps
    if not 0 < len(data) <= 4 * 1024 * 1024:
        raise ValueError("Each sample must be an image up to 4 MB.")
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in ("PNG", "JPEG", "WEBP") or source.width * source.height > 40_000_000:
                raise ValueError
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
    except Exception:
        raise ValueError("A sample could not be read. Attach PNG, JPEG or WebP screenshots.") from None
    image.thumbnail((1024, 1024))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85, optimize=True)
    return base64.b64encode(out.getvalue()).decode("ascii")


def save_samples(db, run, item_id, images, keep=False):
    """Attach sample screenshots to a post, replacing earlier ones; keep=True also saves them for the offering's future posts."""
    adopt(db, run, item_id)  # a post made before the rhythm gets its record first, as a change note does
    item = run(db, "SELECT service, state FROM growth_items WHERE id=?", (item_id,)).fetchone()
    if not item or not run(db, "SELECT item_id FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone():
        raise ValueError("Content rhythm post not found.")
    if item["state"] not in ("pending", "approved") or growth.is_paused(db, run, item["service"]):
        raise ValueError("Only a waiting or scheduled post in an active workspace can take samples.")
    if not 1 <= len(images) <= MAX_SAMPLES:
        raise ValueError(f"Attach one to {MAX_SAMPLES} sample screenshots.")
    jpegs = [sample_jpeg(data) for data in images]
    run(db, "UPDATE content_rhythm_posts SET samples=? WHERE item_id=?", (json.dumps(jpegs), item_id))
    if keep:
        import uuid
        for jpeg in jpegs:
            run(db, "INSERT INTO content_style_samples(id, service, image, created_at) VALUES (?, ?, ?, ?)",
                (uuid.uuid4().hex, item["service"], jpeg, growth.stamp()))
        old = [r["id"] for r in run(db, "SELECT id FROM content_style_samples WHERE service=? ORDER BY created_at DESC, id", (item["service"],))][MAX_STYLE_SAMPLES:]
        for sample_id in old:
            run(db, "DELETE FROM content_style_samples WHERE id=?", (sample_id,))
    growth.event(db, run, item["service"], item_id, None, "content_samples_attached", {"count": len(jpegs), "kept": bool(keep)})
    return {"samples": len(jpegs), "kept": bool(keep)}


def clear_style_samples(db, run, service):
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    run(db, "DELETE FROM content_style_samples WHERE service=?", (service,))
    growth.event(db, run, service, None, None, "content_style_samples_cleared", {})
    return {"service": service, "style_samples": 0}


def samples_for(db, run, item_id, service):
    """This post's samples first, then the offering's saved style samples; four at most."""
    row = run(db, "SELECT samples FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
    own = json.loads(row["samples"]) if row and row["samples"] else []
    saved = [r["image"] for r in run(db, "SELECT image FROM content_style_samples WHERE service=? ORDER BY created_at DESC, id", (service,))]
    return (own + [x for x in saved if x not in own])[:4]


# Sir's Agent settings, one set per offering. Saved under "agent" in the offering's rhythm config;
# an offering without them keeps the original rhythm (every day, one to six posts).
AGENT_DEFAULTS = {
    "active": True, "auto_publish": False,
    "goal": "Leads", "monthly_target": 0, "send_to": "", "cta": "Book a scoping call",
    "audience": [{"name": n, "on": on} for n, on in (("Developers", True), ("Contractors", True), ("PMCs", True), ("Architects", False), ("MEP consultants", False))],
    "regions": [{"name": "India", "on": True}, {"name": "GCC", "on": True}],
    "days": [0, 2, 4], "post_time": "16:00", "weeks_ahead": 2,
    "mix": {"educational": 50, "capability": 30, "cta": 20},
    "formats": ["single", "carousel"], "image_size": "4:5",
    "tone": "Simple, professional, never aggressive",
    "never_mention": "Pricing, discounts, client names without approval",
    "instructions": "",  # sir's standing rules in his own words, for every caption and image
    "max_hashtags": 3,
}


def agent_of(rhythm):
    """The offering's saved agent settings over the defaults, or None when none were saved."""
    saved = rhythm.get("agent")
    return {**AGENT_DEFAULTS, **saved} if isinstance(saved, dict) else None


def agent_owns_content(api, service):
    """True once the offering has saved Agent settings: its posts then come only from them, not the older daily drafts."""
    with closing(api.connect()) as db:
        row = api.run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (service,)).fetchone()
    return bool(row and agent_of(json.loads(row["config"])))


def _chips(value, label):
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError(f"Choose up to 20 {label}.")
    chips, seen = [], set()
    for chip in value:
        name = chip.get("name", "").strip() if isinstance(chip, dict) and isinstance(chip.get("name"), str) else ""
        if not name or len(name) > 40 or type(chip.get("on")) is not bool or name.lower() in seen:
            raise ValueError(f"Each of the {label} needs a short, distinct name.")
        seen.add(name.lower())
        chips.append({"name": name, "on": chip["on"]})
    return chips


def save_agent(db, run, service, payload):
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    current = run(db, "SELECT config, revision FROM content_rhythm_config WHERE service=?", (service,)).fetchone()
    if type(payload.get("revision")) is not int or payload["revision"] != current["revision"]:
        raise growth.Conflict("The settings changed. Reload before saving.")
    a = payload.get("agent")
    if not isinstance(a, dict):
        raise ValueError("Send the agent settings.")
    if type(a.get("active")) is not bool or type(a.get("auto_publish")) is not bool:
        raise ValueError("Agent active and auto-publish must be on or off.")
    if a.get("goal") not in ("Leads", "Awareness", "Enquiries"):
        raise ValueError("Choose Leads, Awareness or Enquiries as the goal.")
    if type(a.get("monthly_target")) is not int or not 0 <= a["monthly_target"] <= 100000:
        raise ValueError("Enter a monthly target between 0 and 100000.")
    days = a.get("days")
    if not isinstance(days, list) or not days or any(type(d) is not int or not 0 <= d <= 6 for d in days) or len(set(days)) != len(days):
        raise ValueError("Choose at least one posting day.")
    time = a.get("post_time")
    try:
        if not isinstance(time, str) or datetime.strptime(time, "%H:%M").strftime("%H:%M") != time:
            raise ValueError
    except ValueError:
        raise ValueError("Use a valid HH:MM post time.") from None
    if a.get("weeks_ahead") not in (1, 2, 3, 4):
        raise ValueError("Plan drafts one to four weeks ahead.")
    mix = a.get("mix")
    if not isinstance(mix, dict) or sorted(mix) != ["capability", "cta", "educational"] or any(type(v) is not int or v < 0 for v in mix.values()) or sum(mix.values()) != 100:
        raise ValueError("The content mix must add up to 100%.")
    formats = a.get("formats")
    if not isinstance(formats, list) or not formats or any(f not in ("single", "carousel") for f in formats) or len(set(formats)) != len(formats):
        raise ValueError("Choose at least one format.")
    if a.get("image_size", "4:5") not in content_images.SIZES:
        raise ValueError("Choose an image size.")
    if type(a.get("max_hashtags")) is not int or not 0 <= a["max_hashtags"] <= 10:
        raise ValueError("Use between 0 and 10 hashtags.")
    agent = {"active": a["active"], "auto_publish": a["auto_publish"], "goal": a["goal"], "monthly_target": a["monthly_target"],
             "send_to": growth.text(a, "send_to", 200), "cta": growth.text(a, "cta", 120),
             "audience": _chips(a.get("audience"), "audiences"), "regions": _chips(a.get("regions"), "regions"),
             "days": sorted(days), "post_time": time, "weeks_ahead": a["weeks_ahead"], "mix": mix, "formats": formats, "image_size": a.get("image_size", "4:5"),
             "tone": growth.text(a, "tone", 200), "never_mention": growth.text(a, "never_mention", 500), "max_hashtags": a["max_hashtags"],
             "instructions": growth.text(a, "instructions", 1000)}
    config = {**json.loads(current["config"]), "agent": agent, "publish": time}
    updated = run(db, "UPDATE content_rhythm_config SET config=?, revision=revision+1 WHERE service=? AND revision=?", (json.dumps(config), service, current["revision"]))
    if updated.rowcount != 1:
        raise growth.Conflict("The settings changed. Reload before saving.")
    growth.event(db, run, service, None, None, "content_agent_saved", {k: agent[k] for k in ("active", "auto_publish", "goal", "days", "weeks_ahead")})
    return {"service": service, "revision": current["revision"] + 1, "agent": agent}


def agent_facts(agent):
    """What Gemini is told about the offering's goal, audience and voice."""
    return {"goal": agent["goal"], "call_to_action": agent["cta"],
            "audience": [c["name"] for c in agent["audience"] if c["on"]], "regions": [c["name"] for c in agent["regions"] if c["on"]],
            "content_mix_percent": agent["mix"], "tone": agent["tone"], "never_mention": agent["never_mention"],
            **({"standing_instructions": agent["instructions"]} if agent.get("instructions") else {})}


def plan_days(rhythm, today=None):
    """The days to keep proposed: every day of the coming week, or the agent's posting days over its weeks ahead."""
    agent = agent_of(rhythm)
    if not agent:
        return week(today)
    span = week(today, agent["weeks_ahead"] * 7)
    return [d for d in span if date.fromisoformat(d).weekday() in agent["days"]]


def add_style_samples(db, run, service, images):
    """Quality samples added from Agent settings, without a post; the newest six are kept."""
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    if not 1 <= len(images) <= MAX_SAMPLES:
        raise ValueError(f"Add one to {MAX_SAMPLES} screenshots at a time.")
    import uuid
    for jpeg in [sample_jpeg(data) for data in images]:
        run(db, "INSERT INTO content_style_samples(id, service, image, created_at) VALUES (?, ?, ?, ?)", (uuid.uuid4().hex, service, jpeg, growth.stamp()))
    old = [r["id"] for r in run(db, "SELECT id FROM content_style_samples WHERE service=? ORDER BY created_at DESC, id", (service,))][MAX_STYLE_SAMPLES:]
    for sample_id in old:
        run(db, "DELETE FROM content_style_samples WHERE id=?", (sample_id,))
    growth.event(db, run, service, None, None, "content_style_samples_added", {"count": len(images)})
    return {"service": service}


def remove_style_sample(db, run, service, sample_id):
    if not run(db, "DELETE FROM content_style_samples WHERE service=? AND id=?", (service, sample_id)).rowcount:
        raise ValueError("That sample was already removed.")
    growth.event(db, run, service, None, None, "content_style_sample_removed", {})
    return {"service": service}


WEEK_DAYS = 7


def week(today=None, span=WEEK_DAYS):
    """Today and the next six days (IST), the span people approve in one sitting; span widens it."""
    start = today or datetime.now(growth.IST).date()
    return [(start + timedelta(days=n)).isoformat() for n in range(span)]


def propose_week(api, service, retry=False):
    """Propose every day of the coming week that has no post yet; one budgeted AI request per day."""
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    with closing(api.connect()) as db:
        days = plan_days(json.loads(api.run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (service,)).fetchone()["config"]))
    if retry:
        with closing(api.connect()) as db, db:
            for day in days:
                api.run(db, "DELETE FROM content_rhythm_days WHERE service=? AND day=? AND state='failed'", (service, day))
                # Make new posts (sir): a day whose posts were all rejected gets a new one.
                api.run(db, """DELETE FROM content_rhythm_days WHERE service=? AND day=? AND state='ready' AND NOT EXISTS (
                    SELECT 1 FROM growth_items i JOIN content_rhythm_posts p ON p.item_id=i.id
                    WHERE i.service=? AND i.kind='content' AND i.due=? AND i.state<>'rejected')""", (service, day, service, day))
    created, failed = 0, []
    for day in days:
        with closing(api.connect()) as db:
            if api.run(db, "SELECT day FROM content_rhythm_days WHERE service=? AND day=?", (service, day)).fetchone():
                continue
        try:
            created += proposals(api, service, day)["created"]
        except Exception as exc:  # each day records its own failure; keep preparing the rest
            failed.append({"day": day, "error": str(exc)[:200]})
    return {"created": created, "failed": failed}


def proposals(api, service, day=None):
    if service not in growth.SERVICES:
        raise ValueError("Choose an offering.")
    day = day or datetime.now(growth.IST).date().isoformat()
    with closing(api.connect()) as db:
        span = plan_days(json.loads(api.run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (service,)).fetchone()["config"]))
    if day not in span and day not in week():
        raise ValueError("Ideas can be prepared only for the days this offering plans ahead.")
    with closing(api.connect()) as db, db:
        if growth.is_paused(db, api.run, service):
            raise ValueError("Resume this workspace before generating content.")
        # Claim before the paid request: simultaneous clicks cannot spend twice.
        claim = api.run(db, "INSERT INTO content_rhythm_days(service, day, state, started_at) VALUES (?, ?, 'generating', ?) ON CONFLICT(service, day) DO NOTHING RETURNING day", (service, day, growth.stamp())).fetchone()
        if not claim:
            raise ValueError("This day's ideas already exist or are being prepared. Retry a failed day explicitly.")
        campaign = api.run(db, "SELECT config FROM agent_campaigns WHERE service=?", (service,)).fetchone()
        config = json.loads(campaign["config"]) if campaign else {}
        strategy = (api.run(db, "SELECT strategy FROM growth_settings WHERE service=?", (service,)).fetchone() or {"strategy": ""})["strategy"]
        topics = [r["title"] for r in api.run(db, "SELECT title FROM growth_items WHERE service=? AND kind='content' ORDER BY id DESC LIMIT 12", (service,))]
        rhythm = json.loads(api.run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (service,)).fetchone()["config"])
    agent = agent_of(rhythm)
    facts = {"day": day, "timezone": "Asia/Kolkata", "strategy": strategy,
             "objective": config.get("objective", ""), "content_targets": config.get("content_targets", {}),
             "recent_topics": topics, "daily_rhythm_IST": {k: v for k, v in rhythm.items() if k != "agent"}}
    guidance = ("Suggest a useful daily content rhythm; select topics, channels and publication times. Use the saved publishing time as the preferred slot. "
                "For each post also choose a format: \"carousel\" (a cover plus three slides, one point each) for steps, lists or comparisons, otherwise \"single\".")
    try:
        import play_engine
        with closing(api.connect()) as pdb:
            facts["plays"] = play_engine.content_plays(pdb, api.run, service)
        guidance += (" Each post serves one of the plays in facts.plays: pick the play whose turn it is this week (each live play gets one post "
                     "a week where the rhythm allows), use one of its topics, and make the offer and wording match that play's offer.")
    except Exception:
        pass  # plays unavailable: the rhythm still works
    if agent:
        facts["agent_settings"] = agent_facts(agent)
        guidance += (f" Propose exactly one post for this day, published at {agent['post_time']}. Follow agent_settings: write for its audience and regions, "
                     "serve its goal and call to action, keep its tone, never mention what it forbids, follow its standing_instructions, and pick the post's type so the week follows its content mix. "
                     "If standing_instructions say when to use a carousel or a single image, that decides the format.")
        if agent["formats"] != ["single", "carousel"] and len(agent["formats"]) == 1:
            guidance += f" Every post's format must be \"{agent['formats'][0]}\"."
    try:
        api.reserve_ai_draft(operation="content_rhythm")
        try:
            import playbook
            with closing(api.connect()) as rdb:
                guidance += "\n" + playbook.writer_rules(rdb, api.run, "Post writer")
        except Exception:
            pass  # rules unavailable: the agent settings still apply
        result = draft_outputs.generate("content_rhythm", service, facts, guidance)
        rows = json.loads(result["body"])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 6:
            raise ValueError("AI must propose between one and six posts.")
        targets = {k:v for k,v in config.get("content_targets",{}).items() if v > 0}
        if targets:
            # Keep the posts that fit the saved channel targets, in Gemini's order; drop the extras.
            used, kept = {}, []
            for row in rows:
                channel = row.get("channel") if isinstance(row,dict) else None
                used[channel] = used.get(channel,0) + 1
                if channel in targets and used[channel] <= targets[channel]:
                    kept.append(row)
            if not kept:
                raise ValueError("AI proposals did not match the saved channel targets; no proposals were saved.")
            rows = kept
        if agent:  # one post per posting day, at the agent's time, in an allowed format
            rows = [{**row, "time": agent["post_time"], "format": row.get("format") if row.get("format") in agent["formats"] else agent["formats"][0]}
                    for row in rows if isinstance(row, dict)][:1]
        with closing(api.connect()) as db, db:
            if growth.is_paused(db, api.run, service):
                raise ValueError("Workspace paused during generation. No proposals saved.")
            for row in rows:
                if not isinstance(row, dict) or row.get("channel") not in ("Facebook", "LinkedIn", "Instagram"):
                    raise ValueError("AI returned an unsupported channel.")
                growth.text(row, "title", 100, True)
                growth.text(row, "brief", 3000, True)
                time = row.get("time", "")
                if not isinstance(time, str) or datetime.strptime(time, "%H:%M").strftime("%H:%M") != time:
                    raise ValueError("AI returned an invalid publication time.")
                item = growth.save_item(db, api.run, None, {"service": service, "kind": "content", "title": row.get("title"),
                    "brief": row.get("brief"), "channel": row["channel"], "label": "Education", "due": day, "due_time": time})
                # One approval (sir): the idea goes straight to caption and graphic; it is reviewed once, finished.
                api.run(db, "INSERT INTO content_rhythm_posts(item_id, idea_approved, format) VALUES (?, 1, ?)",
                        (item["id"], row.get("format") if row.get("format") in ("single", "carousel") else "single"))
            api.run(db, "UPDATE content_rhythm_days SET state='ready', error='' WHERE service=? AND day=?", (service, day))
        return {"created": len(rows)}
    except Exception as exc:
        reason = str(exc) if str(exc).startswith(("Gemini draft failed:", "Gemini:")) else "Could not prepare this day's idea. Check AI configuration and monthly allowance, then retry."
        with closing(api.connect()) as db, db:
            api.run(db, "UPDATE content_rhythm_days SET state='failed', error=? WHERE service=? AND day=?",
                    (reason[:500], service, day))
        raise


def approve(db, run, item_id, payload):
    item = run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone()
    meta = run(db, "SELECT * FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
    if not item or not meta:
        raise ValueError("Content rhythm post not found.")
    if type(payload.get("revision")) is not int or payload["revision"] != item["revision"]:
        raise growth.Conflict("This post changed. Reload and review it again.")
    if growth.is_paused(db, run, item["service"]) or item["state"] != "pending":
        raise ValueError("Only pending posts in an active workspace can be approved.")
    if meta["idea_approved"]:
        raise ValueError("This idea is already approved.")
    changed = run(db, "UPDATE growth_items SET revision=revision+1, updated_at=? WHERE id=? AND revision=?", (growth.stamp(), item_id, item["revision"]))
    if changed.rowcount != 1:
        raise growth.Conflict("This post changed. Reload before approving.")
    run(db, "UPDATE content_rhythm_posts SET idea_approved=1, preparation='', error='' WHERE item_id=?", (item_id,))
    growth.event(db, run, item["service"], item_id, None, "content_idea_approved", {})
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


def call_to_action(config, fmt):
    """The CTA line a single image shows, only when sir's Instructions ask for one (else the image keeps to headline and points)."""
    agent = agent_of(config)
    if fmt != "single" or not agent or not re.search(r"\bcta\b|call[ -]to[ -]action", agent["instructions"], re.I):
        return ""
    return agent["cta"]


def prepare_approved(api):
    """Prepare only explicitly approved ideas; no publication or automatic paid retry."""
    with closing(api.connect()) as db,db:
        recover_interrupted(db,api.run)
    if automation_enabled() and not api.PUBLIC_NO_AUTH and ai_posts():
        local = datetime.now(growth.IST)
        with closing(api.connect()) as db:
            configs = [dict(r) for r in api.run(db, "SELECT service,config FROM content_rhythm_config")]
        for row in configs:
            c = json.loads(row["config"])
            # Content targets are the offering's explicit on/off switch.
            with closing(api.connect()) as db:
                campaign = api.run(db, "SELECT config FROM agent_campaigns WHERE service=?", (row["service"],)).fetchone()
                enabled = campaign and any(v > 0 for v in json.loads(campaign["config"]).get("content_targets", {}).values())
            if agent_of(c) and not agent_of(c)["active"]:
                enabled = False  # Agent settings: "Agent active" is off for this offering
            if enabled and local.strftime("%H:%M") >= c["ideas"]:
                try:
                    propose_week(api, row["service"])  # keeps the coming week proposed, so it can be approved in one sitting
                except Exception:
                    pass  # Daily claims prevent repeated paid attempts; errors are persisted.
    with closing(api.connect()) as db:
        posts = [] if not ai_posts() else [dict(r) for r in api.run(db, "SELECT i.* FROM growth_items i JOIN content_rhythm_posts p ON p.item_id=i.id WHERE p.idea_approved=1 AND p.preparation='' AND i.state='pending'")]
    for item in posts:
        with closing(api.connect()) as db, db:
            if growth.is_paused(db, api.run, item["service"]):
                continue
            claim = api.run(db, "UPDATE content_rhythm_posts SET preparation='generating',started_at=? WHERE item_id=? AND preparation='' AND idea_approved=1", (growth.stamp(),item["id"]))
            if claim.rowcount != 1:
                continue
        try:
            output = draft_outputs.create(api, item["service"], item["channel"].lower(), item_id=item["id"], revision=item["revision"])
            if content_images.configured():
                with closing(api.connect()) as db:
                    workflow = api.run(db, "SELECT brief, graphic FROM content_workflow WHERE item_id=?", (item["id"],)).fetchone()
                    config = json.loads(api.run(db, "SELECT config FROM content_rhythm_config WHERE service=?", (item["service"],)).fetchone()["config"])
                # The saved graphic plan gives the image the exact headline and points the caption was written with.
                graphic = json.loads(workflow["graphic"]) if workflow["graphic"] else {}
                with closing(api.connect()) as db:
                    edit = api.run(db, "SELECT edit_image, edit_note, samples FROM content_rhythm_posts WHERE item_id=?", (item["id"],)).fetchone()
                    samples = samples_for(db, api.run, item["id"], item["service"])
                if edit["edit_image"]:
                    # Editing: the current image already has the house style; only samples sent with this note go along.
                    samples = json.loads(edit["samples"]) if edit["samples"] else []
                with closing(api.connect()) as db:
                    fmt = api.run(db, "SELECT format FROM content_rhythm_posts WHERE item_id=?", (item["id"],)).fetchone()["format"]
                cta = call_to_action(config, fmt)
                image = content_images.generate(api, {**output, "graphic": graphic}, workflow["brief"], config, samples,
                                                edit=(edit["edit_image"], edit["edit_note"]) if edit["edit_image"] else None, cta=cta)
                # Sir's Instructions box must be followed: check the post, fix the format and image once, and flag whatever is still missed.
                missed = content_images.check_rules(api, image, output["body"], config, fmt)
                other = "single" if fmt == "carousel" else "carousel"
                if missed and any(m["applies_to"] == "format" for m in missed) and other in (agent_of(config) or {"formats": [other]})["formats"]:
                    fmt, missed = other, [m for m in missed if m["applies_to"] != "format"]  # e.g. "use a carousel for steps"
                if missed and any(m["applies_to"] == "image" for m in missed):
                    fix = ("Follow these rules the image missed, even if that means replacing its pictures or background completely: "
                           + "; ".join(m["rule"] for m in missed if m["applies_to"] == "image"))
                    image = content_images.generate(api, {**output, "graphic": graphic}, workflow["brief"], config, edit=(image, fix), cta=cta)
                    missed = content_images.check_rules(api, image, output["body"], config, fmt)
                warning = ("Not followed: " + "; ".join(m["rule"] for m in missed))[:500] if missed else ""
                slides = []
                if fmt == "carousel":
                    # Slides 2 onwards are drawn on the cover's text-free background in its font, so all match it (and cannot copy its headline).
                    points = draft_outputs.carousel_points(graphic, output["body"])
                    background = content_images.background_plate(api, image, config)
                    slides = [content_images.generate_slide(api, image, {**output, "graphic": graphic}, n, points, workflow["brief"], config,
                                                            edit["edit_note"], background=background) for n in range(2, len(points) + 2)]
                with closing(api.connect()) as db, db:
                    if growth.is_paused(db, api.run, item["service"]):
                        raise ValueError("Workspace paused during graphic generation.")
                    updated = api.run(db, "UPDATE growth_items SET revision=revision+1,updated_at=? WHERE id=? AND revision=? AND state='pending'", (growth.stamp(),item["id"],output["revision"]))
                    if updated.rowcount != 1:
                        raise growth.Conflict("Post changed during graphic generation; output discarded.")
                    api.run(db, "UPDATE content_rhythm_posts SET format=?,image_data=?,slide_images=?,rule_warning=?,preparation='ready',error='',edit_image='',edit_note='' WHERE item_id=? AND idea_approved=1", (fmt,image,json.dumps(slides) if slides else "",warning,item["id"]))
        except Exception as exc:
            # The post shows only a safe summary; the real cause goes to the server log (exception text never holds the API key).
            logging.warning("Preparing content post %s failed: %s: %s", item["id"], type(exc).__name__, str(exc)[:300])
            with closing(api.connect()) as db, db:
                # Gemini caption failures and budget blocks carry their own key-free reason, e.g. "Gemini returned HTTP 503".
                safe = isinstance(exc, provider_search.DraftGenerationError) or type(exc).__name__ == "BudgetBlocked" or (isinstance(exc,RuntimeError) and str(exc).startswith(("Google image generation returned HTTP", "Custom graphic generation failed", "The image model returned no graphic")))
                reason = str(exc)[:300] if safe else "Could not prepare the graphic. Check configuration and monthly budget."
                api.run(db, "UPDATE content_rhythm_posts SET preparation='failed', error=? WHERE item_id=? AND preparation='generating'", (reason + " Tap Changes and send to make it again.", item["id"]))
    if not automation_enabled() or api.PUBLIC_NO_AUTH or not social_publish.status()["configured"]:
        return
    with closing(api.connect()) as db:
        released = {r["service"] for r in api.run(db, "SELECT service, config FROM content_rhythm_config") if (agent_of(json.loads(r["config"])) or AGENT_DEFAULTS)["auto_publish"] is True}
    own_posts.publish_due(api, released)
    try:
        import meta_ads
        meta_ads.due(api, released)  # paused until META_ADS_LIVE=1
    except Exception as exc:  # an ad problem must never stop normal posts
        logging.warning("Running ads failed: %s", type(exc).__name__)
    try:
        own_posts.refresh_stats(api)  # the latest views, likes and shares of published posts (each read on its own timetable)
    except Exception as exc:  # numbers are a nice-to-have: never stop publishing for them
        logging.warning("Reading post results failed: %s", type(exc).__name__)
    with closing(api.connect()) as db:
        due = [dict(r) for r in api.run(db, """SELECT i.*,p.approved_png,w.scheduled_at FROM growth_items i
            JOIN content_rhythm_posts p ON p.item_id=i.id JOIN content_workflow w ON w.item_id=i.id
            WHERE i.state='approved' AND i.channel='Facebook' AND p.idea_approved=1
            AND p.approved_revision=i.revision AND p.approved_png<>'' AND w.scheduled_at<>''
            AND w.publish_state NOT IN ('sending','uncertain','failed','sent')""")]
    for item in due:
        if datetime.fromisoformat(item["scheduled_at"]) > datetime.now(timezone.utc) or item["service"] not in released:
            continue  # not due yet, or auto-publish is not switched on in this offering's saved Agent settings
        try:
            social_publish.publish_facebook(api, item["id"], item["revision"], base64.b64decode(item["approved_png"]))
        except (ValueError, RuntimeError):
            pass  # Unknown outcomes are never retried automatically.

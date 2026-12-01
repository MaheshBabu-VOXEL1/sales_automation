"""Persistent internal Growth Engine workspace for the Training and BIM Services pipelines.

Everything here is internal record-keeping. Approving a draft never sends, posts or
schedules anything: no mailbox, social account or calendar is connected.
"""
import json
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse

SERVICES = ("training", "bim", "vitals", "xim", "agents", "rebar")  # "training" is shown as Academy
RHYTHMS = json.loads(Path(__file__).with_name("rhythms.json").read_text(encoding="utf-8"))
IST = timezone(timedelta(hours=5, minutes=30))
STAGES = ("new", "engaged", "meeting", "proposal", "negotiation", "won", "lost")
CHANNELS = ("Internal", "Email", "LinkedIn", "Instagram", "Facebook", "YouTube", "WhatsApp", "Phone", "Website", "Event")
# Tasks carry an activity type; content and outreach drafts carry a purpose.
LABELS = {
    "task": ("Marketing", "BD", "Outreach", "Sales", "Account", "Content"),
    "content": ("Proof", "Authority", "Education", "Lead gen", "Nurture", "Partner"),
    "outreach": ("First contact", "Follow-up", "Last follow-up", "Reply", "Proposal", "Partner", "Account"),
    "room": ("Outline",),
    "brief": ("Research", "Mapping", "Daily summary", "Call preparation"),
}
ACTIONS = {"approve": "approved", "reject": "rejected", "complete": "done", "reopen": "pending"}


class Conflict(ValueError):
    """Raised when an item changed since the browser loaded it."""


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init(db, run, identity):
    import content_rhythm
    import own_posts
    content_rhythm.init(db, run)
    own_posts.init(db, run)
    import post_schedule
    post_schedule.init(db, run)
    import ad_plan
    ad_plan.init(db, run)
    run(db, """CREATE TABLE IF NOT EXISTS content_workflow (
        item_id BIGINT PRIMARY KEY, brief TEXT NOT NULL DEFAULT '',
        reviewed INTEGER NOT NULL DEFAULT 0, scheduled_at TEXT NOT NULL DEFAULT '',
        posted_url TEXT NOT NULL DEFAULT '', result_notes TEXT NOT NULL DEFAULT '',
        published_at TEXT NOT NULL DEFAULT '', graphic TEXT NOT NULL DEFAULT '',
        publish_state TEXT NOT NULL DEFAULT '', publish_error TEXT NOT NULL DEFAULT '')""")
    # Databases created before these columns existed; works on SQLite and Postgres.
    existing = [col[0] for col in run(db, "SELECT * FROM content_workflow LIMIT 0").description]
    for column in ("graphic", "publish_state", "publish_error"):
        if column not in existing:
            run(db, f"ALTER TABLE content_workflow ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    run(db, """CREATE TABLE IF NOT EXISTS growth_rhythm_settings (
        service TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0)""")
    run(db, """CREATE TABLE IF NOT EXISTS growth_rhythm_runs (
        service TEXT NOT NULL, day TEXT NOT NULL, slot INTEGER NOT NULL,
        PRIMARY KEY (service, day, slot))""")
    for service in SERVICES:
        run(db, "INSERT INTO growth_rhythm_settings (service) VALUES (?) ON CONFLICT(service) DO NOTHING", (service,))
    run(db, """CREATE TABLE IF NOT EXISTS growth_settings (
        service TEXT PRIMARY KEY, paused INTEGER NOT NULL DEFAULT 0,
        goal INTEGER NOT NULL DEFAULT 0, strategy TEXT NOT NULL DEFAULT '')""")
    for service, strategy in (("bim", "Find project teams that need BIM delivery support, and win repeat work from each client."),
                              ("training", "Find architecture, engineering and construction teams that need their staff trained in BIM."),
                              ("vitals", ""), ("xim", ""), ("agents", ""), ("rebar", ""), ("global", "")):  # every offering needs a row: VITALS posts failed without one
        run(db, "INSERT INTO growth_settings (service, strategy) VALUES (?, ?) ON CONFLICT(service) DO NOTHING", (service, strategy))
    run(db, f"""CREATE TABLE IF NOT EXISTS growth_items (
        id {identity} PRIMARY KEY, service TEXT NOT NULL, kind TEXT NOT NULL,
        lead_id BIGINT, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
        owner TEXT NOT NULL DEFAULT '', channel TEXT NOT NULL DEFAULT 'Internal',
        label TEXT NOT NULL DEFAULT '', due TEXT NOT NULL DEFAULT '', due_time TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT 'pending', revision INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    run(db, """CREATE TABLE IF NOT EXISTS growth_leads (
        lead_id BIGINT PRIMARY KEY, service TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'new',
        owner TEXT NOT NULL DEFAULT '', room_notes TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL)""")
    run(db, f"""CREATE TABLE IF NOT EXISTS growth_events (
        id {identity} PRIMARY KEY, service TEXT NOT NULL, item_id BIGINT,
        lead_id BIGINT, event TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL)""")


def fetch_many(db, run, statements):
    """Run several reads and return each one's rows. PostgreSQL gets them in one round trip (pipeline mode)
    instead of one round trip per query; SQLite runs them in turn."""
    if not hasattr(db, "pipeline"):
        return [run(db, *s).fetchall() for s in statements]
    with db.pipeline():
        cursors = [run(db, *s) for s in statements]
    return [c.fetchall() for c in cursors]


def snapshot(db, run):
    import automation
    import content_rhythm
    import own_posts
    import ad_plan
    own = own_posts.snapshot(db, run)
    workflow, campaigns, jobs, rhythm_settings, settings, items, lead_details = fetch_many(db, run, [
        ("SELECT * FROM content_workflow",), ("SELECT * FROM agent_campaigns",),
        ("SELECT * FROM agent_jobs ORDER BY day DESC, updated_at DESC LIMIT 250",), ("SELECT * FROM growth_rhythm_settings",),
        ("SELECT * FROM growth_settings",), ("SELECT * FROM growth_items ORDER BY id DESC",), ("SELECT * FROM growth_leads",)])
    return {"content_rhythm": content_rhythm.snapshot(db, run), "own_posts": own, "post_schedule": __import__("post_schedule").reasons(db, run), "ad_plan": ad_plan.advice(own, pick=ad_plan.saved_pick(db, run), enabled=ad_plan.enabled(db, run)), "content_workflow": [dict(r) for r in workflow],
            "sales_progress": automation.progress(db, run),
            "campaigns": [{"service": r["service"], **json.loads(r["config"])} for r in campaigns],
            "jobs": [dict(r) for r in jobs],
            "rhythm_templates": RHYTHMS,
            "rhythm_settings": [dict(r) for r in rhythm_settings],
            "settings": [dict(r) for r in settings],
            "items": [dict(r) for r in items],
            "lead_details": [dict(r) for r in lead_details],
            "connections": {"email": False, "social": False, "calendar": False},
            "choices": {"stages": STAGES, "channels": CHANNELS, "labels": LABELS}}


def lead_history(db, run, service, lead_id):
    rows = run(db, "SELECT event, detail, created_at FROM growth_events WHERE service=? AND lead_id=? ORDER BY id DESC", (service, lead_id))
    return [{"event": r["event"], "detail": json.loads(r["detail"]), "created_at": r["created_at"]} for r in rows]


def is_paused(db, run, service):
    return any(r["paused"] for r in run(db, "SELECT paused FROM growth_settings WHERE service IN (?, 'global')", (service,)))


def text(payload, key, limit, required=False):
    value = payload.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"Enter a valid {key.replace('_', ' ')} (up to {limit} characters).")
    return value.strip()


def event(db, run, service, item_id, lead_id, name, detail):
    run(db, "INSERT INTO growth_events (service, item_id, lead_id, event, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (service, item_id, lead_id, name, json.dumps(detail), stamp()))


def full_name(name):
    """A lead is a person (sir, 29 Nov): a first and a last name, not hidden ('Balu Da***i') and not a username."""
    words = str(name or "").split()
    return len(words) >= 2 and not any(c in "".join(words) for c in "*@_")


LEAD_TABLES = ("growth_items", "growth_leads", "growth_events", "lead_events", "pb_linkedin", "pb_auto_offering", "pb_touch",
               "pb_lead_play", "pb_first_draft", "pb_replies", "pb_answers", "pb_engagers")


def drop_nameless(db, run):
    """Delete leads without a person's full name, with their drafts and links (sir, 29 Nov: "If the lead has no name, then
    what is the lead? Just delete that lead"). Anyone we have already emailed is kept, with their history."""
    sent = {r["lead_id"] for r in run(db, "SELECT DISTINCT lead_id FROM growth_items WHERE lead_id IS NOT NULL AND state='done'").fetchall()}
    # Test data that reached the live app (the audit test's 'Dar Example' lead, 27 copies) goes too (sir, 29 Nov: start clean).
    # The test lead goes even with its test "sent" item (sir, 30 Nov: remove it); real people we emailed are kept.
    test = lambda r: r["company"] == "Dar Example" and str(r["email"] or "").endswith("@othergroup.com")
    ids = [r["id"] for r in run(db, "SELECT id, contact_name, company, email FROM leads").fetchall()
           if test(r) or (not full_name(r["contact_name"]) and r["id"] not in sent)]
    for lead_id in ids:  # Outlook queue rows of their drafts first, so the drafts can go
        run(db, "SAVEPOINT drop_queue")
        try:
            run(db, "DELETE FROM outlook_queue WHERE item_id IN (SELECT id FROM growth_items WHERE lead_id=?)", (lead_id,))
            run(db, "RELEASE SAVEPOINT drop_queue")
        except Exception:
            run(db, "ROLLBACK TO SAVEPOINT drop_queue")
    for table in LEAD_TABLES:
        run(db, "SAVEPOINT drop_nameless")
        try:
            for lead_id in ids:
                run(db, f"DELETE FROM {table} WHERE lead_id=?", (lead_id,))
            run(db, "RELEASE SAVEPOINT drop_nameless")
        except Exception:
            run(db, "ROLLBACK TO SAVEPOINT drop_nameless")  # a table this install does not have yet
    for lead_id in ids:
        run(db, "DELETE FROM leads WHERE id=?", (lead_id,))
    return len(ids)


def add_company(db, run, payload, log_lead_event):
    service = payload.get("service")
    if service not in SERVICES:
        raise ValueError("Choose Training or BIM Services.")
    company = text(payload, "company", 200, True)
    website = text(payload, "website", 500)
    if website and (urlparse(website).scheme not in ("http", "https") or not urlparse(website).hostname):
        raise ValueError("Website must start with http:// or https://.")
    email = text(payload, "email", 254)
    if email and ("@" not in email or any(c.isspace() for c in email)):
        raise ValueError("Enter a valid business email.")
    found_by = text(payload, "found_by", 100)  # e.g. Kunal Arora: his leads are credited to him (sir, 30 Nov)
    values = (service, "manual/" + uuid.uuid4().hex, company, text(payload, "category", 100) or "business",
              text(payload, "city", 100), text(payload, "country", 100), email or None,
              text(payload, "phone", 100) or None, website or None, website,
              text(payload, "contact_name", 200), text(payload, "contact_title", 200),
              f"Found by {found_by}; added by your team." if found_by else "Added manually by your team; not checked by a search provider.", stamp(), stamp())
    row = run(db, """INSERT INTO leads (service, source_id, company, category, city, country, email, phone,
        website, source_url, contact_name, contact_title, match_reason, discovered_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""", values).fetchone()
    log_lead_event(db, row["id"], service, "discovered", {"source": f"Found by {found_by}" if found_by else "Manually entered", "match_reason": values[12]})
    return dict(run(db, "SELECT * FROM leads WHERE id=?", (row["id"],)).fetchone())


def set_lead_offering(db, run, lead_id, payload, log_lead_event, by="you"):
    """Move a lead to another offering (sir, 27 Nov: a lead saved under the wrong one must be fixable).
    The lead, its sales room and its 'fits' follow; emails already drafted or sent keep the offering they were written for."""
    service = payload.get("service")
    if service not in SERVICES:
        raise ValueError("Choose an offering.")
    row = run(db, "SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
    if not row:
        raise LookupError("Lead not found.")
    row = dict(row)
    if row["service"] == service:
        return row
    if run(db, "SELECT 1 FROM leads WHERE service=? AND source_id=? AND id<>?", (service, row["source_id"], lead_id)).fetchone():
        raise ValueError("This lead is already listed under that offering.")
    run(db, "UPDATE leads SET service=?, updated_at=? WHERE id=?", (service, stamp(), lead_id))
    run(db, "UPDATE growth_leads SET service=? WHERE lead_id=?", (service, lead_id))
    if by == "you":
        try:
            run(db, "DELETE FROM pb_auto_offering WHERE lead_id=?", (lead_id,))  # someone chose: the Playbook stops choosing
        except Exception:
            pass
        try:
            import lead_fit
            lead_fit._save(db, run, lead_fit.person_key(row["company"], row["contact_name"]), service, True, "Set by you", "you")
        except Exception:
            pass  # older databases without the fit table: the offering itself has moved
    log_lead_event(db, lead_id, service, "offering_changed", {"from": row["service"], "to": service, "by": by})
    return dict(run(db, "SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())


def save_settings(db, run, service, payload):
    if service not in SERVICES + ("global",):
        raise ValueError("Unknown workspace.")
    row = dict(run(db, "SELECT * FROM growth_settings WHERE service=?", (service,)).fetchone())
    if "paused" in payload:
        if type(payload["paused"]) is not bool:
            raise ValueError("Paused must be true or false.")
        row["paused"] = int(payload["paused"])
    if "goal" in payload:
        if type(payload["goal"]) is not int or not 0 <= payload["goal"] <= 10000:
            raise ValueError("The sales goal must be a whole number from 0 to 10000.")
        row["goal"] = payload["goal"]
    if "strategy" in payload:
        row["strategy"] = text(payload, "strategy", 1000)
    run(db, "UPDATE growth_settings SET paused=?, goal=?, strategy=? WHERE service=?",
        (row["paused"], row["goal"], row["strategy"], service))
    event(db, run, service, None, None, "settings_updated", {key: row[key] for key in ("paused", "goal", "strategy")})
    return row


def save_lead(db, run, lead_id, payload):
    service = payload.get("service")
    lead = run(db, "SELECT id FROM leads WHERE id=? AND service=?", (lead_id, service)).fetchone() if isinstance(service, str) else None
    if not lead:
        raise ValueError("Lead not found in this service.")
    stage = payload.get("stage")
    if stage not in STAGES:
        raise ValueError("Choose a valid sales stage.")
    owner, notes = text(payload, "owner", 120), text(payload, "room_notes", 10000)
    before = run(db, "SELECT stage, owner FROM growth_leads WHERE lead_id=?", (lead_id,)).fetchone()
    run(db, """INSERT INTO growth_leads (lead_id, service, stage, owner, room_notes, updated_at)
        VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(lead_id) DO UPDATE SET
        stage=excluded.stage, owner=excluded.owner, room_notes=excluded.room_notes, updated_at=excluded.updated_at""",
        (lead_id, service, stage, owner, notes, datetime.now(timezone.utc).isoformat(timespec="microseconds")))
    event(db, run, service, None, lead_id, "lead_room_updated",
          {"from_stage": before["stage"] if before else "new", "stage": stage, "owner": owner})
    return dict(run(db, "SELECT * FROM growth_leads WHERE lead_id=?", (lead_id,)).fetchone())


def item_fields(db, run, service, kind, payload):
    title, body, owner = text(payload, "title", 200, True), text(payload, "body", 10000), text(payload, "owner", 120)
    channel = payload.get("channel") or "Internal"
    if channel not in CHANNELS:
        raise ValueError("Choose a listed channel.")
    label = payload.get("label") or ""
    if label and label not in LABELS[kind]:
        raise ValueError("Choose a listed type.")
    due, due_time = text(payload, "due", 10), text(payload, "due_time", 5)
    if due:
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Use a valid date.") from None
    if due_time:
        try:
            datetime.strptime(due_time, "%H:%M")
        except ValueError:
            raise ValueError("Use a valid time (HH:MM).") from None
    lead_id = payload.get("lead_id") or None
    if lead_id is not None:
        if type(lead_id) is not int or not run(db, "SELECT id FROM leads WHERE id=? AND service=?", (lead_id, service)).fetchone():
            raise ValueError("Choose a lead belonging to this service.")
    return {"title": title, "body": body, "owner": owner, "channel": channel, "label": label,
            "due": due, "due_time": due_time, "lead_id": lead_id}


def save_item(db, run, item_id, payload):
    """Create (item_id None), edit or act on a task / content draft / outreach draft."""
    current = None
    if item_id is not None:
        current = run(db, "SELECT * FROM growth_items WHERE id=?" + (" FOR UPDATE" if hasattr(db,"info") else ""), (item_id,)).fetchone()
        if not current:
            raise ValueError("Item not found.")
        current = dict(current)
        if current["kind"] == "content":
            delivery = run(db,"SELECT publish_state FROM content_workflow WHERE item_id=?",(item_id,)).fetchone()
            if delivery and delivery["publish_state"] in ("sending","uncertain"):
                raise ValueError("Check the Facebook Page and resolve the publishing attempt before changing this post.")
        if type(payload.get("revision")) is not int or payload["revision"] != current["revision"]:
            raise Conflict("This item changed since you opened it. It has been reloaded; check it and try again.")
        if current["kind"] in ("outreach", "content") and current["state"] == "done":
            # Follow-ups and the sent history rely on this record; reopening or editing would erase it.
            raise ValueError("This post or message is recorded as published/sent and can no longer be reopened or edited.")
    service = current["service"] if current else payload.get("service")
    if service not in SERVICES:
        raise ValueError("Choose Training or BIM Services.")
    if current and "action" in payload:
        action = payload["action"]
        if action not in ACTIONS:
            raise ValueError("Unknown action.")
        kind, state = current["kind"], current["state"]
        if kind == "room" and action == "complete":
            raise ValueError("Use Apply to room to apply an approved room draft.")
        if action == "complete" and kind == "brief":
            raise ValueError("Briefs are reviewed, not completed. Use Mark reviewed.")
        if action == "approve" and (kind == "task" or not current["body"].strip()):
            raise ValueError("Only a content or outreach draft with text can be approved.")
        if action == "approve" and kind == "content":
            rhythm = run(db, "SELECT idea_approved, preparation FROM content_rhythm_posts WHERE item_id=?", (current["id"],)).fetchone()
            if rhythm and (not rhythm["idea_approved"] or rhythm["preparation"] != "ready"):
                raise ValueError("Approve the idea and wait for the final caption and graphic before approving.")
            # Every entry point (Content, Approvals, Daily rhythm) needs the caption and graphic checked first.
            meta = run(db, "SELECT reviewed FROM content_workflow WHERE item_id=?", (current["id"],)).fetchone()
            if not meta or not meta["reviewed"]:
                raise ValueError("Review the caption and graphic (Mark reviewed) before approving.")
        if action == "complete" and kind == "content":
            raise ValueError("Use Record published post to save the post link and publication time.")
        if action == "complete" and kind != "task" and state != "approved":
            raise ValueError("Approve the draft before recording it as posted or sent.")
        if action in ("approve", "complete") and is_paused(db, run, service):
            raise ValueError("This workspace is paused. Resume it before approving or completing work.")
        if action == "reopen" and state == "pending":
            raise ValueError("This item is already open.")
        if action in ("approve", "reject") and state != "pending":
            raise ValueError("Reopen the item before changing its decision.")
        if action == "complete" and state not in ("pending", "approved"):
            raise ValueError("Reopen the item first.")
        changed = run(db, "UPDATE growth_items SET state=?, revision=revision+1, updated_at=? WHERE id=? AND revision=? AND NOT EXISTS (SELECT 1 FROM content_workflow WHERE item_id=growth_items.id AND publish_state IN ('sending','uncertain'))",
                      (ACTIONS[action], stamp(), current["id"], current["revision"]))
        if changed.rowcount != 1:
            raise Conflict("This item changed since you opened it. Reload and try again.")
        if kind == "content" and action in ("reopen", "reject"):
            run(db, "UPDATE content_workflow SET reviewed=0, scheduled_at='',publish_state='',publish_error='' WHERE item_id=?", (current["id"],))
            # The text is unchanged, so the made caption and image stay; only the final approval is cleared and Undo brings the finished post back.
            run(db, "UPDATE content_rhythm_posts SET approved_png='',approved_slides='',approved_revision=0 WHERE item_id=?", (current["id"],))
        if kind == "content" and action == "approve":
            rhythm = run(db, "SELECT item_id FROM content_rhythm_posts WHERE item_id=?", (current["id"],)).fetchone()
            if rhythm:
                instant = datetime.fromisoformat(current["due"] + "T" + current["due_time"]).replace(tzinfo=IST)
                run(db, "UPDATE content_workflow SET scheduled_at=? WHERE item_id=?", (instant.astimezone(timezone.utc).isoformat(), current["id"]))
        event(db, run, service, current["id"], current["lead_id"], action, {"title": current["title"], "kind": kind})
        return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (current["id"],)).fetchone())
    kind = current["kind"] if current else payload.get("kind")
    if kind not in LABELS:
        raise ValueError("Choose a task, content draft or outreach draft.")
    fields = item_fields(db, run, service, kind, payload)
    brief = text(payload, "brief", 3000) if kind == "content" and "brief" in payload else None
    graphic = graphic_plan(payload) if kind == "content" and ("graphic_headline" in payload or "graphic_points" in payload) else None
    if kind == "room" and (not fields["lead_id"] or fields["channel"] != "Internal"):
        raise ValueError("Room drafts must be internal and linked to a lead.")
    if kind == "brief" and fields["channel"] != "Internal":
        raise ValueError("Internal review briefs cannot be assigned to an external channel.")
    if current is None:
        row = run(db, """INSERT INTO growth_items (service, kind, lead_id, title, body, owner, channel, label, due, due_time, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (service, kind, fields["lead_id"], fields["title"], fields["body"], fields["owner"], fields["channel"],
             fields["label"], fields["due"], fields["due_time"], stamp(), stamp())).fetchone()
        item_id = row["id"]
    else:
        # Any edit returns the item to pending, so an earlier approval never covers changed text.
        changed = run(db, """UPDATE growth_items SET title=?, body=?, owner=?, channel=?, label=?, due=?, due_time=?, lead_id=?,
            state='pending', revision=revision+1, updated_at=? WHERE id=? AND revision=?
            AND NOT EXISTS (SELECT 1 FROM content_workflow WHERE item_id=growth_items.id AND publish_state IN ('sending','uncertain'))""",
            (fields["title"], fields["body"], fields["owner"], fields["channel"], fields["label"], fields["due"],
             fields["due_time"], fields["lead_id"], stamp(), item_id, current["revision"]))
        if changed.rowcount != 1:
            raise Conflict("This item changed since you opened it. Reload and try again.")
    if kind == "content":
        run(db, "UPDATE content_rhythm_posts SET idea_approved=0, preparation='', error='',image_data='',slide_images='',approved_png='',approved_slides='',approved_revision=0 WHERE item_id=?", (item_id,))
        run(db, "INSERT INTO content_workflow (item_id) VALUES (?) ON CONFLICT(item_id) DO NOTHING", (item_id,))
        run(db, "UPDATE content_workflow SET reviewed=0, scheduled_at='',publish_state='',publish_error='' WHERE item_id=?", (item_id,))
        if brief is not None:
            run(db, "UPDATE content_workflow SET brief=? WHERE item_id=?", (brief, item_id))
        if graphic is not None:
            run(db, "UPDATE content_workflow SET graphic=? WHERE item_id=?", (graphic, item_id))
    event(db, run, service, item_id, fields["lead_id"], "created" if current is None else "edited", {"title": fields["title"], "kind": kind})
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


def graphic_plan(payload):
    """The card's headline and key points (one per line) as stored JSON; empty means use the caption."""
    headline = text(payload, "graphic_headline", 120)
    points = [p.strip() for p in text(payload, "graphic_points", 600).splitlines() if p.strip()]
    if len(points) > 3 or any(len(p) > 160 for p in points):
        raise ValueError("Use up to three graphic points of up to 160 characters each.")
    if points and not headline:
        raise ValueError("Add a graphic headline for these points.")
    layout = payload.get("graphic_layout", "Checklist")
    if layout not in ("Checklist", "Editorial", "Blueprint"):
        raise ValueError("Choose a supported graphic layout.")
    return json.dumps({"headline": headline, "points": points, **({"layout": layout} if layout != "Checklist" else {})}) if headline else ""


def content_week(db, run, payload):
    """Create one caption-less plan per chosen day of a week; all or nothing."""
    service = payload.get("service")
    if service not in SERVICES:
        raise ValueError("Choose Training or BIM Services.")
    try:
        start = datetime.strptime(text(payload, "week_start", 10, True), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Choose a valid week start date.") from None
    days = payload.get("days")
    if not isinstance(days, list) or not days or len(set(days)) != len(days) or any(type(d) is not int or not 0 <= d <= 6 for d in days):
        raise ValueError("Choose the days to post (Monday=0 … Sunday=6).")
    topics = payload.get("topics")
    if not isinstance(topics, list) or not topics or any(not isinstance(t, str) or not t.strip() for t in topics):
        raise ValueError("Enter one topic per line.")
    if len(topics) > len(days):
        raise ValueError(f"You entered {len(topics)} topics for {len(days)} posting days. Remove topics or choose more days.")
    if payload.get("channel") not in ("LinkedIn", "Instagram", "Facebook"):
        raise ValueError("Choose LinkedIn, Instagram or Facebook.")
    today = datetime.now(IST).date()
    created = []
    for day, topic in zip(sorted(days), topics):
        due = start + timedelta(days=day)
        if due < today:
            raise ValueError(f"{due.isoformat()} is in the past. Choose a later week.")
        if run(db, "SELECT id FROM growth_items WHERE service=? AND kind='content' AND due=? AND title=? AND state<>'rejected'",
               (service, due.isoformat(), topic.strip())).fetchone():
            raise ValueError(f"“{topic.strip()}” is already planned for {due.isoformat()}.")
        created.append(save_item(db, run, None, {"service": service, "kind": "content", "title": topic.strip(), "body": "",
            "channel": payload["channel"], "label": payload.get("label", ""), "owner": payload.get("owner", ""),
            "due": due.isoformat(), "due_time": payload.get("due_time", ""), "brief": payload.get("brief", "")})["id"])
    event(db, run, service, None, None, "content_week_planned", {"week_start": start.isoformat(), "posts": len(created)})
    return {"created": len(created), "ids": created}


def content_approve_batch(db, run, payload):
    """Approve several reviewed posts together and set each reminder from its planned date/time; all or nothing."""
    entries = payload.get("items")
    if not isinstance(entries, list) or not entries or len(entries) > 50:
        raise ValueError("Choose up to 50 posts to approve.")
    scheduled = 0
    for entry in entries:
        if not isinstance(entry, dict) or type(entry.get("id")) is not int:
            raise ValueError("Choose valid posts to approve.")
        current = run(db, "SELECT kind FROM growth_items WHERE id=?", (entry["id"],)).fetchone()
        if not current or current["kind"] != "content":
            raise ValueError("Only content posts can be approved here.")
        # save_item enforces review, text, pause and revision exactly as a single approval does.
        item = save_item(db, run, entry["id"], {"action": "approve", "revision": entry.get("revision")})
        if item["due"] and item["due_time"]:
            instant = datetime.strptime(item["due"] + " " + item["due_time"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            if instant > datetime.now(timezone.utc):
                run(db, "UPDATE content_workflow SET scheduled_at=? WHERE item_id=?",
                    (instant.astimezone(timezone.utc).isoformat(timespec="seconds"), item["id"]))
                scheduled += 1
    return {"approved": len(entries), "scheduled": scheduled}


def content_action(db, run, item_id, payload):
    """Save review, a manual publishing reminder, or a human-recorded result."""
    row = run(db, "SELECT * FROM growth_items WHERE id=? AND kind='content'" + (" FOR UPDATE" if hasattr(db,"info") else ""), (item_id,)).fetchone()
    if not row:
        raise ValueError("Content item not found.")
    item = dict(row)
    if type(payload.get("revision")) is not int or payload["revision"] != item["revision"]:
        raise Conflict("This content changed. Reload and review the latest version.")
    action = payload.get("action")
    if action in ("approve-idea", "request-changes", "set-format", "approve-final", "unapprove"):
        import content_rhythm
        content_rhythm.adopt(db, run, item_id)
    if action == "unapprove":
        import content_rhythm
        return content_rhythm.unapprove(db, run, item_id, payload)
    if action == "retry-publishing":
        meta = run(db,"SELECT publish_state FROM content_workflow WHERE item_id=?",(item_id,)).fetchone()
        if item["state"] != "approved" or not meta or meta["publish_state"] not in ("failed","uncertain","sending"):
            raise ValueError("Only an unsuccessful approved post can be retried.")
        if is_paused(db,run,item["service"]):
            raise ValueError("Resume the workspace before retrying.")
        if meta["publish_state"] in ("uncertain","sending") and payload.get("confirmed_unposted") is not True:
            raise ValueError("Check the Facebook Page and confirm this post is not already published.")
        if meta["publish_state"] == "sending":
            started = run(db,"SELECT created_at FROM growth_events WHERE item_id=? AND event='facebook_publish_started' ORDER BY id DESC LIMIT 1",(item_id,)).fetchone()
            if not started or datetime.fromisoformat(started["created_at"]) > datetime.now(timezone.utc)-timedelta(minutes=5):
                raise ValueError("A publishing request may still be running. Wait five minutes, then check the Page.")
        run(db,"UPDATE content_workflow SET publish_state='',publish_error='' WHERE item_id=?",(item_id,))
        event(db,run,item["service"],item_id,None,"facebook_retry_authorized",{"confirmed_unposted":payload.get("confirmed_unposted") is True})
        return item
    if action == "approve-idea":
        import content_rhythm
        return content_rhythm.approve(db, run, item_id, payload)
    if action == "set-format":
        import content_rhythm
        return content_rhythm.set_format(db, run, item_id, payload)
    if action == "request-changes":
        import content_rhythm
        return content_rhythm.request_changes(db, run, item_id, payload)
    if action == "approve-final":
        rhythm = run(db, "SELECT idea_approved, preparation FROM content_rhythm_posts WHERE item_id=?", (item_id,)).fetchone()
        if not rhythm or not rhythm["idea_approved"] or rhythm["preparation"] != "ready":
            raise ValueError("Approve the idea and prepare the final graphic first.")
        if is_paused(db, run, item["service"]) or item["state"] != "pending" or not item["body"].strip():
            raise ValueError("Only a prepared pending post in an active workspace can be approved.")
        run(db, "UPDATE content_workflow SET reviewed=1 WHERE item_id=?", (item_id,))
        return save_item(db, run, item_id, {"action": "approve", "revision": item["revision"]})
    if action not in ("review", "schedule", "unschedule", "record-post", "results"):
        raise ValueError("Choose a content workflow action.")
    if is_paused(db, run, item["service"]) and action != "results":
        raise ValueError("Resume the workspace before progressing content.")
    values = {}
    if action == "review":
        if item["state"] != "pending" or not item["body"].strip():
            raise ValueError("Prepare a caption before marking it reviewed.")
        values["reviewed"] = 1
    elif action in ("schedule", "unschedule"):
        if item["state"] != "approved":
            raise ValueError("Approve the current draft before scheduling it.")
        scheduled = text(payload, "scheduled_at", 40, action == "schedule")
        if action == "schedule":
            try:
                instant = datetime.fromisoformat(scheduled)
                if instant.tzinfo is None or instant <= datetime.now(timezone.utc):
                    raise ValueError()
            except ValueError:
                raise ValueError("Choose a future publishing time with a timezone.") from None
            scheduled = instant.astimezone(timezone.utc).isoformat(timespec="seconds")
        values["scheduled_at"] = scheduled if action == "schedule" else ""
    else:
        if item["state"] != ("approved" if action == "record-post" else "done"):
            raise ValueError("Approve before recording a post; record the post before adding results.")
        url = text(payload, "posted_url", 2000)
        if url and (urlparse(url).scheme not in ("https", "http") or not urlparse(url).hostname):
            raise ValueError("Enter a valid published post URL starting with https:// or http://.")
        if "posted_url" in payload or action == "record-post":
            values["posted_url"] = url
        if "result_notes" in payload or action == "record-post":
            values["result_notes"] = text(payload, "result_notes", 3000)
        if not values:
            raise ValueError("Enter a post link or result notes to update.")
        if action == "record-post":
            values["published_at"] = stamp()
    changed = run(db, "UPDATE growth_items SET state=?, revision=revision+1, updated_at=? WHERE id=? AND revision=?",
                  ("done" if action == "record-post" else item["state"], stamp(), item_id, item["revision"]))
    if changed.rowcount != 1:
        raise Conflict("This content changed. Reload and try again.")
    run(db, "INSERT INTO content_workflow (item_id) VALUES (?) ON CONFLICT(item_id) DO NOTHING", (item_id,))
    run(db, "UPDATE content_workflow SET " + ", ".join(key + "=?" for key in values) + " WHERE item_id=?", (*values.values(), item_id))
    event(db, run, item["service"], item_id, None, "content_" + action, values)
    return dict(run(db, "SELECT * FROM growth_items WHERE id=?", (item_id,)).fetchone())


def generate_rhythm(db, run, service, instant=None):
    """Claim each template slot transactionally; never execute its business activity."""
    if service not in SERVICES:
        raise ValueError("Unknown service.")
    if is_paused(db, run, service):
        return {"created": 0}
    day = (instant or datetime.now(timezone.utc)).astimezone(IST).date().isoformat()
    created = 0
    for slot, (time, label, title, purpose) in enumerate(RHYTHMS[service]):
        claim = run(db, """INSERT INTO growth_rhythm_runs (service, day, slot)
            VALUES (?, ?, ?) ON CONFLICT(service, day, slot) DO NOTHING RETURNING slot""", (service, day, slot)).fetchone()
        if not claim:
            continue
        # Reuse tasks added through the earlier manual routine UI.
        if run(db, "SELECT id FROM growth_items WHERE service=? AND kind='task' AND due=? AND title=?", (service, day, title)).fetchone():
            continue
        save_item(db, run, None, {"service": service, "kind": "task", "title": title,
            "label": label, "due": day, "due_time": time, "owner": "You", "channel": "Internal",
            "body": f"{purpose}\n\nReference schedule: {time} IST (Asia/Kolkata). Execute manually; outbound drafts require approval."})
        created += 1
    return {"created": created}


def tick_rhythms(db, run, instant=None):
    instant = instant or datetime.now(timezone.utc)
    local = instant.astimezone(IST)
    if local.weekday() >= 5 or local.hour < 6:
        return
    for row in run(db, "SELECT service FROM growth_rhythm_settings WHERE enabled=1").fetchall():
        generate_rhythm(db, run, row["service"], instant)


def mutate(db, run, method, parts, payload, log_lead_event):
    """Writes below /api/growth; callers enforce session and same-origin checks."""
    if len(parts) == 3 and parts[:2] == ["content", "agent"] and method == "PUT":
        import content_rhythm
        return content_rhythm.save_agent(db, run, parts[2], payload)
    if len(parts) == 3 and parts[:2] == ["content", "rhythm-settings"] and method == "PUT":
        import content_rhythm
        return content_rhythm.save_rhythm(db, run, parts[2], payload)
    if len(parts) == 2 and parts[0] == "rhythm" and parts[1] in SERVICES:
        if method == "POST":
            return generate_rhythm(db, run, parts[1])
        if method == "PUT":
            if type(payload.get("enabled")) is not bool:
                raise ValueError("Enabled must be true or false.")
            run(db, "UPDATE growth_rhythm_settings SET enabled=? WHERE service=?", (int(payload["enabled"]), parts[1]))
            event(db, run, parts[1], None, None, "daily_planning_changed", {"enabled": payload["enabled"]})
            tick_rhythms(db, run)
            return {"enabled": payload["enabled"]}
    if parts == ["companies"] and method == "POST":
        return add_company(db, run, payload, log_lead_event)
    if len(parts) == 3 and parts[0] == "leads" and parts[1].isdigit() and parts[2] == "offering" and method == "POST":
        return set_lead_offering(db, run, int(parts[1]), payload, log_lead_event)
    if len(parts) == 2 and parts[0] == "settings" and method == "PUT":
        return save_settings(db, run, parts[1], payload)
    if len(parts) == 2 and parts[0] == "leads" and method == "PUT" and parts[1].isdigit():
        return save_lead(db, run, int(parts[1]), payload)
    if parts == ["items"] and method == "POST":
        return save_item(db, run, None, payload)
    if parts == ["content", "week"] and method == "POST":
        return content_week(db, run, payload)
    if parts == ["content", "approve-batch"] and method == "POST":
        return content_approve_batch(db, run, payload)
    if len(parts) == 2 and parts[0] == "content" and method == "PATCH" and parts[1].isdigit():
        return content_action(db, run, int(parts[1]), payload)
    if len(parts) == 2 and parts[0] == "items" and method == "PATCH" and parts[1].isdigit():
        return save_item(db, run, int(parts[1]), payload)
    raise LookupError("Unknown workspace action.")

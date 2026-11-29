"""People who comment on our posts become leads to review (sir, 29 Nov: "You identify them as leads and put them in
the lead section so that I can approve").

Every 30 minutes the comments on our published posts are read:
  Facebook Page   the commenter's name (needs the Page permission to read user content)
  Instagram       the commenter's username
  LinkedIn Page   LinkedIn gives apps the comment but not the person's name, so those are counted, not added
Likes are never listed by any platform (only their number), so only comments are used. Our own Page, account and
team are left out. Each new commenter becomes a lead in Leads > To review, placed on the post's play, with what they
wrote; nothing is sent to anyone until it is approved.
"""
import logging
import urllib.error
import urllib.parse
from contextlib import closing
from datetime import datetime, timedelta, timezone

EVERY_MINUTES = 30
PLATFORM_NAME = {"facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn"}


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS pb_engagers (
        id TEXT PRIMARY KEY, post_id TEXT NOT NULL, platform TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',
        lead_id BIGINT, at TEXT NOT NULL)""")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def comments(platform, rid, graph=None, linkedin_api=None):
    """[{id, name, text, at, link}] for one published post. Comments without a name (no permission) are left out."""
    import own_posts
    graph = graph or own_posts.graph
    out = []
    if platform == "facebook":
        data = graph("GET", f"{rid}/comments?fields=id,from{{id,name}},message,created_time&filter=stream&limit=100", timeout=20)
        for c in data.get("data") or []:
            who = c.get("from") or {}
            if who.get("name"):
                out.append({"id": f"facebook/{who.get('id') or who['name']}", "name": who["name"], "text": c.get("message") or "",
                            "at": c.get("created_time") or "", "link": f"https://www.facebook.com/{c.get('id', '')}", "author": str(who.get("id") or "")})
    elif platform == "instagram":
        data = graph("GET", f"{rid}/comments?fields=id,username,text,timestamp&limit=100", timeout=20)
        for c in data.get("data") or []:
            if c.get("username"):
                out.append({"id": f"instagram/{c['username']}", "name": c["username"], "text": c.get("text") or "", "at": c.get("timestamp") or "",
                            "link": f"https://www.instagram.com/{urllib.parse.quote(c['username'])}/", "author": c["username"]})
    return out


def ours(platform):
    """Our own Page and account, so our replies are not taken for leads."""
    import os
    if platform == "facebook":
        return {os.environ.get("FACEBOOK_PAGE_ID", "").strip().lower()}
    if platform == "instagram":
        return {os.environ.get("INSTAGRAM_USERNAME", "").strip().lower(), "voxel1", "voxel1.ai", "voxel1ai"}
    return set()


def collect(api, read=None, force=False):
    """Read the comments on published posts and file new commenters as leads to review. Returns how many were added."""
    import growth
    import own_posts
    import play_engine
    import playbook
    read = read or comments
    with closing(api.connect()) as db, db:
        init(db, api.run)
        if not force:
            row = api.run(db, "SELECT last FROM pb_ticks WHERE name='engagers'").fetchone()
            if row and datetime.fromisoformat(row["last"]) > datetime.now(timezone.utc) - timedelta(minutes=EVERY_MINUTES):
                return 0
            api.run(db, "INSERT INTO pb_ticks (name, last) VALUES ('engagers', ?) ON CONFLICT(name) DO UPDATE SET last=excluded.last", (stamp(),))
        posts = [own_posts.get(db, api.run, r["id"]) for r in api.run(db, "SELECT id FROM own_posts WHERE state='done'").fetchall()]
        play_of = play_engine.post_plays(db, api.run, playbook._play_rows(db, api.run), play_engine.briefs(db, api.run))
        seen = {r["id"] for r in api.run(db, "SELECT id FROM pb_engagers").fetchall()}
        team = {str(r["name"]).strip().lower() for r in api.run(db, "SELECT name FROM pb_sellers").fetchall()}
    added = 0
    for post in posts:
        for platform, result in (post.get("results") or {}).items():
            rid = own_posts.remote_id(platform, result)
            if platform not in ("facebook", "instagram") or result.get("state") != "sent" or not rid:
                continue
            try:
                found = read(platform, rid)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, RuntimeError) as exc:
                logging.warning("Could not read %s comments: %s", platform, type(exc).__name__)
                continue
            for c in found:
                if c["id"] in seen or c.get("author", "").lower() in ours(platform) or c["name"].strip().lower() in team:
                    continue
                if not growth.full_name(c["name"]):
                    continue  # a username, not a person's name (sir, 29 Nov: no name, no lead)
                seen.add(c["id"])
                with closing(api.connect()) as db, db:
                    lead = growth.add_company(db, api.run, {"service": post.get("service") or "bim", "company": f"Commented on {PLATFORM_NAME[platform]}",
                                                            "contact_name": c["name"][:200], "category": "Commented on our post"}, api.log_event)
                    why = f"Commented on our {PLATFORM_NAME[platform]} post “{post.get('title', '')[:80]}”: “{c['text'][:300]}”"
                    api.run(db, "UPDATE leads SET source_id=?, match_reason=?, source_url=? WHERE id=?",
                            (f"post/{c['id']}"[:300], why, c.get("link", "")[:500], lead["id"]))
                    code = play_of.get(post["id"])
                    if code:
                        play_engine.link(db, api.run, lead["id"], code, "post", post["id"])
                    api.run(db, "INSERT INTO pb_engagers (id, post_id, platform, name, comment, lead_id, at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                            (c["id"], post["id"], platform, c["name"][:200], c["text"][:1000], lead["id"], stamp()))
                added += 1
    return added


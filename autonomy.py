"""The app runs by itself (sir, 2 Dec: "I want the app to take decisions and run search for leads, draft emails, and do
everything and only send me notification if there is a blockage that I need to look at").

Once: every "you approve" switch goes to the agent (leads, emails, follow-ups, replies, client updates, posts), posts publish
on their own, and events the agent found are recorded as upcoming. Every round: a draft play gets its card written and
starts, the agent's named-account suggestions are approved (never a competitor or an existing client), and answer pages
that pass their checks are approved. `blockers` is the only list that reaches sir: what nobody but a person can fix.
"""
import json
import os
import re
from datetime import datetime, timezone

APPROVALS_OFF = ("approve_leads", "approve_emails", "approve_updates", "approve_posts")


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _once(db, run):
    import playbook
    if run(db, "INSERT INTO pb_migrations (key, at) VALUES ('cursor_pages_of_100', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        # Saved places were pages of 10; Apollo now reads 100 a page, so they pointed past the end (3 Dec: searches found
        # nobody). Every search starts again from page 1; companies already saved are still passed over.
        try:
            run(db, "UPDATE lead_search_cursor SET page=1")
        except Exception:
            pass
        try:  # the empty searches that bug made are forgotten, so their named accounts are looked up again
            run(db, "DELETE FROM pb_search_runs WHERE at>='2026-12-02T09:00' AND at<'2026-12-02T10:30' AND found=0")
        except Exception:
            pass
    if run(db, "INSERT INTO pb_migrations (key, at) VALUES ('virtual_webinars_out', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        # 2 Dec: the first virtual search brought vendor webinars ("2026 in the Rearview…"); they go, and it searches again
        # for real online conferences only.
        run(db, "DELETE FROM pb_events WHERE kind='Virtual' AND meetings_json IN ('[]', '') AND prep_json IN ('[]', '')")
    if run(db, "INSERT INTO pb_migrations (key, at) VALUES ('events_reverify_1', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        # 3 Dec: an event no page on the web names ("Hyderabad Precast and BIM Summit"); every open event is looked up
        # again and kept only when a search result names it, with that page as its link.
        run(db, "UPDATE pb_events SET url='' WHERE status NOT IN ('skipped', 'done')")
    if run(db, "INSERT INTO pb_migrations (key, at) VALUES ('events_search_now_4', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        try:  # sir, 2 Dec: "get app to search and find the events": the next round searches instead of waiting for the week
            import events_agent
            events_agent.search_now(db, run)
        except Exception:
            pass
    if run(db, "INSERT INTO pb_migrations (key, at) VALUES ('daily_search_on', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        try:
            import daily_leads
            daily_leads.init(db, run)
            daily_leads.save(db, run, {"enabled": True})  # the plays search on their own schedule every day (sir, 2 Dec)
        except Exception:
            pass
    if not run(db, "INSERT INTO pb_migrations (key, at) VALUES ('full_autonomy', ?) ON CONFLICT(key) DO NOTHING RETURNING key", (stamp(),)).fetchone():
        return
    for key in APPROVALS_OFF:
        try:
            playbook.set_rule(db, run, {"key": key, "on": False})
        except Exception:
            pass
    run(db, "UPDATE pb_events SET status='planned', updated_at=? WHERE status='suggested'", (stamp(),))

    try:
        for r in run(db, "SELECT service, config FROM content_rhythm_config").fetchall():
            config = json.loads(r["config"] or "{}")
            if isinstance(config.get("agent"), dict) and not config["agent"].get("auto_publish"):
                config["agent"]["auto_publish"] = True
                run(db, "UPDATE content_rhythm_config SET config=? WHERE service=?", (json.dumps(config), r["service"]))
    except Exception:
        pass  # no content settings yet


def _card(row):
    """Trigger and proof for a play the agent starts, when they are empty."""
    import playbook
    try:
        said = playbook.ask_gemini("For this B2B sales play write two short lines, each under 20 words, no full stop: trigger (what makes "
                                   "these buyers act now) and proof (the evidence Voxel1 shows). Never invent client names or numbers. "
                                   "Return JSON {\"trigger\": str, \"proof\": str}.\n"
                                   + json.dumps({"play": row["name"], "offer": row["offer"], "who": row["who"]}, ensure_ascii=False)) or {}
    except Exception:
        said = {}
    clean = lambda v: re.sub(r"\s+", " ", str(v or "")).strip().rstrip(".")[:400]
    return clean(said.get("trigger")), clean(said.get("proof"))


def start_drafts(db, run):
    import playbook
    started = []
    for r in run(db, "SELECT * FROM plays WHERE status='draft'").fetchall():
        playbook.set_status(db, run, r["code"], "live")  # writes "who buys" when it is empty
        row = playbook._play(db, run, r["code"])
        if not (row["trigger"] and row["proof"]):
            trigger, proof = _card(row)
            run(db, "UPDATE plays SET trigger=?, proof=?, updated_at=? WHERE code=?",
                (row["trigger"] or trigger, row["proof"] or proof, stamp(), row["code"]))
        started.append(r["code"])
    return started


def approve_accounts(db, run):
    import playbook
    rivals = playbook.competitors(db, run)
    done = 0
    for r in run(db, "SELECT code, accounts_json FROM plays WHERE status<>'retired'").fetchall():
        accounts = playbook._accounts(r["accounts_json"])
        changed = False
        for a in accounts:
            if a["state"] != "suggested":
                continue
            if playbook.is_competitor(db, run, a["name"], rivals) or playbook.is_client_company(db, run, a["name"]):
                continue
            a["state"] = "approved"
            changed, done = True, done + 1
        if changed:
            playbook._store_accounts(db, run, r["code"], accounts)
    return done


def approve_pages(db, run):
    import aeo_pages
    aeo_pages.init(db, run)
    done = 0
    for r in run(db, "SELECT id, title, body FROM pb_pages WHERE status='To approve'").fetchall():
        if not aeo_pages.problems(r["title"] or "", r["body"] or ""):
            aeo_pages.act(db, run, r["id"], {"action": "approve"})
            done += 1
    return done


def tick(server):
    with server.connect() as db:
        _once(db, server.run)
        start_drafts(db, server.run)
        approve_accounts(db, server.run)
        try:
            approve_pages(db, server.run)
        except Exception:
            pass
    return 0


def blockers(db, run):
    """What only a person can fix, one short line each. Empty when the app is running by itself."""
    import sellers
    out = []
    try:
        team = sellers.overview(db, run)
    except Exception:
        team = []
    for s in team:
        if s.get("auth_error"):
            out.append(f"{s['name']}: Outlook sign-in expired")
        elif s["state"] in ("ready", "warming") and not s["connected"]:
            out.append(f"{s['name']}: Outlook not connected")
    if team and not any(s["state"] in ("ready", "warming") and s["connected"] and not s.get("auth_error") for s in team):
        out.append("No mailbox can send")
    if not os.environ.get("APOLLO_API_KEY"):
        out.append("Lead search not connected")
    if not os.environ.get("GEMINI_API_KEY"):
        out.append("Writing agent not connected")
    if not os.environ.get("BRAVE_SEARCH_API_KEY"):
        out.append("Web search not connected")
    try:
        import server
        import provider_search
        st = server.budget_status(db, {"apollo": 0, "brave": 0, "gemini": 0})
        left = st["limits"].get("apollo", 0) - st["used"].get("apollo", 0) - st["held"].get("apollo", 0)
        if os.environ.get("APOLLO_API_KEY") and left < provider_search.estimate_requests(want=1)["apollo"]:
            out.append("Apollo used up")
        if os.environ.get("GEMINI_API_KEY") and st["limits"].get("gemini") and st["used"].get("gemini", 0) + st["held"].get("gemini", 0) >= st["limits"]["gemini"]:
            out.append("Gemini used up")
        brave_left = st["limits"].get("brave", 0) - st["used"].get("brave", 0) - st["held"].get("brave", 0)
        if os.environ.get("BRAVE_SEARCH_API_KEY") and st["limits"].get("brave") and brave_left < 1:
            out.append("Brave used up")  # sir, 2 Dec: keep $5, say if it blocks
        if any(r.startswith("Monthly search limit") for r in st["blocked_reasons"]):
            out.append("Monthly search limit reached")
    except Exception:
        pass
    try:
        import linkedin
        li = linkedin.status(db, run)
        if li["configured"] and not li["connected"]:
            out.append("LinkedIn page sign-in expired")
    except Exception:
        pass
    try:
        out += __import__("goals").needs_you(db, run)  # the daily goal check: what fell short and only a person can fix
    except Exception:
        pass
    try:  # every change the weekly review suggests waits for approval (5 Dec)
        import json
        for r in run(db, "SELECT play, kind, action FROM pb_suggestions WHERE status='open' AND kind IN ('pause', 'drop_role', 'drop_country') ORDER BY id").fetchall():
            what = "pause suggested" if r["kind"] == "pause" else f"drop {json.loads(r['action'] or '{}').get('value', '')}?"
            out.append(f"{r['play']}: {what} · approve in the play's Recommended changes")
    except Exception:
        pass
    return out

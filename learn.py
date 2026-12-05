"""What the results say, and what to change (sir, 29 Nov 2026: "a dashboard is supposed to help us learn and change
strategy, not just give numbers").

For each play: its funnel (found -> approved -> emailed -> replied -> positive -> meeting -> won), a verdict, where it
leaks, and which job titles, countries and senders got replies. Once a week the agent turns that into suggested
changes; you apply or ignore each one, and the play then shows how it did since the change.

Benchmarks are B2B cold-email practice: a reply rate of 1-5% is typical and 5%+ is good; a play is not judged before
30 emails, and a group (one job title, one country) not before 5.
"""
import json
from datetime import datetime, timedelta, timezone

MIN_EMAILS = 30
AUTO_KINDS = ("drop_role", "drop_country")  # safe changes the agent makes by itself; a pause stays with you
JUDGE_EMAILS = 20  # emails after a change before the agent judges it
MIN_GROUP = 5
GOOD_REPLY = 5.0
POOR_REPLY = 2.0
ANSWER_HOURS = 2
WEEK = 7
STEPS = (("found", "Found"), ("approved", "Approved by you"), ("emailed", "Emailed"), ("replied", "Replied"),
         ("positive", "Positive reply"), ("meeting", "Meeting or later"), ("won", "Won"))
LATER = ("meeting", "proposal", "negotiation", "won")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def init(db, run, identity):
    run(db, f"""CREATE TABLE IF NOT EXISTS pb_suggestions (
        id {identity} PRIMARY KEY, play TEXT NOT NULL, key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, text TEXT NOT NULL,
        action TEXT NOT NULL DEFAULT '{{}}', status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
        decided_at TEXT NOT NULL DEFAULT '', before_sent BIGINT NOT NULL DEFAULT 0, before_replied BIGINT NOT NULL DEFAULT 0)""")
    # Who made the change (you or the agent, sir 5 Dec) and, once judged, what the numbers said.
    import os
    for column in ("by_", "outcome"):
        if os.environ.get("DATABASE_URL"):
            run(db, f"ALTER TABLE pb_suggestions ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
        elif column not in [c[1] for c in run(db, "PRAGMA table_info(pb_suggestions)").fetchall()]:
            run(db, f"ALTER TABLE pb_suggestions ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")


def _rows(db, run, sql, args=()):
    try:
        return [dict(r) for r in run(db, sql, args).fetchall()]
    except Exception:
        return []


def _pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def _people(db, run, lead_plays):
    """Every lead on a play, with what happened to it."""
    import lead_fit
    import play_engine
    try:
        decisions = lead_fit.email_list(db, run)
    except Exception:
        decisions = {}
    brief = play_engine.briefs(db, run)
    sellers = {r["id"]: r["name"] for r in _rows(db, run, "SELECT id, name FROM pb_sellers")}
    first = {}
    for r in _rows(db, run, """SELECT g.lead_id, g.updated_at, q.sender FROM growth_items g LEFT JOIN outlook_queue q ON q.item_id=g.id
                               WHERE g.kind='outreach' AND g.channel='Email' AND g.label='First contact' AND g.state='done' AND g.lead_id IS NOT NULL"""):
        first.setdefault(r["lead_id"], r)
    replies = {}
    for r in _rows(db, run, "SELECT lead_id, kind, received_at FROM pb_replies WHERE bounce=0 AND lead_id IS NOT NULL"):
        replies.setdefault(r["lead_id"], []).append(r)
    stages = {r["lead_id"]: r["stage"] for r in _rows(db, run, "SELECT lead_id, stage FROM growth_leads")}
    answers = {}
    for r in _rows(db, run, "SELECT lead_id, sent_at FROM pb_answers ORDER BY sent_at"):
        answers.setdefault(r["lead_id"], []).append(str(r["sent_at"]))
    out = []
    for l in _rows(db, run, "SELECT id, company, contact_name, contact_title, country FROM leads"):
        code = lead_plays.get(str(l["id"])) or lead_plays.get(l["id"])
        if not code:
            continue
        sent = first.get(l["id"])
        got = replies.get(l["id"], [])
        roles = brief.get(code, {}).get("roles", [])
        title = str(l["contact_title"] or "").lower()
        role = next((r for r in roles if r and all(w in title for w in r.lower().split())), "Other job titles")
        sender = sent and sent["sender"] and int(sent["sender"]) > 1000 and sellers.get(int(sent["sender"]) - 1000)
        yes = min((str(r["received_at"]) for r in got if r["kind"] == "positive"), default="")
        answer = next((a for a in answers.get(l["id"], []) if yes and a > yes), "")
        try:
            hours = round((datetime.fromisoformat(answer.replace("Z", "+00:00")) - datetime.fromisoformat(yes.replace("Z", "+00:00"))).total_seconds() / 3600, 1) if answer else None
        except ValueError:
            hours = None
        out.append({"id": l["id"], "play": code, "role": role, "country": l["country"] or "Unknown",
                    "sender": (sender or "Main mailbox") if sent else "", "approved": decisions.get(lead_fit.person_key(l["company"], l["contact_name"])) == "approved",
                    "emailed": bool(sent), "sent_at": sent["updated_at"] if sent else "", "replied": bool(got),
                    "positive": any(r["kind"] == "positive" for r in got), "stage": stages.get(l["id"], "new"), "answer_hours": hours})
    return out


def _funnel(people):
    n = {"found": len(people), "approved": sum(p["approved"] or p["emailed"] for p in people), "emailed": sum(p["emailed"] for p in people),
         "replied": sum(p["replied"] and p["emailed"] for p in people), "positive": sum(p["positive"] for p in people),
         "meeting": sum(p["stage"] in LATER for p in people), "won": sum(p["stage"] == "won" for p in people)}
    steps, prev = [], None
    for key, label in STEPS:
        steps.append({"key": key, "label": label, "n": n[key], "rate": _pct(n[key], n[prev]) if prev else None})
        prev = key
    return n, steps


def _verdict(n):
    rate = _pct(n["replied"], n["emailed"])
    if n["emailed"] < MIN_EMAILS:
        return "early", f"Too early to tell: {n['emailed']} of {MIN_EMAILS} emails sent", rate
    if (rate or 0) >= GOOD_REPLY or _pct(n["positive"], n["emailed"]) >= 2:
        return "working", f"Working: {rate}% reply, above the 5% mark", rate
    if (rate or 0) < POOR_REPLY:
        return "not_working", f"Not working: {rate}% reply, below 2%", rate
    return "below", f"Below target: {rate}% reply, aim for 5%", rate


def _leak(n):
    """The weakest step, and what to change, once there is enough to judge."""
    if n["found"] >= 20 and n["approved"] < 0.4 * n["found"]:
        return "You reject most people it finds: the search brings the wrong people. Change its job titles or company words."
    if n["emailed"] >= MIN_EMAILS and (_pct(n["replied"], n["emailed"]) or 0) < POOR_REPLY:
        return "Emails go out but almost nobody replies: change the email's angle or the offer."
    if n["replied"] >= 5 and n["positive"] < 0.3 * n["replied"]:
        return "People reply but say no: the job titles or the offer don't fit them."
    if n["positive"] >= 5 and n["meeting"] < 0.4 * n["positive"]:
        return "Positive replies don't become meetings: answer within 2 hours and offer two times."
    return ""


def _groups(people, field):
    g = {}
    for p in people:
        if p["emailed"]:
            x = g.setdefault(p[field], {"name": p[field], "emailed": 0, "replied": 0, "positive": 0})
            x["emailed"] += 1
            x["replied"] += p["replied"]
            x["positive"] += p["positive"]
    rows = sorted(g.values(), key=lambda x: (-(x["emailed"] >= MIN_GROUP), -(x["replied"] / x["emailed"]), -x["emailed"]))
    for x in rows:
        x["rate"] = _pct(x["replied"], x["emailed"])
        x["enough"] = x["emailed"] >= MIN_GROUP
    return rows


def plays(db, run, lead_plays):
    """{code: {funnel, verdict, leak, by_role, by_country, by_sender}} for every play with anyone on it."""
    people = _people(db, run, lead_plays)
    out = {}
    for code in sorted({p["play"] for p in people}):
        mine = [p for p in people if p["play"] == code]
        n, steps = _funnel(mine)
        kind, text, rate = _verdict(n)
        times = sorted(p["answer_hours"] for p in mine if p["answer_hours"] is not None)
        n["answer_hours"] = times[len(times) // 2] if times else None
        n["answered"] = len(times)
        out[code] = {"n": n, "funnel": steps, "verdict": kind, "verdict_text": text, "reply_rate": rate, "leak": _leak(n) if kind != "early" else "",
                     "by_role": _groups(mine, "role"), "by_country": _groups(mine, "country"), "by_sender": _groups(mine, "sender")}
    return out, people


def _proposals(results, db, run):
    """Changes the numbers support. Each has a stable key so an ignored one does not come back."""
    import play_engine
    brief = play_engine.briefs(db, run)
    live = {r["code"]: r["status"] for r in _rows(db, run, "SELECT code, status FROM plays")}
    out = []
    working = sorted([(c, r) for c, r in results.items() if r["verdict"] == "working"], key=lambda x: -(x[1]["reply_rate"] or 0))
    for code, r in results.items():
        if live.get(code) != "live":
            continue
        n = r["n"]
        if r["verdict"] == "not_working" and n["emailed"] >= 2 * MIN_EMAILS and (r["reply_rate"] or 0) < 1:
            out.append((code, f"pause:{code}", "pause", f"Pause {code}: {n['emailed']} emails, {n['replied']} replies. Its searches go to plays that work.", {"type": "pause"}))
        for field, kind, key_name, list_key in (("by_role", "drop_role", "job title", "roles"), ("by_country", "drop_country", "country", "countries")):
            best = max((g["rate"] or 0 for g in r[field] if g["enough"]), default=0)
            current = brief.get(code, {}).get(list_key, [])
            for g in r[field]:
                if g["enough"] and g["replied"] == 0 and best >= GOOD_REPLY and g["name"] in current and len(current) > 1:
                    out.append((code, f"{kind}:{code}:{g['name'].lower()}", kind,
                                f"Stop looking for {g['name']} in {code}: {g['emailed']} emailed, no replies, while others reply at {best}%.", {"type": kind, "value": g["name"]}))
        if n["answered"] >= 3 and n["answer_hours"] > ANSWER_HOURS:
            out.append((code, f"speed:{code}:{datetime.now(timezone.utc).strftime('%G-%V')}", "speed",
                        f"A yes waits {n['answer_hours']:g} hours for an answer here (typical of the last {n['answered']}). Answer within {ANSWER_HOURS} hours and offer two times: speed is where most deals are lost.", {"type": "note"}))
        if r["verdict"] in ("not_working", "below") and working and working[0][0] != code:
            top = working[0]
            why = r["leak"] or f"{r['reply_rate']}% reply after {n['emailed']} emails, under the {GOOD_REPLY:g}% mark."
            out.append((code, f"angle:{code}:{top[0]}", "angle", f"{why} {top[0]} gets {top[1]['reply_rate']}% replies; try its email angle in {code}'s first email.", {"type": "note"}))
        elif r["leak"]:
            out.append((code, f"leak:{code}:{r['leak'][:30]}", "leak", r["leak"], {"type": "note"}))
    return out


def refresh(db, run, lead_plays):
    """The weekly review: new suggestions are added; ones you applied or ignored stay decided."""
    results, _ = plays(db, run, lead_plays)
    have = {r["key"] for r in _rows(db, run, "SELECT key FROM pb_suggestions")}
    added = 0
    for code, key, kind, text, action in _proposals(results, db, run):
        if key not in have:
            run(db, "INSERT INTO pb_suggestions (play, key, kind, text, action, created_at) VALUES (?, ?, ?, ?, ?, ?)", (code, key, kind, text, json.dumps(action), stamp()))
            added += 1
    return added


def weekly(api):
    """Once a week (the first tick after seven days)."""
    import playbook
    from contextlib import closing
    with closing(api.connect()) as db, db:
        row = api.run(db, "SELECT last FROM pb_ticks WHERE name='learn'").fetchone()
        if row and datetime.fromisoformat(row["last"]) > datetime.now(timezone.utc) - timedelta(days=WEEK):
            return 0
        lead_plays = playbook.play_links(db, api.run)["lead_plays"]
        judge(db, api.run, lead_plays)
        added = refresh(db, api.run, lead_plays)
        auto_apply(db, api.run, lead_plays)
        if row:
            api.run(db, "UPDATE pb_ticks SET last=? WHERE name='learn'", (stamp(),))
        else:
            api.run(db, "INSERT INTO pb_ticks (name, last) VALUES ('learn', ?)", (stamp(),))
        return added


def decide(db, run, sid, op, lead_plays, by="you"):
    """Apply (the change is made to the play), ignore, or undo a change that was applied."""
    import play_engine
    import playbook
    row = run(db, "SELECT * FROM pb_suggestions WHERE id=?", (sid,)).fetchone()
    if not row:
        raise LookupError("Suggestion not found.")
    if op == "undo":
        return undo(db, run, row)
    if row["status"] != "open":
        raise ValueError("This suggestion was already decided.")
    if op not in ("apply", "ignore"):
        raise ValueError("Choose apply or ignore.")
    if op == "apply":
        action = json.loads(row["action"] or "{}")
        if action.get("type") == "pause":
            playbook.set_status(db, run, row["play"], "paused")
        elif action.get("type") in ("drop_role", "drop_country"):
            key = "roles" if action["type"] == "drop_role" else "countries"
            current = play_engine.briefs(db, run).get(row["play"], {}).get(key, [])
            play_engine.save_brief(db, run, row["play"], {key: [x for x in current if x.lower() != str(action.get("value", "")).lower()]})
    results, _ = plays(db, run, lead_plays)
    n = results.get(row["play"], {}).get("n", {})
    run(db, "UPDATE pb_suggestions SET status=?, decided_at=?, before_sent=?, before_replied=?, by_=? WHERE id=?",
        ("applied" if op == "apply" else "ignored", stamp(), n.get("emailed", 0), n.get("replied", 0), by, sid))
    return {"status": "applied" if op == "apply" else "ignored"}


def undo(db, run, row, why=""):
    """Put a dropped job title or country back in the play's brief (sir, 5 Dec: every change the agent makes can be undone)."""
    import play_engine
    if row["status"] != "applied":
        raise ValueError("Only a change that was made can be undone.")
    action = json.loads(row["action"] or "{}")
    if action.get("type") not in AUTO_KINDS:
        raise ValueError("Only a dropped job title or country can be undone here.")
    key = "roles" if action["type"] == "drop_role" else "countries"
    current = play_engine.briefs(db, run).get(row["play"], {}).get(key, [])
    value = str(action.get("value", ""))
    if value and value.lower() not in [x.lower() for x in current]:
        play_engine.save_brief(db, run, row["play"], {key: current + [value]})
    run(db, "UPDATE pb_suggestions SET status='undone', outcome=? WHERE id=?", (why or f"Undone by you {stamp()[:10]}", row["id"]))
    return {"status": "undone"}


def auto_apply(db, run, lead_plays):
    """The agent makes the safe changes itself (sir, 2 Dec: "take decisions"); a pause waits for you."""
    done = 0
    for r in _rows(db, run, "SELECT id, kind FROM pb_suggestions WHERE status='open' ORDER BY id"):
        if r["kind"] in AUTO_KINDS:
            decide(db, run, r["id"], "apply", lead_plays, by="agent")
            done += 1
    return done


def judge(db, run, lead_plays):
    """A change the agent made is judged once JUDGE_EMAILS more emails are out: replies fell, it is undone; otherwise kept."""
    results, people = plays(db, run, lead_plays)
    changed = 0
    for s in _rows(db, run, "SELECT * FROM pb_suggestions WHERE status='applied' AND by_='agent' AND outcome=''"):
        after = [p for p in people if p["play"] == s["play"] and p["emailed"] and str(p["sent_at"]) > s["decided_at"]]
        if len(after) < JUDGE_EMAILS:
            continue
        before, now = _pct(s["before_replied"], s["before_sent"]) or 0, _pct(sum(p["replied"] for p in after), len(after)) or 0
        if now < before:
            undo(db, run, s, f"Undone by the agent: replies fell from {before}% to {now}% in {len(after)} emails")
        else:
            run(db, "UPDATE pb_suggestions SET outcome=? WHERE id=?", (f"Kept: replies {before}% before, {now}% in {len(after)} emails since", s["id"]))
        changed += 1
    return changed


def summary(db, run, lead_plays):
    """For the app: each play's results, open suggestions, and applied ones with how the play did since."""
    results, people = plays(db, run, lead_plays)
    sugg = []
    for s in _rows(db, run, "SELECT * FROM pb_suggestions WHERE status<>'ignored' ORDER BY id DESC LIMIT 40"):
        item = {k: s[k] for k in ("id", "play", "kind", "text", "status", "created_at", "decided_at", "by_", "outcome")}
        item["action"] = json.loads(s["action"] or "{}").get("type", "note")
        if s["status"] in ("applied", "undone"):
            after = [p for p in people if p["play"] == s["play"] and p["emailed"] and str(p["sent_at"]) > s["decided_at"]]
            item["before"] = _pct(s["before_replied"], s["before_sent"])
            item["after_sent"] = len(after)
            item["after"] = _pct(sum(p["replied"] for p in after), len(after))
        sugg.append(item)
    return {"plays": results, "suggestions": sugg, "min_emails": MIN_EMAILS, "good_reply": GOOD_REPLY}

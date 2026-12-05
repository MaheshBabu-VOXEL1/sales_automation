"""The daily goal check (sir, 5 Dec): every morning the agent compares each running play with its goals for the day
before, says why it fell short, fixes what it can by itself and puts the rest in Needs you.

Goals per play:
  People found a day   the play's "Leads per search" (the Usual share when not set)
  Reply rate           5% once 30 emails are out (learn.py: 1-5% is typical, 5%+ good)
  Meetings a month     2

What it does by itself: a search that found too few is run again today (the search widens its own words). What only a
person can fix goes to Needs you: a search stopped by a limit, the same play short three days running, emails with
almost no replies, and people who answered yes but have no meeting yet.
"""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

REPLY_GOAL = 5.0
REPLY_POOR = 2.0
MIN_EMAILS = 30
POOR_EMAILS = 60      # this many emails below REPLY_POOR: a person looks at the message
MEETINGS_GOAL = 2
CHECK_AFTER_UTC = 3   # 03:30 UTC is 09:00 in India: the morning report on the day before
SHORT_DAYS = 3        # short this many days running: the play's brief needs a person
LATER = ("meeting", "proposal", "negotiation", "won")


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS pb_goal_check (
        day TEXT NOT NULL, code TEXT NOT NULL, result TEXT NOT NULL DEFAULT '{}', PRIMARY KEY (day, code))""")


def _found_goal(play, rot):
    return int(play.get("per_search") or rot.get("each_of", {}).get(play["code"]) or rot.get("each") or 5)


def judge(db, run, day, now):
    """Each running play's results for `day` (a UTC date) against its goals: {code: {...}}."""
    import play_engine
    import playbook
    rot = play_engine.rotation(db, run, day)
    links = playbook.play_links(db, run)
    stats, lead_plays = links.get("play_stats", {}), links.get("lead_plays", {})
    iso = day.isoformat()
    month = iso[:7]
    errors = {r["name"][len("err:search:"):]: r["last"] for r in run(db, "SELECT name, last FROM pb_ticks WHERE name LIKE ?", ("err:search:%",)).fetchall()}
    stage = {r["lead_id"]: (r["stage"], r["updated_at"] or "") for r in run(db, "SELECT lead_id, stage, updated_at FROM growth_leads").fetchall()}
    yes = {}
    two_days = (now - timedelta(days=2)).isoformat()
    for r in run(db, "SELECT DISTINCT lead_id FROM pb_replies WHERE kind='positive' AND bounce=0 AND lead_id IS NOT NULL AND received_at<?", (two_days,)).fetchall():
        if stage.get(r["lead_id"], ("", ""))[0] not in LATER:
            yes.setdefault(lead_plays.get(r["lead_id"]), []).append(r["lead_id"])
    earlier = {}
    for r in run(db, "SELECT day, code, result FROM pb_goal_check WHERE day<? ORDER BY day DESC", (iso,)).fetchall():
        earlier.setdefault(r["code"], []).append(json.loads(r["result"]))
    out = {}
    for p in playbook._play_rows(db, run):
        if p["status"] != "live":
            continue
        code, st = p["code"], stats.get(p["code"], {})
        runs = run(db, "SELECT COALESCE(SUM(found), 0) AS n, COUNT(*) AS k FROM pb_search_runs WHERE play=? AND at LIKE ?", (code, iso + "%")).fetchone()
        err = errors.get(code, "")
        err_text = err[26:].strip() if err[:10] == iso else ""  # "2026-12-04T10:43:37+00:00 BudgetBlocked: ..."
        goal = _found_goal(p, rot)
        found, searched = int(runs["n"]), int(runs["k"])
        sent, replies = int(st.get("sent") or 0), int(st.get("replies") or 0)
        rate = round(100 * replies / sent, 1) if sent else 0.0
        meetings = sum(1 for lid, c in lead_plays.items() if c == code and stage.get(lid, ("", ""))[0] in LATER and stage[lid][1][:7] == month)
        issues = []
        if err_text:
            reason = err_text.split(": ", 1)[-1]
            issues.append({"what": f"Found {found} of {goal}", "why": f"The search stopped: {reason}", "fix": "", "you": True})
        elif searched and found < goal / 2:
            short = 1 + next((i for i, e in enumerate(earlier.get(code, [])) if not e.get("short")), len(earlier.get(code, [])))
            you = short >= SHORT_DAYS
            issues.append({"what": f"Found {found} of {goal}", "why": "The search words found few new companies" + (f", {short} days running" if short > 1 else ""),
                           "fix": "" if you else "Searching again today; the search widens its own words", "you": you,
                           **({"ask": "Add words or countries to the play's brief"} if you else {})})
        if sent >= MIN_EMAILS and rate < REPLY_POOR:
            you = sent >= POOR_EMAILS
            issues.append({"what": f"{rate}% replies from {sent} emails", "why": f"The goal is {REPLY_GOAL:g}%; the subject tests keep running",
                           "fix": "" if you else "New subject lines are being tested", "you": you,
                           **({"ask": "Look at the play's message and offer"} if you else {})})
        if yes.get(code):
            n = len(yes[code])
            issues.append({"what": f"{n} {'person' if n == 1 else 'people'} said yes, no meeting yet", "why": "They answered positively more than 2 days ago",
                           "fix": "", "you": True, "ask": "Call or reply to book the meeting"})
        out[code] = {"found": found, "found_goal": goal, "searched": searched, "sent": sent, "reply_rate": rate, "reply_goal": REPLY_GOAL,
                     "meetings": meetings, "meetings_goal": MEETINGS_GOAL, "issues": issues,
                     "short": any(i["what"].startswith("Found") for i in issues), "on_track": not issues}
    return out


def check(server, now=None):
    """Once a day, the morning after: judge yesterday, run a short search again, keep the result for the app."""
    now = now or datetime.now(timezone.utc)
    if (now.hour, now.minute) < (CHECK_AFTER_UTC, 30):
        return None
    day = now.date() - timedelta(days=1)
    with closing(server.connect()) as db, db:
        init(db, server.run)
        if server.run(db, "SELECT 1 FROM pb_goal_check WHERE day=? LIMIT 1", (day.isoformat(),)).fetchone():
            return None
        if server.run(db, "SELECT 1 FROM pb_ticks WHERE name='goal_check' AND last>=?", (now.date().isoformat(),)).fetchone():
            return None  # already judged today (no play was running)
        server.run(db, "INSERT INTO pb_ticks (name, last) VALUES ('goal_check', ?) ON CONFLICT(name) DO UPDATE SET last=excluded.last", (now.isoformat(),))
        result = judge(db, server.run, day, now)
        for code, r in result.items():
            server.run(db, "INSERT INTO pb_goal_check (day, code, result) VALUES (?, ?, ?) ON CONFLICT(day, code) DO UPDATE SET result=excluded.result",
                       (day.isoformat(), code, json.dumps(r)))
            if any(i["fix"].startswith("Searching again") for i in r["issues"]):
                server.run(db, "INSERT INTO pb_search_now (code, at) VALUES (?, ?) ON CONFLICT(code) DO NOTHING", (code, now.isoformat()))
    return result


def latest(db, run):
    """The newest day's check, for the Plays page and Needs you: {"day": ..., "plays": {code: {...}}}."""
    try:
        init(db, run)
        row = run(db, "SELECT MAX(day) AS day FROM pb_goal_check").fetchone()
        if not row or not row["day"]:
            return {"day": "", "plays": {}}
        rows = run(db, "SELECT code, result FROM pb_goal_check WHERE day=?", (row["day"],)).fetchall()
        return {"day": row["day"], "plays": {r["code"]: json.loads(r["result"]) for r in rows}}
    except Exception:
        return {"day": "", "plays": {}}


def needs_you(db, run):
    """One Needs-you line per thing only a person can fix, from the newest check."""
    g = latest(db, run)
    return [f"{code}: {i['what']} · {i.get('ask') or i['why']}" for code, r in sorted(g["plays"].items()) for i in r["issues"] if i["you"]]

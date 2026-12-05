"""What the app did today, as counts only (no names, emails or text), so its running can be checked without signing in
(sir, 3 Dec: "stop lying, check yourself"). Served at /api/status."""
import os
import re
from datetime import datetime, timezone

_EMAIL = re.compile(r"\S+@\S+")


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def step_failed(db, run, name, exc):
    """The background step's last failure, kept (one row per step) so the status shows what stopped."""
    text = _EMAIL.sub("[email]", f"{type(exc).__name__}: {exc}")[:200]
    run(db, "DELETE FROM pb_ticks WHERE name=?", ("err:" + name,))
    run(db, "INSERT INTO pb_ticks (name, last) VALUES (?, ?)", ("err:" + name, stamp() + " " + text))


def step_ok(db, run, name):
    """The step ran again without failing: its old error leaves the status, so it shows only what is broken now."""
    run(db, "DELETE FROM pb_ticks WHERE name=?", ("err:" + name,))


def status(connect, run):
    """connect: each read on its own connection, so one failed read (a missing table on Postgres) cannot stop the rest."""
    from contextlib import closing
    today = datetime.now(timezone.utc).date().isoformat()

    def n(sql, args=()):
        try:
            with closing(connect()) as c:
                return run(c, sql, args).fetchone()["n"]
        except Exception:
            return None

    with closing(connect()) as db:
        return _rest(db, run, n, today)


def _rest(db, run, n, today):
    def last(name):
        try:
            r = run(db, "SELECT last FROM pb_ticks WHERE name=?", (name,)).fetchone()
            return r["last"] if r else ""
        except Exception:
            return ""

    try:
        hb = run(db, "SELECT last_tick, last_error, last_error_at FROM worker_heartbeat WHERE name='rhythm'").fetchone()
        heartbeat = {"last_tick": hb["last_tick"], "last_error_at": hb["last_error_at"], "last_error": _EMAIL.sub("[email]", hb["last_error"] or "")[:300]} if hb else {}
    except Exception:
        heartbeat = {}
    try:
        errors = {r["name"][4:]: r["last"] for r in run(db, "SELECT name, last FROM pb_ticks WHERE name LIKE 'err:%'").fetchall()}
    except Exception:
        errors = {}
    try:
        import autonomy
        blockers = [re.sub(r"^[^:]+: ", "Seller: ", b) for b in autonomy.blockers(db, run)]
    except Exception as exc:
        blockers = [f"blockers failed: {type(exc).__name__}"]
    try:
        import server
        st = server.budget_status(db, {"apollo": 0, "brave": 0, "gemini": 0})
        budget = {k: {"used": st["used"].get(k, 0) + st["held"].get(k, 0), "limit": st["limits"].get(k, 0)} for k in ("apollo", "brave", "gemini")}
        budget["gemini_by"] = {r["operation"]: r["n"] for r in run(db, "SELECT operation, COUNT(*) AS n FROM provider_usage WHERE provider='gemini' AND month=? GROUP BY operation ORDER BY n DESC", (st["month"],)).fetchall()}
    except Exception as exc:
        budget = {"failed": type(exc).__name__}
    try:
        import events_agent
        events = {**events_agent.status(db, run), "upcoming": run(db, "SELECT COUNT(*) AS n FROM pb_events WHERE status IN ('suggested','planned','budget','booked') AND COALESCE(ends_on, starts_on, '9') >= ?", (today,)).fetchone()["n"]}
    except Exception as exc:
        events = {"failed": type(exc).__name__}
    try:
        import daily_leads
        search_on = daily_leads.config(db, run)["enabled"]
    except Exception:
        search_on = None
    return {
        "now": stamp(), "commit": os.environ.get("VERCEL_GIT_COMMIT_SHA", "")[:7], "heartbeat": heartbeat,
        "plays": {"live": n("SELECT COUNT(*) AS n FROM plays WHERE status='live'"), "draft": n("SELECT COUNT(*) AS n FROM plays WHERE status='draft'")},
        "search": {"on": search_on, "last_auto": last("search_next"), "runs_today": n("SELECT COUNT(*) AS n FROM pb_search_runs WHERE at>=?", (today,)),
                   "found_today": n("SELECT COALESCE(SUM(found), 0) AS n FROM pb_search_runs WHERE at>=?", (today,)),
                   "with_email_today": n("SELECT COALESCE(SUM(with_email), 0) AS n FROM pb_search_runs WHERE at>=?", (today,)),
                   "flagged": n("SELECT COUNT(*) AS n FROM pb_search_now")},
        "leads": {"new_today": n("SELECT COUNT(*) AS n FROM leads WHERE discovered_at>=?", (today,)),
                  "to_review": n("SELECT COUNT(*) AS n FROM leads WHERE review_decision='active'"),
                  "approved_today": n("SELECT COUNT(*) AS n FROM growth_events WHERE event='review' AND created_at>=? AND detail LIKE '%approved%'", (today,))},
        "emails": {"drafted_today": n("SELECT COUNT(*) AS n FROM growth_items WHERE kind='outreach' AND channel='Email' AND created_at>=?", (today,)),
                   "pending": n("SELECT COUNT(*) AS n FROM growth_items WHERE kind='outreach' AND channel='Email' AND state='pending'"),
                   "approved_unqueued": n("SELECT COUNT(*) AS n FROM growth_items WHERE kind='outreach' AND channel='Email' AND state='approved'"),
                   "queued": n("SELECT COUNT(*) AS n FROM outlook_queue WHERE state='queued'"),
                   "sent_today": n("SELECT COUNT(*) AS n FROM outlook_queue WHERE state='accepted' AND attempted_at>=?", (today,)),
                   "blocked": n("SELECT COUNT(*) AS n FROM pb_send_block")},
        "budget": budget, "events": events, "blockers": blockers, "goals": goals(db, run), "brave_today": brave_today(db, run, today), "step_errors": errors, "waiting_why": waiting_why(db, run),
        "runs_today": runs_today(db, run, today), "sending": sending(db, run, today),
    }


def sending(db, run, today):
    """Per sending mailbox (no addresses): its state, today's cap, sent today, what is queued and why it waits."""
    try:
        import sellers
        out = {}
        owns = {}
        for code, sid in sellers.play_sellers(db, run).items():
            owns.setdefault(sellers.account_of(sid), []).append(code)
        rows = {r["id"]: dict(r) for r in run(db, "SELECT * FROM pb_sellers").fetchall()}
        accts = {r["sender"] for r in run(db, "SELECT DISTINCT sender FROM outlook_queue").fetchall()} | {sellers.account_of(i) for i in rows}
        for a in sorted(accts):
            sel = rows.get(a - sellers.ACCOUNT_BASE)
            q = run(db, "SELECT state, result, attempted_at FROM outlook_queue WHERE sender=?", (a,)).fetchall()
            why = {}
            for r in q:
                if r["state"] == "queued":
                    k = _EMAIL.sub("[email]", (r["result"] or "")[:90]) or "-"
                    why[k] = why.get(k, 0) + 1
            out[str(a)] = {"plays": owns.get(a, []), "state": sel["state"] if sel else "main", "ready_at": (sel or {}).get("ready_at", ""),
                           "cap_today": sellers.cap_today(sel) if sel else None,
                           "sent_today": sum(1 for r in q if r["state"] == "accepted" and str(r["attempted_at"]) >= today),
                           "sent_all": sum(1 for r in q if r["state"] == "accepted"), "queued": sum(why.values()), "queued_why": why,
                           "states": {st: sum(1 for r in q if r["state"] == st) for st in {r["state"] for r in q}}}
        return out
    except Exception as exc:
        return {"failed": f"{type(exc).__name__}: {exc}"[:200]}


def brave_today(db, run, today):
    """Every search started today: which job, its state, and the Brave requests it counts against today's share (a run
    still "reserved" long after it started was cut off and holds its whole estimate)."""
    import json
    try:
        out = []
        for r in run(db, "SELECT service, status, estimate_json, actual_json, started_at FROM search_runs WHERE started_at>=? ORDER BY started_at", (today,)).fetchall():
            data = r["actual_json"] if r["status"] in ("completed", "failed") else r["estimate_json"]
            out.append({"job": r["service"], "status": r["status"], "brave": int(json.loads(data or "{}").get("brave", 0)), "at": str(r["started_at"])[11:16]})
        return out
    except Exception as exc:
        return [{"failed": type(exc).__name__}]


def goals(db, run):
    """The newest daily goal check, counts and reasons only."""
    try:
        g = __import__("goals").latest(db, run)
        return {"day": g["day"], "plays": {c: {"found": r["found"], "found_goal": r["found_goal"], "reply_rate": r["reply_rate"], "meetings": r["meetings"],
                                               "issues": [f"{i['what']}: {i['why']}" for i in r["issues"]]} for c, r in g["plays"].items()}}
    except Exception as exc:
        return {"failed": type(exc).__name__}


def waiting_why(db, run):
    """Why each lead still in To review was not approved by the agent (the same checks as playbook.agent_approves_leads)."""
    try:
        import growth
        import lead_fit
        import playbook
        decided = lead_fit.email_list(db, run)
        verdicts = {r["person"]: r["fit"] for r in run(db, "SELECT person, MAX(fit) AS fit FROM lead_fit WHERE offering<>? GROUP BY person", (lead_fit.FAILED,)).fetchall()}
        kinds = {k: v["type"] for k, v in lead_fit.types(db, run).items()}
        rivals = playbook.competitors(db, run)
        out = {}
        for r in run(db, "SELECT company, contact_name, email, email_check, review_reason FROM leads WHERE review_decision='active'").fetchall():
            person = lead_fit.person_key(r["company"], r["contact_name"])
            kind = kinds.get(lead_fit.company_of(person))
            why = ("decided" if person in decided else "partner" if (r["review_reason"] or "") == "partner"
                   else "no email" if not (r["email"] or "").strip() else f"email {r['email_check'] or 'unchecked'}" if r["email_check"] != "verified"
                   else "no fit check yet" if person not in verdicts else "not a fit" if not verdicts[person]
                   else "no full name" if not growth.full_name(r["contact_name"]) else "type not set" if kind is None
                   else f"type {kind}" if kind in ("none", "competitor") else "competitor" if playbook.is_competitor(db, run, r["company"], rivals)
                   else "client" if playbook.is_client_company(db, run, r["company"], r["email"] or "") else "should be approved")
            out[why] = out.get(why, 0) + 1
        return out
    except Exception as exc:
        return {"failed": f"{type(exc).__name__}"}


def runs_today(db, run, today):
    """Each search today: the play, what each step found, and its note (search words only, no people)."""
    import json
    try:
        return [{"play": r["play"], "at": r["at"][11:16], "found": r["found"], "with_email": r["with_email"],
                 "steps": [(str(x.get("label", ""))[:60], x.get("found")) for x in json.loads(r["steps"] or "[]")][:8], "note": (r["note"] or "")[:200]}
                for r in run(db, "SELECT play, at, found, with_email, steps, note FROM pb_search_runs WHERE at>=? ORDER BY at", (today,)).fetchall()]
    except Exception as exc:
        return [f"failed: {type(exc).__name__}"]

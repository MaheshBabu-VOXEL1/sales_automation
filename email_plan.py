"""What each email will really look like and when it really goes out (sir, 30 Nov: "I did not see the signature";
"the date shows Sunday 29th 10 a.m., I approved it Monday 30th 9 p.m.").

The draft screen used to show the text the writer made and the day it was drafted. What goes out is that text with the
sender's signature put under "Kind regards," (outlook.with_signature), as a plain-text email, at the first working hour
in the recipient's own time zone (playbook.can_send_now). This module works both out the same way the sender does, so the
draft shows exactly what will be sent and from when.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
CITY = {"Asia/Kolkata": "India", "Asia/Riyadh": "Riyadh", "Asia/Dubai": "Dubai", "Asia/Qatar": "Doha", "Asia/Kuwait": "Kuwait",
        "Asia/Muscat": "Muscat", "Asia/Bahrain": "Bahrain", "Asia/Singapore": "Singapore", "Europe/London": "London",
        "America/New_York": "New York", "Europe/Berlin": "Berlin"}


def next_slot(sr, zone, after):
    """The first moment at or after `after` (UTC) when the sender may send to `zone`, or None within 21 days."""
    import playbook
    tz = ZoneInfo(zone)
    at = after.astimezone(tz)
    if playbook.can_send_now(sr, zone, at):
        return at.astimezone(timezone.utc)
    at = at.replace(minute=0, second=0, microsecond=0)
    for _ in range(21 * 24):
        at += timedelta(hours=1)
        if playbook.can_send_now(sr, zone, at):
            return at.astimezone(timezone.utc)
    return None


def _label(at_utc, zone):
    local, ist = at_utc.astimezone(ZoneInfo(zone)), at_utc.astimezone(IST)
    day = lambda d: d.strftime("%a %d %b").replace(" 0", " ")
    time = lambda d: d.strftime("%H:%M")
    if zone == "Asia/Kolkata":
        return f"{day(ist)}, {time(ist)} IST"
    return f"{day(local)}, {time(local)} {CITY.get(zone, zone)} time ({day(ist) + ', ' if day(ist) != day(local) else ''}{time(ist)} IST)"


def _parts(at_utc, zone):
    """The pieces the date tile shows: weekday, day, month, their time and city, and the time in India."""
    local, ist = at_utc.astimezone(ZoneInfo(zone)), at_utc.astimezone(IST)
    clock = lambda d: d.strftime("%I:%M %p").lstrip("0")
    return {"weekday": local.strftime("%a"), "day": str(local.day), "month": local.strftime("%b"), "time": clock(local),
            "city": "" if zone == "Asia/Kolkata" else CITY.get(zone, zone), "ist": "" if zone == "Asia/Kolkata" else clock(ist) + (" " + ist.strftime("%a") if ist.date() != local.date() else "")}


def _signed_by(body):
    """The name under "Kind regards," in an email already handed to Outlook."""
    after = body.split("Kind regards,")[-1].strip().splitlines() if "Kind regards," in body else []
    return after[0].strip("* ") if after else ""


def _start(history):
    """The sending state the queue starts from: each mailbox's last send, sends per mailbox and day, sends per company."""
    last = {k: max(v) for k, v in history.items() if k != "domains" and v}
    per_day = {}
    for k, v in history.items():
        if k != "domains":
            for t in v:
                per_day[(k, t.date())] = per_day.get((k, t.date()), 0) + 1
    return {"last": last, "per_day": per_day, "domains": list(history.get("domains", []))}


def _copy(state):
    return {"last": dict(state["last"]), "per_day": dict(state["per_day"]), "domains": list(state["domains"])}


def _place(sr, jobs, state, caps, now):
    """Each job's real send time, the way the sender works through the queue (sir, 1 Dec: "all dates and times are shit":
    every email showed the current minute). Per mailbox, in queue order: the recipient's working hours, the mailbox's
    daily limit (UTC day, as the sender counts it), a few minutes between two emails, and one email a week to a company.
    jobs: [{key, sender, zone, recipient, gap}]; state: from _start (changed as jobs are placed); caps(sender, date) -> that
    day's limit. Returns {key: UTC datetime or None}."""
    import outlook
    last, per_day, domains = state["last"], state["per_day"], state["domains"]
    out = {}
    for j in jobs:
        domain = str(j["recipient"] or "").rsplit("@", 1)[-1].strip().lower()
        held = j.get("lead") and domain and domain not in outlook.FREE_MAIL_DOMAINS
        t = max(now, last[j["sender"]] + timedelta(minutes=j["gap"])) if j["sender"] in last else now
        for _ in range(400):
            t = next_slot(sr, j["zone"], t)
            if t is None:
                break
            cap = caps(j["sender"], t.date())
            if cap <= 0 and caps(j["sender"], (t + timedelta(days=60)).date()) <= 0:
                t = None  # the mailbox is not sending (warming up or paused)
                break
            if per_day.get((j["sender"], t.date()), 0) >= cap:
                t = datetime.combine(t.date() + timedelta(days=1), datetime.min.time(), timezone.utc)
                continue
            if held:
                other = [x for d, r, x in domains if d == domain and r != str(j["recipient"]).lower() and x > t - timedelta(days=7)]
                if other:
                    t = max(other) + timedelta(days=7)
                    continue
            break
        out[j["key"]] = t
        if t is not None:
            last[j["sender"]] = t
            per_day[(j["sender"], t.date())] = per_day.get((j["sender"], t.date()), 0) + 1
            if domain:
                domains.append((domain, str(j["recipient"]).lower(), t))
    return out


def plans(db, run, now=None):
    """{item_id: {"body": the email as it will be sent, "when": words, "at": UTC ISO or "", "zone": tz}} for every email to
    a lead or client that is waiting, approved, queued or sent."""
    import outlook
    import playbook
    import sellers
    now = now or datetime.now(timezone.utc)
    try:
        sr = playbook.send_rules(db, run)
    except Exception:
        sr = None
    try:
        queued = {r["item_id"]: dict(r) for r in run(db, "SELECT id, item_id, body, timezone, state, attempted_at, created_at, sender, recipient, result FROM outlook_queue WHERE item_id IS NOT NULL").fetchall()}
    except Exception:
        queued = {}
    rows = run(db, """SELECT g.id, g.lead_id, g.body, g.state, g.updated_at, l.country, l.email FROM growth_items g LEFT JOIN leads l ON l.id=g.lead_id
                      WHERE g.kind='outreach' AND g.channel='Email' AND g.state IN ('pending', 'approved', 'done') AND g.body<>''""").fetchall()
    rows = [dict(r) for r in rows]
    seller_of = sellers.sellers_for_leads(db, run, [r["lead_id"] for r in rows if r["lead_id"] is not None])
    rule_rows, sig_of, out = playbook.rules(db, run), {}, {}
    try:
        blocked = {r["item_id"]: r["reason"] for r in run(db, "SELECT item_id, reason FROM pb_send_block").fetchall()}
    except Exception:
        blocked = {}
    try:
        beat = run(db, "SELECT last_tick FROM worker_heartbeat WHERE name='rhythm'").fetchone()
        last_run = datetime.fromisoformat(str(beat["last_tick"]).replace("Z", "+00:00")) if beat and beat["last_tick"] else None
    except Exception:
        last_run = None
    stopped = bool(last_run and now - last_run > timedelta(minutes=10))
    def sig(seller):
        key = seller["id"] if seller else 0
        if key not in sig_of:
            sig_of[key] = playbook.signature_block(db, run, seller, rule_rows)
        return sig_of[key]
    jobs, waiting = [], []
    for r in rows:
        q = queued.get(r["id"])
        country, recipient = r["country"], r["email"]
        if r["lead_id"] is None:
            client = playbook.client_recipient(db, run, r["id"])
            country, recipient = (client or {}).get("country"), (client or {}).get("email")
        if q and q["state"] in ("accepted", "sending", "uncertain"):
            body, zone = q["body"], q["timezone"]  # already handed to Outlook: exactly what went
            seller = None
        else:
            seller = seller_of.get(r["lead_id"]) if r["lead_id"] is not None else sellers.default_seller(db, run)
            body = outlook.with_signature(db, run, r["body"], seller, sig(seller))
            zone = (q or {}).get("timezone") if q and q["state"] == "queued" else playbook.COUNTRY_TZ.get(str(country or "").strip().lower(), "")
        plan = {"body": body, "zone": zone, "at": "", "when": "", "status": "", "tile": None,
                "from": (seller or {}).get("name") or _signed_by(body)}
        if r["state"] == "done":
            sent = (q or {}).get("attempted_at") or r["updated_at"]
            plan["status"] = "Sent"
            try:
                sent_at = datetime.fromisoformat(str(sent).replace("Z", "+00:00")).astimezone(timezone.utc)
                plan["when"], plan["tile"] = "Sent " + _label(sent_at, zone or "Asia/Kolkata"), _parts(sent_at, zone or "Asia/Kolkata")
            except ValueError:
                plan["when"] = "Sent"
        elif not zone:
            plan["status"] = "No send time"
            plan["when"] = "Send time unknown: add the lead's country, so it goes out in their working hours"
        elif sr is None:
            plan["when"] = ""
        elif q and q["state"] in ("accepted", "sending", "uncertain"):
            plan["status"] = "Sent"
        elif not seller and not (q and q["state"] == "queued"):
            plan["status"] = "No sender"
            plan["when"] = "Waits: give its play to someone on the Sales team"
        elif r["state"] == "approved" and not q and blocked.get(r["id"]):
            plan["status"] = "Not sent"
            plan["when"] = "Not sent: " + blocked[r["id"]]
        elif q and q["state"] in ("cancelled",) and r["state"] == "approved":
            plan["status"] = "Not sent"
            plan["when"] = "Not sent: " + (q.get("result") or "it was taken out of the queue")
        else:
            # Queued first (in queue order), then approved, then drafts as if approved now: the order the sender takes them.
            order = (0, str(q["created_at"])) if q and q["state"] == "queued" else (1, str(r["updated_at"])) if r["state"] == "approved" else (2, str(r["id"]).zfill(12))
            sender = int(q["sender"]) if q and q["state"] == "queued" and q.get("sender") else sellers.account_of(seller["id"])
            (jobs if r["state"] == "approved" else waiting).append({"key": r["id"], "sender": sender, "zone": zone, "recipient": recipient, "lead": r["lead_id"] is not None,
                                                                   "gap": outlook.gap_minutes(q["id"] if q and q["state"] == "queued" else r["id"]), "order": order})
        out[r["id"]] = plan
    if sr is not None and (jobs or waiting):
        hist = {"domains": []}
        try:
            for h in run(db, """SELECT sender, recipient, attempted_at FROM outlook_queue WHERE state IN ('accepted', 'sending', 'uncertain')
                                AND attempted_at IS NOT NULL AND attempted_at>=?""", ((now - timedelta(days=8)).isoformat(),)).fetchall():
                at = datetime.fromisoformat(str(h["attempted_at"]).replace("Z", "+00:00")).astimezone(timezone.utc)
                hist.setdefault(int(h["sender"] or 1), []).append(at)
                hist["domains"].append((str(h["recipient"] or "").rsplit("@", 1)[-1].lower(), str(h["recipient"] or "").lower(), at))
        except Exception:
            pass
        people = {}

        def caps(sender, day):
            if sender not in people:
                people[sender] = sellers.get(db, run, sellers.seller_of_account(sender)) if sender > sellers.ACCOUNT_BASE else None
            return sellers.cap_today(people[sender], day) if people[sender] else 0
        jobs.sort(key=lambda j: j["order"])
        waiting.sort(key=lambda j: j["order"])
        state = _start(hist)
        placed = _place(sr, jobs, state, caps, now)
        # A draft is placed after everything already approved, as if you approved it now; drafts do not hold each other up.
        for w in waiting:
            placed.update(_place(sr, [w], _copy(state), caps, now))
        for key, slot in placed.items():
            plan, zone = out[key], out[key]["zone"]
            approved = any(j["key"] == key for j in jobs)
            q = queued.get(key)
            if approved and q and q["state"] == "queued" and q.get("result"):
                plan["status"] = "Waiting"
                plan["when"] = "Waits: " + str(q["result"]).removeprefix("Waits: ")
                continue
            if approved and stopped:
                plan["status"] = "Stopped"
                plan["when"] = f"Sending is stopped: the background run last ran {_label(last_run, 'Asia/Kolkata')}"
                continue
            if slot is None:
                plan["status"] = "Waiting"
                plan["when"] = "Waits: the sender's mailbox is not sending yet (warming up or paused)"
                continue
            plan["at"] = slot.isoformat()
            plan["status"] = "Scheduled" if approved else "Sends once you approve"
            plan["when"] = f"{plan['status']}: {_label(slot, zone)}"
            plan["tile"] = _parts(slot, zone)
    return out


def day(db, run, plans, now=None):
    """Today's sending (sir, 1 Dec: "how many planned for the day, how many gone, how many to go, and what makes sure
    it meets"): planned is what the sellers' mailboxes may send today, sent is what went, to go is what is scheduled for
    the rest of today, and short is the gap, with the reason and what the agent does about it."""
    import sellers
    now = now or datetime.now(timezone.utc)
    today = now.date().isoformat()
    team = sellers.overview(db, run)
    ready = [s for s in team if s["state"] == "ready" and s["connected"]]
    planned = sum(s["cap_today"] for s in ready)
    try:
        sent = run(db, "SELECT COUNT(*) AS n FROM outlook_queue WHERE sender>? AND state='accepted' AND attempted_at>=?",
                   (sellers.ACCOUNT_BASE, today)).fetchone()["n"]
    except Exception:
        sent = 0
    on_today = [p for p in plans.values() if (p.get("at") or "")[:10] == today]
    to_go = sum(1 for p in on_today if p.get("status") == "Scheduled")
    approve = sum(1 for p in on_today if p.get("status") == "Sends once you approve")
    # Approved emails whose slot is after today (sir, 1 Dec: "Going out 12" beside "not enough people" read as false).
    later = [p for p in plans.values() if p.get("status") == "Scheduled" and (p.get("at") or "")[:10] > today]
    first = min((p["at"] for p in later), default="")
    short = max(0, planned - sent - to_go)
    expired = [s["name"] for s in ready if s.get("auth_error")]
    if not short:
        why = ""
    elif expired:
        why = f"{', '.join(expired)}'s Outlook sign-in has expired: their emails wait until they sign in again."
    elif later:
        when = _label(datetime.fromisoformat(first), "Asia/Kolkata") if first else "tomorrow"
        why = (f"{len(later)} approved {'email is' if len(later) == 1 else 'emails are'} scheduled from {when}: each goes in working hours "
               "in the reader's time zone, a few minutes apart, and one a week per company. Today's other slots stay unused.")
    elif approve:
        why = f"{min(approve, short)} more go today once you approve them in To approve."
        if approve < short:
            why += f" For the other {short - approve}, the agent is finding more people on the running plays."
    else:
        why = "Not enough people ready to email: the agent is finding more people on the running plays."
    return {"planned": planned, "sent": sent, "to_go": to_go, "short": short, "why": why}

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
        queued = {r["item_id"]: dict(r) for r in run(db, "SELECT item_id, body, timezone, state, attempted_at, created_at FROM outlook_queue WHERE item_id IS NOT NULL").fetchall()}
    except Exception:
        queued = {}
    rows = run(db, """SELECT g.id, g.lead_id, g.body, g.state, g.updated_at, l.country FROM growth_items g LEFT JOIN leads l ON l.id=g.lead_id
                      WHERE g.kind='outreach' AND g.channel='Email' AND g.state IN ('pending', 'approved', 'done') AND g.body<>''""").fetchall()
    seller_of, out = {}, {}
    for r in rows:
        q = queued.get(r["id"])
        country = r["country"]
        if r["lead_id"] is None:
            client = playbook.client_recipient(db, run, r["id"])
            country = (client or {}).get("country")
        if q and q["state"] != "cancelled":
            body, zone = q["body"], q["timezone"]
        else:
            if r["lead_id"] not in seller_of:
                try:
                    seller_of[r["lead_id"]] = sellers.seller_for_lead(db, run, r["lead_id"]) if r["lead_id"] is not None else None
                except Exception:
                    seller_of[r["lead_id"]] = None
            body = outlook.with_signature(db, run, r["body"], seller_of[r["lead_id"]])
            zone = playbook.COUNTRY_TZ.get(str(country or "").strip().lower(), "")
        plan = {"body": body, "zone": zone, "at": "", "when": ""}
        if r["state"] == "done":
            sent = (q or {}).get("attempted_at") or r["updated_at"]
            try:
                plan["when"] = "Sent " + _label(datetime.fromisoformat(str(sent).replace("Z", "+00:00")).astimezone(timezone.utc), zone or "Asia/Kolkata")
            except ValueError:
                plan["when"] = "Sent"
        elif not zone:
            plan["when"] = "Send time unknown: add the lead's country, so it goes out in their working hours"
        elif sr is None:
            plan["when"] = ""
        else:
            slot = next_slot(sr, zone, now)
            if slot:
                plan["at"] = slot.isoformat()
                first = "Goes out" if r["state"] == "approved" else "Once approved, goes out"
                plan["when"] = f"{first} from {_label(slot, zone)}"
        out[r["id"]] = plan
    return out

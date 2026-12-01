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
    rows = [dict(r) for r in rows]
    seller_of = sellers.sellers_for_leads(db, run, [r["lead_id"] for r in rows if r["lead_id"] is not None])
    rule_rows, sig_of, out = playbook.rules(db, run), {}, {}
    def sig(seller):
        key = seller["id"] if seller else 0
        if key not in sig_of:
            sig_of[key] = playbook.signature_block(db, run, seller, rule_rows)
        return sig_of[key]
    for r in rows:
        q = queued.get(r["id"])
        country = r["country"]
        if r["lead_id"] is None:
            client = playbook.client_recipient(db, run, r["id"])
            country = (client or {}).get("country")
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
        else:
            slot = next_slot(sr, zone, now)
            if slot:
                plan["at"] = slot.isoformat()
                plan["status"] = "Scheduled" if r["state"] == "approved" else "Sends once you approve"
                plan["when"] = f"{plan['status']}: {_label(slot, zone)}"
                plan["tile"] = _parts(slot, zone)
        out[r["id"]] = plan
    return out

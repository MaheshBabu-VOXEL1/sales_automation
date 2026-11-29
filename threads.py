"""One conversation per person (sir, 29 Nov 2026): every email we sent them, every reply, WhatsApp and calls, in time
order, with where the lead stands and the next step.

Status rules (shown on the lead and used by the agent):
  Not contacted   approved or found, nothing sent yet
  Email waiting   a draft waits for your approval, or is queued to go out
  Emailed         sent; no reply yet (a follow-up is drafted on day 4)
  Replied         they answered; the reply is sorted (positive, not now, wrong person...)
  Engaged / Meeting / Proposal / Negotiation / Won   the sales stage, set by a positive reply or by you
  Lost            they said no or asked not to be contacted; nothing more is sent
"""
from datetime import datetime, timedelta, timezone

ANSWER_HOURS = 2  # a positive reply gets an answer within 2 hours (sir, 29 Nov: speed is where deals are lost)
FOLLOW_UP_DAYS = 3  # the follow-up: 3 days after the first email
LAST_DAYS = 4  # the last email: 4 days after the follow-up (day 7); then the lead rests
STAGE_LABEL = {"engaged": "Engaged", "meeting": "Meeting", "proposal": "Proposal", "negotiation": "Negotiation", "won": "Won", "lost": "Lost"}
REPLY_LABEL = {"positive": "Positive", "not_now": "Not now", "not_interested": "Not interested", "wrong_person": "Wrong person",
               "out_of_office": "Out of office", "unsubscribe": "Asked not to be contacted", "other": "Reply"}
STATE_LABEL = {"pending": "To approve", "approved": "Going out", "done": "Sent", "rejected": "Rejected"}


def _rows(db, run, sql, args=()):
    try:
        return [dict(r) for r in run(db, sql, args).fetchall()]
    except Exception:
        return []  # a table not created yet (tests that set up only part of the app)


def all_threads(db, run, lead_ids=None):
    """{lead_id: {"status", "next", "stage", "items": [...]}} for every lead with anything in its conversation."""
    sellers = {r["id"]: r["name"] for r in _rows(db, run, "SELECT id, name FROM pb_sellers")}
    queue = {r["item_id"]: r for r in _rows(db, run, "SELECT item_id, sender, state, attempted_at, created_at FROM outlook_queue WHERE item_id IS NOT NULL")}
    items = _rows(db, run, "SELECT id, lead_id, title, body, state, label, channel, updated_at, created_at FROM growth_items WHERE kind='outreach' AND lead_id IS NOT NULL")
    replies = _rows(db, run, "SELECT * FROM pb_replies WHERE lead_id IS NOT NULL")
    touches = _rows(db, run, "SELECT * FROM pb_touch")
    answers = {}
    for r in _rows(db, run, "SELECT lead_id, sent_at FROM pb_answers ORDER BY sent_at"):
        answers.setdefault(r["lead_id"], []).append(str(r["sent_at"]))
    stages = {r["lead_id"]: r["stage"] for r in _rows(db, run, "SELECT lead_id, stage FROM growth_leads")}
    status = {r["id"]: r["status"] for r in _rows(db, run, "SELECT id, status FROM leads")}
    out = {}

    def entry(lead_id):
        return out.setdefault(lead_id, {"items": []})
    for i in items:
        if lead_ids is not None and i["lead_id"] not in lead_ids:
            continue
        q = queue.get(i["id"])
        who = sellers.get(int(q["sender"]) - 1000) if q and q["sender"] and int(q["sender"]) > 1000 else "Voxel1"
        at = (q["attempted_at"] if q and q["attempted_at"] else "") or i["updated_at"] or i["created_at"]
        entry(i["lead_id"])["items"].append({"kind": "out", "at": at, "title": i["title"], "text": (i["body"] or "")[:1200], "channel": i["channel"],
                                             "label": i["label"], "state": STATE_LABEL.get(i["state"], i["state"]), "who": who or "Voxel1", "item_id": i["id"]})
    for r in replies:
        if lead_ids is not None and r["lead_id"] not in lead_ids:
            continue
        answered = next((a for a in answers.get(r["lead_id"], []) if a > str(r["received_at"])), "")
        entry(r["lead_id"])["items"].append({"kind": "bounce" if r["bounce"] else "in", "at": r["received_at"], "title": r["subject"], "text": r["preview"], "answered_at": answered,
                                             "sort": "bounce" if r["bounce"] else r["kind"], "label": "Bounced" if r["bounce"] else REPLY_LABEL.get(r["kind"], "Reply"),
                                             "to": sellers.get(r["seller_id"], "")})
    for t in touches:
        if lead_ids is not None and t["lead_id"] not in lead_ids:
            continue
        entry(t["lead_id"])["items"].append({"kind": "touch", "at": t["at"], "channel": "WhatsApp" if t["channel"] == "whatsapp" else "Call",
                                             "label": {"sent": "WhatsApp sent", "spoke": "Spoke on the phone", "no_answer": "Called, no answer"}.get(t["state"], t["state"])})
    now = datetime.now(timezone.utc)
    for lead_id, th in out.items():
        th["items"].sort(key=lambda x: str(x["at"]))
        th["stage"] = stages.get(lead_id, "new")
        th["status"], th["next"] = _status(th["items"], th["stage"], status.get(lead_id), now)
    return out


def _status(items, stage, lead_status, now):
    """(where the lead stands, the next step), from its conversation and stage."""
    sent = [x for x in items if x["kind"] == "out" and x["state"] == "Sent"]
    replies = [x for x in items if x["kind"] == "in"]
    waiting = [x for x in items if x["kind"] == "out" and x["state"] in ("To approve", "Going out")]
    who = (sent[-1]["who"] if sent else "") or "the seller"
    if lead_status == "not_interested" or stage == "lost":
        return "Lost", "Nothing more is sent to them."
    waiting_answer = [x for x in replies if x["sort"] == "positive" and not x.get("answered_at")]
    if waiting_answer:
        try:
            hours = (now - datetime.fromisoformat(str(waiting_answer[-1]["at"]).replace("Z", "+00:00"))).total_seconds() / 3600
        except ValueError:
            hours = 0
        if stage not in ("new", "engaged") or hours > 7 * 24:
            pass  # a meeting is already set, or the reply is older than this tracking: no reminder
        elif hours >= ANSWER_HOURS:
            return "Answer now", f"They replied yes {int(hours)} hours ago. {who} answers in Outlook now and offers two times."
        else:
            return "Answer within 2 hours", f"They replied yes. {who} answers in Outlook and offers two times."
    if stage in STAGE_LABEL:
        return STAGE_LABEL[stage], {"engaged": f"{who} replies in Outlook and books a meeting.", "meeting": "Prepare the meeting; follow up within 24 hours after it.",
                                    "proposal": "Follow up on the proposal.", "negotiation": "Close it.", "won": "Start the weekly client update."}[stage]
    if replies:
        last = replies[-1]
        return f"Replied: {last['label'].lower()}", {"positive": f"{who} replies in Outlook; set the stage when a meeting is booked.",
                                                       "not_now": "Nothing more goes out now. Write again when they asked you to.", "wrong_person": "Ask who handles it; add the right person as a lead.",
                                                       "out_of_office": "Nothing goes out while they are away. Follow up when they are back."}.get(last["sort"], f"{who} answers in Outlook.")
    if any(x["kind"] == "bounce" for x in items):
        return "Bounced", "The email address is wrong. Find another contact for this company."
    if waiting:
        kind = "Follow-up" if waiting[-1].get("label") in ("Follow-up", "Last follow-up") else "Email"
        return (f"{kind} to approve" if waiting[-1]["state"] == "To approve" else f"{kind} going out"), \
            ("Approve it in Emails." if waiting[-1]["state"] == "To approve" else "It goes out in their working hours.")
    if sent:
        try:
            age = (now - datetime.fromisoformat(str(sent[-1]["at"]).replace("Z", "+00:00"))).days
        except ValueError:
            age = 0
        follow = any(x.get("label") == "Follow-up" for x in sent)
        last = any(x.get("label") == "Last follow-up" for x in sent)
        if last:
            return "Emailed 3 times · no reply", "Nothing more is sent. The lead rests for 90 days."
        if not follow and age >= FOLLOW_UP_DAYS:
            return f"Emailed {age} days ago · no reply", "A follow-up is drafted, in the same email thread, for your approval."
        if follow and age >= LAST_DAYS:
            return f"Followed up {age} days ago · no reply", "A last short email is drafted, in the same thread, for your approval."
        return f"Emailed{' twice' if follow else ''} · no reply yet", (f"Follow-up in {FOLLOW_UP_DAYS - age} days if no reply." if not follow else f"Last email in {LAST_DAYS - age} days if no reply.")
    if any(x["kind"] == "touch" for x in items):
        return "Contacted by phone", "Log the call outcome; move to email if they share it."
    return "Not contacted", "Approve the lead to start."

"""Every lead's status, decided in one place (sir, 30 Nov: the dashboard said 0 approved while Leads showed 37).

The decision itself is stored once per person in lead_email_list (Approve / Reject); leads.review_decision keeps only what
the app set aside (no contact, Kunal Arora's companies, the old review step). This module reads both, with the person's
contact details, Gemini's fit and the LinkedIn route, and returns one status per lead and the counts. The Leads tabs,
the dashboards and the agent all use these numbers, so two screens can never disagree.

Statuses:
  to_review   waiting for your Approve or Reject
  approved    on the email list
  rejected    you rejected it (or it was set aside in the old review step)
  no_contact  no email or phone yet, and not on the LinkedIn route
  linkedin    no email or phone; on the LinkedIn route instead
  checking    Gemini has not checked it yet
  no_fit      Gemini found no offering for it
  hidden      set aside for having no contact while a contact exists elsewhere (not shown anywhere)
"""
from collections import Counter

import lead_fit

STATES = ("to_review", "approved", "rejected", "no_contact", "linkedin", "checking", "no_fit", "hidden")
ON_LINKEDIN_ROUTE = {"to_connect", "request_sent", "connected", "talking", "moved", "dropped"}


def _has_contact(row):
    return "@" in str(row.get("email") or "") or bool(row.get("contact_phone") or row.get("phone"))


def _by_person(row):
    """Added by your team or from a post: always shown, whatever Gemini said."""
    return str(row.get("source_id") or "").startswith(("manual/", "post/"))


def classify(row, decision, fit, linkedin_stage=""):
    """One person's status from their lead row, your decision, Gemini's fit ({offering: {fit}}) and the LinkedIn stage."""
    active = (row.get("review_decision") or "active") == "active"
    if not _by_person(row) and not _has_contact(row):
        if linkedin_stage in ON_LINKEDIN_ROUTE or decision == "approved":
            return "linkedin"
        if decision == "rejected":
            return "rejected"
        return "no_contact" if active or row.get("review_reason") == "no_contact" else "rejected"
    if row.get("review_reason") == "no_contact":
        return "hidden"
    if decision == "rejected" or (not active and decision != "approved"):
        return "rejected"
    if decision == "approved":
        return "approved"
    if _by_person(row):
        return "to_review"
    if not fit:
        return "checking"
    return "to_review" if any(v.get("fit") for v in fit.values()) else "no_fit"


def states(db, run):
    """{"states": {lead_id: status}, "counts": {status: people}}. A person found for several offerings is one lead,
    judged on their active record (the same record the Leads card opens)."""
    fits, decided = lead_fit.fits(db, run), lead_fit.email_list(db, run)
    try:
        stages = {r["lead_id"]: r["stage"] for r in run(db, "SELECT lead_id, stage FROM pb_linkedin").fetchall()}
    except Exception:
        stages = {}
    people = {}
    for r in run(db, """SELECT id, company, contact_name, email, phone, contact_phone, source_id, review_decision, review_reason
                        FROM leads ORDER BY updated_at DESC, id DESC""").fetchall():
        row = dict(r)
        people.setdefault(lead_fit.person_key(row["company"], row["contact_name"]), []).append(row)
    out, counts = {}, Counter()
    for person, rows in people.items():
        rep = next((x for x in rows if (x.get("review_decision") or "active") == "active"), rows[0])
        stage = next((stages[x["id"]] for x in rows if x["id"] in stages), "")
        state = classify(rep, decided.get(person, ""), fits.get(person, {}), stage)
        counts[state] += 1
        for x in rows:
            out[x["id"]] = state
    return {"states": out, "counts": {s: counts.get(s, 0) for s in STATES}}

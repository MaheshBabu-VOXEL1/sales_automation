"""Before anyone is emailed, the app checks the basics itself (sir, 29 Nov: "I'm not gonna feed every basic shit"):

  email     Apollo confirms the address is deliverable (people match by email, status 'verified'), so bounces stay low
  company   the person Apollo finds behind that address still works at the lead's company (a sister-company or
            misspelt web address is fine; someone who has moved to another organisation is not)
  country   from Apollo's record of the person or their company, else the email's country code (.in, .ae, .sa ...)

Leads the team adds by hand are right by definition (sir, 29 Nov: "tested and reviewed by my team"): they are only
looked up for a missing country. Leads found by Apollo search are checked before they are saved (persist_discovery);
older ones are looked up again here when their country is missing or their email is on another web address. The result is kept on the lead
(email_check: verified / unverified / moved) and only a 'verified' lead gets an email written.
"""
import logging
import os
import re
from contextlib import closing
from datetime import datetime, timezone

EVERY_TICK = 5  # Apollo lookups per round
TLD_COUNTRY = {"in": "India", "ae": "United Arab Emirates", "sa": "Saudi Arabia", "qa": "Qatar", "kw": "Kuwait", "om": "Oman",
               "bh": "Bahrain", "sg": "Singapore", "uk": "United Kingdom"}
STOP = {"group", "the", "and", "ltd", "limited", "pvt", "private", "llc", "llp", "inc", "co", "company", "construction",
        "constructions", "contracting", "engineering", "builders", "developers", "estates", "projects", "partners", "infra"}


def words(name):
    return {w for w in re.findall(r"[a-z0-9]+", str(name or "").lower()) if len(w) > 2 and w not in STOP}


def same_company(lead_company, apollo_company, email_domain):
    """True when Apollo's company for this person is the lead's company: a shared distinctive word in the names, or in
    the email's web address (amanabuildings.com for Group AMANA, nesmapartners.com for Nesma)."""
    ours = words(lead_company)
    return bool(ours & words(apollo_company)) or any(w in email_domain for w in ours if len(w) > 3)


def country_from_domain(email):
    tld = str(email or "").rsplit(".", 1)[-1].lower()
    return TLD_COUNTRY.get(tld, "")


def due(db, run, limit=EVERY_TICK):
    """Approved, active leads with an email that have not been checked yet."""
    import ai_draft
    import lead_fit
    approved = {p for p, d in lead_fit.email_list(db, run).items() if d == "approved"}
    rows = [dict(r) for r in run(db, """SELECT * FROM leads WHERE review_decision='active' AND email IS NOT NULL AND email<>''
                                        AND (email_check='' OR (source_id NOT LIKE ? AND email_check<>'verified')) ORDER BY id""",
                                 ("apollo/%",)).fetchall()]  # the pattern as a value: a literal % breaks PostgreSQL parameters
    out = []
    for lead in rows:
        if lead_fit.person_key(lead["company"], lead["contact_name"]) not in approved:
            continue
        lead["trusted"] = not str(lead["source_id"]).startswith("apollo/")  # added by the team: checked by them (sir, 29 Nov)
        lead["needs_lookup"] = not lead["country"] if lead["trusted"] else (not lead["country"] or ai_draft.contact_domain_mismatch(lead))
        out.append(lead)
    return out[:limit * 4]


def check(server, fetch=None, limit=EVERY_TICK):
    """Check up to `limit` leads with Apollo; returns how many were checked."""
    import provider_search
    key = os.environ.get("APOLLO_API_KEY", "")
    fetch = fetch or (lambda email: provider_search.request_json(provider_search.APOLLO + "/people/match", "x-api-key", key,
                                                                  {"email": email, "reveal_personal_emails": "false"}))
    with closing(server.connect()) as db:
        leads = due(db, server.run, limit)
    looked = done = 0
    for lead in leads:
        email = str(lead["email"]).strip()
        domain = email.rsplit("@", 1)[-1].lower()
        status, country, website = "verified", lead["country"] or "", ""
        if lead["needs_lookup"]:
            if looked >= limit or (not key and fetch is None):
                continue
            looked += 1
            try:
                person = (fetch(email) or {}).get("person") or {}
            except Exception as exc:  # a failed lookup is tried again next round
                logging.warning("Could not check %s: %s", domain, type(exc).__name__)
                continue
            with closing(server.connect()) as db, db:
                server.run(db, "INSERT INTO provider_usage (run_id, month, provider, operation, created_at) VALUES (0, ?, 'apollo', 'email_check', ?)",
                           (server.month_key(), datetime.now(timezone.utc).isoformat()))
            org = person.get("organization") or {}
            if lead["trusted"]:
                pass  # the team's own lead: Apollo is asked only for the country
            elif person.get("email_status") != "verified":
                status = "unverified"
            elif org.get("name") and not same_company(lead["company"], org.get("name"), domain):
                status = "moved"  # Apollo has this address at another organisation now
            elif org.get("website_url") or org.get("primary_domain"):
                website = org.get("website_url") or "https://" + org["primary_domain"]
            country = country or person.get("country") or org.get("country") or ""
        country = country or country_from_domain(email)
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE leads SET email_check=?, country=CASE WHEN country='' OR country IS NULL THEN ? ELSE country END WHERE id=?",
                       (status, country, lead["id"]))
            if status == "verified" and website:
                # Apollo's own web address for their company, so a sister-company or misspelt address no longer looks
                # like someone at another company.
                server.run(db, "UPDATE leads SET website=? WHERE id=?", (website[:500], lead["id"]))
        done += 1
    return done

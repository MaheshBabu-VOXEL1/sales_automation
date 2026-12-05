"""Small Voxel1 prospecting prototype.

Run with: python server.py
Public OpenStreetMap data is used only after a user starts a search.
SQLite is the local default; DATABASE_URL selects PostgreSQL.
"""

from __future__ import annotations

import json
import os
import base64
import struct
import binascii
import hmac
import hashlib
import secrets
import sqlite3
import subprocess
import threading
import time
import logging
from contextlib import closing
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from http.cookies import SimpleCookie
import provider_search
import growth
import ai_draft
import knowledge
import automation
import outlook
import linkedin
import daily_leads
import playbook
import learn
import engagers
import play_engine
import web_watch
import lead_fit
import lead_status
import email_plan
import draft_outputs
import rhythm_engine
import social_publish
import social_accounts
import own_posts
import meta_ads
import sys


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("VOXEL1_DB", str(ROOT / "data" / "voxel1.db")))
DATABASE_URL = os.environ.get("DATABASE_URL", "")
HOST = os.environ.get("VOXEL1_HOST", "127.0.0.1")
PORT = int(os.environ.get("VOXEL1_PORT", os.environ.get("PORT", "8001")))
AUTH_USER = os.environ.get("VOXEL1_AUTH_USER", "")
AUTH_PASSWORD = os.environ.get("VOXEL1_AUTH_PASSWORD", "")
PUBLIC_NO_AUTH = os.environ.get("VOXEL1_PUBLIC_NO_AUTH", "") == "1"
# Signed in until 3 days pass without using the app (user, 17 Nov): each visit renews it, at most once an hour.
SESSION_SECONDS = 3 * 24 * 60 * 60
SESSION_RENEW_AFTER = 60 * 60
sessions: dict[str, float] = {}
failed_logins: dict[str, list[float]] = {}
session_lock = threading.Lock()
worker_runtime_lock = threading.Lock()
worker_runtime = {"running": False, "busy": False, "started_at": ""}
USER_AGENT = "Voxel1ProspectingPrototype/0.1 (local internal research)"
OVERPASS = "https://overpass-api.de/api/interpreter"
OVERPASS_BACKUP = "https://overpass.private.coffee/api/interpreter"
COUNTRIES = {"US": "USA", "AE": "UAE", "SA": "Saudi Arabia", "IN": "India", "SG": "Singapore"}
# A bounded five-country sample for the free public-map adapter. This is not
# country-wide coverage; a licensed discovery provider is needed for that.
TARGET_LOCATIONS = (
    ("US", "New York", 40.7128, -74.0060),
    ("AE", "Dubai", 25.2048, 55.2708),
    ("SA", "Riyadh", 24.7136, 46.6753),
    ("IN", "Mumbai", 19.0760, 72.8777),
    ("SG", "Singapore", 1.3521, 103.8198),
)
SERVICES = {"training": "Academy", "bim": "BIM Services", "vitals": "Vitals", "xim": "XIM Platform", "agents": "AI Agents", "rebar": "Rebar Studio"}
CATEGORIES = {
    "architecture": [("office", "architect"), ("craft", "architect")],
    "construction": [("office", "construction_company"), ("craft", "construction")],
    "engineering": [("office", "engineer"), ("office", "engineering")],
    "real_estate": [("office", "estate_agent"), ("office", "property_management")],
    "education": [("amenity", "college"), ("amenity", "training")],
}
DEFAULTS = {
    "training": {"name": "BIM Training ICP", "categories": ["architecture", "construction", "engineering"], "notes": "Firms that may need BIM training."},
    "bim": {"name": "BIM Services ICP", "categories": ["architecture", "construction", "engineering"], "notes": "Firms that may need BIM delivery support."},
    "vitals": {"name": "Vitals ICP", "categories": ["architecture", "construction", "engineering"], "notes": "Target customers not set yet. Edit this profile before searching."},
    "xim": {"name": "XIM Platform ICP", "categories": ["architecture", "construction", "engineering"], "notes": "Target customers not set yet. Edit this profile before searching."},
    "agents": {"name": "AI Agents ICP", "categories": ["architecture", "construction", "engineering"], "notes": "Consultants, contractors, PMCs and developers with a BIM or digital team."},
    "rebar": {"name": "Rebar Studio ICP", "categories": ["construction", "engineering"], "notes": "Precast factories, structural contractors and developers with their own precast yard."},
}
COUNTRY_ALIASES = {
    "us": "USA", "usa": "USA", "united states": "USA", "united states of america": "USA",
    "ae": "UAE", "uae": "UAE", "united arab emirates": "UAE",
    "sa": "Saudi Arabia", "saudi arabia": "Saudi Arabia",
    "in": "India", "india": "India",
    "sg": "Singapore", "singapore": "Singapore",
}
LOCATION_BY_COUNTRY = {COUNTRIES[code]: (code, city, lat, lon) for code, city, lat, lon in TARGET_LOCATIONS}
search_lock = threading.Lock()
# Monthly request caps for paid providers. Only someone with access to the server
# environment can change them. Unset or invalid values mean 0, so paid searches
# stay blocked until a cap is deliberately configured.
BUDGET_ENV = {
    "searches": "VOXEL1_MONTHLY_SEARCH_LIMIT",
    "apollo": "VOXEL1_MONTHLY_APOLLO_REQUESTS",
    "brave": "VOXEL1_MONTHLY_BRAVE_REQUESTS",
    "gemini": "VOXEL1_MONTHLY_GEMINI_REQUESTS",
}
PROVIDERS = ("apollo", "brave", "gemini")
# Rejecting or archiving hides a candidate from the active list and from later
# paid follow-up checks; the row and its history are kept.
REVIEW_DECISIONS = ("active", "rejected", "archived")
REVIEW_REASONS = {
    "not_target_industry": "Not in a target industry",
    "vendor_or_competitor": "BIM/training vendor or competitor",
    "job_board_or_publication": "Job board, directory or publication",
    "wrong_location": "Outside the target countries",
    "wrong_size": "Outside the target company size",
    "duplicate": "Duplicate of another company",
    "no_current_need": "No current need; revisit later",
    "no_contact": "No email found",
    "partner": "Kunal Arora is already in touch",  # his LinkedIn work: the app never emails that company (sir, 30 Nov)
    "other": "Other (see note)",
}
BUDGET_LOCK_ID = 4207001  # PostgreSQL advisory lock serializing reservations.


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PooledConnection:
    """A PostgreSQL connection that goes back to the pool when closed, so the next request skips the
    TLS and login round trips. Used exactly like the psycopg connection it wraps."""

    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            self._conn.commit() if kind is None else self._conn.rollback()
        finally:
            self.close()

    def close(self):
        conn, self.__dict__["_conn"] = self.__dict__.get("_conn"), None
        if conn is not None:
            _release(conn)


_pool: list = []  # (idle since, connection), newest last
_pool_lock = threading.Lock()
POOL_SIZE = 4  # idle connections kept; Supabase's session pooler allows only a few clients
POOL_IDLE = 240  # seconds; older idle connections are closed instead of reused


def _release(conn):
    import psycopg
    try:
        if not conn.closed and not conn.broken and conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            conn.rollback()
        reusable = not conn.closed and not conn.broken and conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    except psycopg.Error:
        reusable = False
    with _pool_lock:
        if reusable and len(_pool) < POOL_SIZE:
            _pool.append((time.monotonic(), conn))
            return
    conn.close()


def connect():
    if DATABASE_URL:
        if not DATABASE_URL.startswith(("postgresql://", "postgres://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL.")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL driver missing. Install requirements.txt.") from exc
        while True:
            with _pool_lock:
                idle_since, conn = _pool.pop() if _pool else (None, None)
            if conn is None:
                break
            if not conn.closed and not conn.broken and time.monotonic() - idle_since < POOL_IDLE:
                return PooledConnection(conn)
            conn.close()
        # No server-side prepared statements: they would not survive a switch to a transaction pooler.
        return PooledConnection(psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10, prepare_threshold=None))
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def run(db, statement: str, values: tuple = ()):
    # The fixed application queries use '?' placeholders on SQLite.
    # Psycopg uses '%s'; no user-supplied SQL is passed to this helper.
    if DATABASE_URL:
        if not values:
            # With no values psycopg does not look for placeholders, so a literal % (LIKE 'x%') cannot break the
            # statement (sir, 1 Dec: a bare % in one update stopped the whole app from starting).
            return db.execute(statement)
        statement = statement.replace("%", "%%").replace("?", "%s")  # a literal % (LIKE 'brief:%') stays literal
    return db.execute(statement, values)


def growth_payload(db) -> dict:
    snapshot = growth.snapshot(db, run)
    snapshot["outlook"] = outlook.status(db, run)
    snapshot["facebook"] = social_publish.status()
    snapshot["social"] = social_accounts.status()
    snapshot["linkedin"] = linkedin.status(db, run)
    snapshot["daily_leads"] = daily_leads.status(db, run)
    beat = run(db, "SELECT last_tick, last_ok, last_error, last_error_at FROM worker_heartbeat WHERE name='rhythm'").fetchone()
    with worker_runtime_lock:
        runtime = dict(worker_runtime)
    snapshot["worker"] = {**(dict(beat) if beat else {}), "commit": git_commit(), "runtime": runtime}
    snapshot["knowledge"] = {service: knowledge.summary(service) for service in SERVICES}
    snapshot["research_storage_allowed"] = os.environ.get("BRAVE_SEARCH_STORAGE_ALLOWED", "") == "1"
    required = ("APOLLO_API_KEY", "BRAVE_SEARCH_API_KEY", "GEMINI_API_KEY",
                "VOXEL1_MONTHLY_SEARCH_LIMIT", "VOXEL1_MONTHLY_APOLLO_REQUESTS",
                "VOXEL1_MONTHLY_BRAVE_REQUESTS", "VOXEL1_MONTHLY_GEMINI_REQUESTS")
    snapshot["automation_missing"] = [name for name in required if not os.environ.get(name)]
    return snapshot


def leads_shared(db) -> dict:
    """What every service's lead list needs, read once."""
    return {"fit": lead_fit.fits(db, run), "decided": lead_fit.email_list(db, run), "opened": lead_fit.seen(db, run),
            "checked": lead_fit.checked_days(db, run), "kinds": lead_fit.types(db, run)}


def leads_payload(db, service, shared=None) -> list:
    # Each lead carries its person key (one person shows once in the Leads list) and the Yes / No per offering.
    sh = shared or leads_shared(db)
    rows = run(db, "SELECT * FROM leads WHERE service = ? ORDER BY updated_at DESC, id DESC", (service,)).fetchall()
    out = []
    for row in rows:
        person = lead_fit.person_key(row["company"], row["contact_name"])
        out.append({**dict(row), "person": person, "fit": sh["fit"].get(person, {}), "email_list": sh["decided"].get(person, ""),
                    "new": lead_fit.is_new(row, person, sh["opened"]), "checked_on": sh["checked"].get(person, ""),
                    "lead_type": sh["kinds"].get(lead_fit.company_of(person))})
    return out


def init_db() -> None:
    with connect() as db:
        run(db, """CREATE TABLE IF NOT EXISTS icps (
            service TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,
            city TEXT NOT NULL, categories TEXT NOT NULL, notes TEXT NOT NULL,
            updated_at TEXT NOT NULL, profile_json TEXT NOT NULL DEFAULT '{}'
        )""")
        identity = "BIGINT GENERATED BY DEFAULT AS IDENTITY" if DATABASE_URL else "INTEGER"
        growth.init(db, run, identity)
        automation.init(db, run)
        rhythm_engine.init(db, run)
        outlook.init(db, run)
        linkedin.init(db, run)
        daily_leads.init(db, run)
        lead_fit.init(db, run)
        playbook.init(db, run, identity)
        learn.init(db, run, identity)
        __import__("goals").init(db, run)
        engagers.init(db, run)
        web_watch.init(db, run, identity)
        lead_fit.init_email_list(db, run)
        lead_fit.init_types(db, run)
        lead_fit.init_seen(db, run)
        run(db, """CREATE TABLE IF NOT EXISTS worker_heartbeat (
            name TEXT PRIMARY KEY, last_tick TEXT NOT NULL, last_ok TEXT NOT NULL DEFAULT '',
            last_error TEXT NOT NULL DEFAULT '', last_error_at TEXT NOT NULL DEFAULT '')""")
        # On Vercel the scheduler starts each tick; this lease keeps two ticks from running at once.
        run(db, "CREATE TABLE IF NOT EXISTS worker_lease (name TEXT PRIMARY KEY, held_until TEXT NOT NULL DEFAULT '')")
        run(db, f"""CREATE TABLE IF NOT EXISTS leads (
            id {identity} PRIMARY KEY,
            service TEXT NOT NULL, source_id TEXT NOT NULL,
            company TEXT NOT NULL, category TEXT NOT NULL,
            city TEXT NOT NULL, country TEXT NOT NULL,
            email TEXT, phone TEXT, website TEXT, source_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new', notes TEXT NOT NULL DEFAULT '',
            ai_screened INTEGER NOT NULL DEFAULT 0,
            discovered_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(service, source_id)
        )""")
        for column in ("contact_name", "contact_title", "evidence_url", "match_reason", "ai_reason", "ai_model", "screened_at",
                       "review_reason", "review_note", "reviewed_at", "email_check", *provider_search.LEAD_EXTRA_FIELDS):
            if DATABASE_URL:
                run(db, f"ALTER TABLE leads ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
            elif column not in {row["name"] for row in run(db, "PRAGMA table_info(leads)")}:
                run(db, f"ALTER TABLE leads ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if DATABASE_URL:
            run(db, "ALTER TABLE leads ADD COLUMN IF NOT EXISTS ai_screened INTEGER NOT NULL DEFAULT 0")
        elif "ai_screened" not in {row["name"] for row in run(db, "PRAGMA table_info(leads)")}:
            run(db, "ALTER TABLE leads ADD COLUMN ai_screened INTEGER NOT NULL DEFAULT 0")
        if DATABASE_URL:
            run(db, "ALTER TABLE leads ADD COLUMN IF NOT EXISTS review_decision TEXT NOT NULL DEFAULT 'active'")
        elif "review_decision" not in {row["name"] for row in run(db, "PRAGMA table_info(leads)")}:
            run(db, "ALTER TABLE leads ADD COLUMN review_decision TEXT NOT NULL DEFAULT 'active'")
        run(db, f"""CREATE TABLE IF NOT EXISTS lead_events (
            id {identity} PRIMARY KEY,
            lead_id INTEGER NOT NULL, service TEXT NOT NULL, event TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{{}}', created_at TEXT NOT NULL
        )""")
        run(db, f"""CREATE TABLE IF NOT EXISTS search_runs (
            id {identity} PRIMARY KEY,
            service TEXT NOT NULL, month TEXT NOT NULL, status TEXT NOT NULL,
            estimate_json TEXT NOT NULL, actual_json TEXT NOT NULL DEFAULT '{{}}',
            error TEXT NOT NULL DEFAULT '', started_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT ''
        )""")
        run(db, f"""CREATE TABLE IF NOT EXISTS provider_usage (
            id {identity} PRIMARY KEY,
            run_id INTEGER NOT NULL, month TEXT NOT NULL,
            provider TEXT NOT NULL, operation TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        # A reservation left open by a crash or restart keeps counting at its
        # full estimate, because the requests it actually made are unknown.
        run(db, "UPDATE search_runs SET status='interrupted', finished_at=? WHERE status='reserved'", (now(),))
        if DATABASE_URL:
            run(db, "ALTER TABLE icps ADD COLUMN IF NOT EXISTS profile_json TEXT NOT NULL DEFAULT '{}'")
        else:
            columns = {row["name"] for row in run(db, "PRAGMA table_info(icps)")}
            if "profile_json" not in columns:
                run(db, "ALTER TABLE icps ADD COLUMN profile_json TEXT NOT NULL DEFAULT '{}'")
        for service, item in DEFAULTS.items():
            profile = {"countries": list(COUNTRIES.values()), "employee_min": "", "employee_max": "", "titles": "", "keywords": "", "exclusions": "", "goal": ""}
            run(db,
                "INSERT INTO icps (service, name, country, city, categories, notes, updated_at, profile_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(service) DO NOTHING",
                (service, item["name"], "ALL", "Configured focus", json.dumps(item["categories"]), item["notes"], now(), json.dumps(profile)),
            )


class MapConnectionError(RuntimeError):
    """Transport failure; distinct from HTTP rejection or rate limiting."""


def public_get(url: str, params: dict | None = None, data: bytes | None = None) -> object:
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        explanations = {
            400: "the map service rejected the search query",
            429: "the public map service is rate limiting requests",
            502: "the public map service is temporarily unavailable",
            503: "the public map service is temporarily unavailable",
            504: "the public map search timed out",
        }
        explanation = explanations.get(exc.code, "the public map service rejected the request")
        raise RuntimeError(f"HTTP {exc.code}: {explanation}.") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise MapConnectionError(f"Could not connect to the public map service: {exc.reason if isinstance(exc, urllib.error.URLError) else exc}.") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("The public map service returned an invalid response.") from exc


def validate_icp(payload: dict) -> dict:
    name = str(payload.get("name", "")).strip()[:100]
    categories = payload.get("categories", [])
    notes = str(payload.get("notes", "")).strip()[:500]
    if not name:
        raise ValueError("Enter an ICP name.")
    if not isinstance(categories, list) or not categories or any(c not in CATEGORIES for c in categories):
        raise ValueError("Choose at least one supported industry.")
    raw_countries = payload.get("countries", [])
    if not isinstance(raw_countries, list) or not 1 <= len(raw_countries) <= 30:
        raise ValueError("Choose one or more countries of focus (up to 30).")
    countries = []
    seen = set()
    for raw in raw_countries:
        if not isinstance(raw, str):
            raise ValueError("Country names must be text.")
        country = raw.strip()
        if not 2 <= len(country) <= 80 or any(character in country for character in "<>/\\"):
            raise ValueError("Enter valid country names of 2–80 characters.")
        country = COUNTRY_ALIASES.get(country.casefold(), country)
        if country.casefold() not in seen:
            countries.append(country)
            seen.add(country.casefold())
    if not countries:
        raise ValueError("Choose at least one country of focus.")
    sizes = {}
    for key in ("employee_min", "employee_max"):
        value = payload.get(key, "")
        if value in ("", None):
            sizes[key] = ""
        elif isinstance(value, bool) or not str(value).isdigit() or not 1 <= int(value) <= 1000000:
            raise ValueError("Employee counts must be positive whole numbers.")
        else:
            sizes[key] = str(int(value))
    if sizes["employee_min"] and sizes["employee_max"] and int(sizes["employee_min"]) > int(sizes["employee_max"]):
        raise ValueError("Minimum employee count cannot exceed maximum.")
    profile = {"countries": countries, **sizes}
    for key in ("titles", "keywords", "exclusions", "goal"):
        profile[key] = str(payload.get(key, "")).strip()[:500]
    return {"name": name, "city": "Configured focus", "country": "CUSTOM", "categories": list(dict.fromkeys(categories)), "notes": notes, **profile}


class BudgetBlocked(Exception):
    """A paid search was refused before any provider request."""


def month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


SEARCH_FLOOR = 3000  # company searches a month at least
APOLLO_PLAN = 2500  # Apollo Basic, paid 1 Dec: about 2,500 credits a month; the app's request count is never below credits used
GEMINI_FLOOR = 15000  # flash-lite, about $6 a month at this many (2 Dec: 1,200 ran out on the 2nd and stopped drafts and events)
BRAVE_PLAN = 1000  # Brave Search, $5 a month (sir, 2 Dec): $5 per 1,000 requests


def budget_limits() -> dict:
    limits = {}
    for key, name in BUDGET_ENV.items():
        value = os.environ.get(name, "").strip()
        limits[key] = int(value) if value.isdigit() else 0
    if limits.get("apollo"):
        limits["apollo"] = max(limits["apollo"], APOLLO_PLAN)
    if limits.get("gemini"):
        limits["gemini"] = max(limits["gemini"], GEMINI_FLOOR)
    if limits.get("brave"):
        # A floor like Apollo and Gemini, not a fixed number: the set limit may be higher while the app also counts an old key's
        # requests (sir, 3 Dec: 885 counted, about 115 really used on the new key). Set it back to 1000 next month.
        limits["brave"] = max(limits["brave"], BRAVE_PLAN)
    if limits.get("searches"):
        # Each play search is several company searches (one per named account and step); 40 a month ran out on the 2nd
        # (sir, 3 Dec). The spend is held by Apollo's requests, spread over the month; this only stops a runaway loop.
        limits["searches"] = max(limits["searches"], SEARCH_FLOOR)
    return limits


def budget_status(db, request_estimate=None) -> dict:
    """Usage this month. Finished runs count measured requests; open or interrupted runs hold their full estimate."""
    month = month_key()
    limits = budget_limits()
    used = {provider: 0 for provider in PROVIDERS}
    held = {provider: 0 for provider in PROVIDERS}
    runs = run(db, "SELECT * FROM search_runs WHERE month=? ORDER BY id DESC", (month,)).fetchall()
    for row in runs:
        if row["status"] in ("completed", "failed"):
            for provider, count in json.loads(row["actual_json"] or "{}").items():
                used[provider] = used.get(provider, 0) + int(count)
        else:
            for provider, count in json.loads(row["estimate_json"]).items():
                held[provider] = held.get(provider, 0) + int(count)
    used["gemini"] += ai_draft_count(db, month)
    estimate = request_estimate if request_estimate is not None else provider_search.estimate_requests()
    reasons = []
    # The daily web watch counts against the Brave request cap, not the company-search limit (it must never block lead searches).
    searches = [row for row in runs if row["service"] != "web_watch"]
    if len(searches) + 1 > limits["searches"]:
        reasons.append(f"Monthly search limit reached ({len(searches)} of {limits['searches']} used). Set {BUDGET_ENV['searches']} on the server to allow more." if limits["searches"]
                       else f"No monthly search limit is set. Set {BUDGET_ENV['searches']} on the server before running paid searches.")
    for provider in PROVIDERS:
        need = estimate[provider]
        if need and used[provider] + held[provider] + need > limits[provider]:
            label = provider.capitalize()
            remaining = max(limits[provider] - used[provider] - held[provider], 0)
            reasons.append(f"{label}: this search may need up to {need} requests but only {remaining} remain this month. Raise {BUDGET_ENV[provider]} on the server to allow it." if limits[provider]
                           else f"{label}: no monthly request limit is set. Set {BUDGET_ENV[provider]} on the server.")
    recent = [{"id": row["id"], "service": row["service"], "status": row["status"], "estimate": json.loads(row["estimate_json"]),
               "actual": json.loads(row["actual_json"] or "{}"), "error": row["error"], "started_at": row["started_at"]} for row in runs[:10]]
    return {"month": month, "limits": limits, "used": used, "held": held, "searches_used": len(searches),
            "estimate": estimate, "allowed": not reasons, "blocked_reasons": reasons, "recent": recent}


def reserve_search(service: str, request_estimate=None) -> tuple[int, dict]:
    """Atomically check the monthly caps and record a reservation; raises BudgetBlocked otherwise."""
    with connect() as db:
        if DATABASE_URL:
            run(db, f"SELECT pg_advisory_xact_lock({BUDGET_LOCK_ID})")
        else:
            db.execute("BEGIN IMMEDIATE")
        status = budget_status(db, request_estimate)
        if not status["allowed"]:
            raise BudgetBlocked(" ".join(status["blocked_reasons"]))
        values = (service, status["month"], "reserved", json.dumps(status["estimate"]), now())
        sql = "INSERT INTO search_runs (service, month, status, estimate_json, started_at) VALUES (?, ?, ?, ?, ?)"
        if DATABASE_URL:
            run_id = run(db, sql + " RETURNING id", values).fetchone()["id"]
        else:
            run_id = run(db, sql, values).lastrowid
        return run_id, status["estimate"]


def ai_draft_count(db, month: str) -> int:
    # Every standalone generation counts, including room, content and rhythm briefs.
    return run(db, "SELECT COUNT(*) AS n FROM provider_usage WHERE run_id=0 AND month=? AND provider='gemini'",
               (month,)).fetchone()["n"]


def reserve_ai_draft(operation="outreach_draft") -> None:
    """Count one Gemini request against the monthly cap before it is sent; raises BudgetBlocked otherwise."""
    with connect() as db:
        if DATABASE_URL:
            run(db, f"SELECT pg_advisory_xact_lock({BUDGET_LOCK_ID})")
        else:
            db.execute("BEGIN IMMEDIATE")
        status = budget_status(db)
        limit = status["limits"]["gemini"]
        if not limit:
            raise BudgetBlocked(f"Gemini: no monthly request limit is set. Set {BUDGET_ENV['gemini']} on the server.")
        if status["used"]["gemini"] + status["held"]["gemini"] + 1 > limit:
            raise BudgetBlocked(f"Gemini: the monthly limit of {limit} requests is used up. Raise {BUDGET_ENV['gemini']} on the server to allow more.")
        run(db, "INSERT INTO provider_usage (run_id, month, provider, operation, created_at) VALUES (0, ?, 'gemini', ?, ?)",
            (status["month"], operation, now()))


def ai_draft_lead(service: str, lead_id: int, payload: dict) -> dict:
    with provider_search.DRAFT_LOCK:
        return _ai_draft_lead(service, lead_id, payload)


def _format_draft(lead, service):
    """A first email written from the owner's own approved emails and the lessons from his edits (email_learn; sir, 1 Dec:
    "not something that is dumb following a template"), or None when there is nothing of his to learn from yet."""
    import email_learn
    try:
        return email_learn.write_first(sys.modules[__name__], lead, service)
    except Exception:  # could not write to his standard, or the AI failed: the usual writer takes over
        return None


def _note_format(item_id, draft, service=""):
    import email_learn
    with connect() as db:  # every first email the agent writes is kept as written, to learn from what you change
        email_learn.record(db, run, item_id, draft.get("code", ""), service, draft["title"], draft["body"], draft.get("confident", False))
    if draft.get("code") and "confident" not in draft:
        with connect() as db:
            run(db, """INSERT INTO pb_format_use (item_id, code, opening, at) VALUES (?, ?, ?, ?)
                       ON CONFLICT(item_id) DO UPDATE SET code=excluded.code, opening=excluded.opening, at=excluded.at""",
                (item_id, draft["code"], draft["line"], now()))


def _ai_draft_lead(service: str, lead_id: int, payload: dict) -> dict:
    purpose = payload.get("purpose")
    if purpose not in ai_draft.PURPOSES:
        raise ValueError("Choose First contact, Follow-up or Reply.")
    guidance = payload.get("guidance") or ""
    if not isinstance(guidance, str) or len(guidance) > 500:
        raise ValueError("Keep the guidance under 500 characters.")
    if not os.environ.get("GEMINI_API_KEY"):
        raise ValueError("Set GEMINI_API_KEY on the server to write drafts with AI.")
    with connect() as db:
        lead = run(db, "SELECT * FROM leads WHERE id=? AND service=?", (lead_id, service)).fetchone()
        if not lead:
            raise LookupError("Lead not found in this service.")
        if lead["review_decision"] != "active":
            raise ValueError("Restore this company before drafting a message to it.")
        if growth.is_paused(db, run, service):
            raise ValueError("This workspace is paused. Resume it before drafting.")
        if purpose in ("First contact", "Reply"):
            saved = run(db, "SELECT * FROM growth_items WHERE service=? AND lead_id=? AND kind='outreach' AND channel='Email' AND label=? AND state='pending' ORDER BY id DESC LIMIT 1"
                        if purpose == "Reply" else
                        "SELECT * FROM growth_items WHERE service=? AND lead_id=? AND kind='outreach' AND channel='Email' AND label=? AND state IN ('pending','approved') ORDER BY id DESC LIMIT 1",
                        (service, lead_id, purpose)).fetchone()
            if saved:
                return {**dict(saved), "reused": True}
        room = run(db, "SELECT room_notes FROM growth_leads WHERE lead_id=?", (lead_id,)).fetchone()
        campaign = run(db, "SELECT config FROM agent_campaigns WHERE service=?", (service,)).fetchone()
        focus = ai_draft.campaign_focus(json.loads(campaign["config"]) if campaign else {})
        rules_text, max_words = playbook.writer_rules(db, run, "Email writer"), playbook.rule_int(db, run, "email_words", 150)
        earlier = [{"subject": r["title"], "status": r["state"], "text": r["body"][:600]}
                   for r in run(db, "SELECT title, body, state FROM growth_items WHERE lead_id=? AND kind='outreach' AND state IN ('approved', 'done') ORDER BY id DESC LIMIT 3", (lead_id,))]
    if purpose in ("Follow-up", "Last follow-up", "Reply") and not earlier:
        raise ValueError("There is no approved or sent message to follow up on yet. Draft a first contact instead.")
    their_subject = ""
    if purpose == "Reply":
        text = str(payload.get("reply_text") or "").strip()
        if not text:
            raise ValueError("There is no reply to answer.")
        their_subject = __import__("re").sub(r"^\s*((re|fw|fwd)\s*:\s*)+", "", str(payload.get("reply_subject") or ""), flags=__import__("re").I).strip()
        earlier = list(reversed(earlier)) + [{"subject": their_subject, "status": "their reply", "text": text[:1500]}]
    with connect() as db:
        example = playbook.email_model(db, run) if purpose == "First contact" else None
        news = playbook.account_note(db, run, lead["company"])
    draft = _format_draft(lead, service) if purpose == "First contact" else None
    if draft is None:
        reserve_ai_draft()
        draft = ai_draft.write_draft({**dict(lead), "recent_news": news}, service, purpose, room["room_notes"] if room else "", earlier, guidance.strip(), focus, rules_text, max_words, example)
    if purpose == "Reply":
        draft["title"] = ("Re: " + (their_subject or (earlier[0]["subject"] if earlier else "") or draft["title"]))[:ai_draft.SUBJECT_MAX]
    with connect() as db:
        item = growth.save_item(db, run, None, {"service": service, "kind": "outreach", "lead_id": lead_id, "title": draft["title"],
                                                "body": draft["body"], "channel": "Email", "label": purpose, "due": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
        growth.event(db, run, service, item["id"], lead_id, "ai_drafted", {"title": item["title"], "kind": "outreach", "model": draft["model"], "purpose": purpose,
                                                                            "knowledge_pack": draft.get("knowledge_pack", "")})
    if purpose == "First contact":
        _note_format(item["id"], draft, service)
    return item


def edit_draft(item_id: int, instruction: str) -> dict:
    """The owner's instruction applied to one email still waiting for approval; the same draft is updated."""
    with provider_search.DRAFT_LOCK, connect() as db:
        item = run(db, "SELECT * FROM growth_items WHERE id=? AND kind='outreach' AND channel='Email' AND state='pending'", (item_id,)).fetchone()
        if not item:
            raise ValueError("That draft is no longer waiting for approval.")
        lead = run(db, "SELECT * FROM leads WHERE id=?", (item["lead_id"],)).fetchone() if item["lead_id"] else None
        rules_text, max_words = playbook.writer_rules(db, run, "Email writer"), playbook.rule_int(db, run, "email_words", 150)
    reserve_ai_draft()
    draft = ai_draft.revise_draft(dict(lead) if lead else {}, item["service"], item["title"], item["body"], instruction, rules_text, max_words)
    # Sir, 1 Dec: an edit about capitals turned "Steel review for Aliens Group's new towers" into "Steel review for Bar
    # Bending Schedules". The subject only changes when the instruction is about it, and never loses the company it named.
    import subject_lab
    company = dict(lead).get("company", "") if lead else ""
    short = subject_lab.short_company(company).lower()
    about_subject = __import__("re").search(r"subject|title|heading|re:|caps|capital", instruction, __import__("re").I)
    if not about_subject or (short and short in str(item["title"]).lower() and short not in draft["title"].lower()):
        draft["title"] = subject_lab.clean(item["title"], company)
    with connect() as db:
        changed = run(db, "UPDATE growth_items SET title=?, body=?, revision=revision+1, updated_at=? WHERE id=? AND state='pending'",
                      (draft["title"], draft["body"], now(), item_id))
        if changed.rowcount != 1:
            raise ValueError("That draft was approved or changed meanwhile; it was left as it is.")
        growth.event(db, run, item["service"], item_id, item["lead_id"], "ai_edited", {"title": draft["title"], "kind": "outreach", "instruction": instruction[:300]})
    return draft


def rewrite_draft(item_id: int) -> dict:
    """A first email still waiting for approval, written again from the owner's model email; the same draft is updated."""
    with provider_search.DRAFT_LOCK, connect() as db:
        item = run(db, "SELECT * FROM growth_items WHERE id=? AND kind='outreach' AND channel='Email' AND state='pending'", (item_id,)).fetchone()
        if not item or not item["lead_id"]:
            raise ValueError("That draft is no longer waiting for approval.")
        lead = run(db, "SELECT * FROM leads WHERE id=?", (item["lead_id"],)).fetchone()
        if not lead or lead["review_decision"] != "active":
            raise ValueError("The lead is no longer active.")
        example = playbook.email_model(db, run)
        service = item["service"]
        room = run(db, "SELECT room_notes FROM growth_leads WHERE lead_id=?", (lead["id"],)).fetchone()
        campaign = run(db, "SELECT config FROM agent_campaigns WHERE service=?", (service,)).fetchone()
        focus = ai_draft.campaign_focus(json.loads(campaign["config"]) if campaign else {})
        rules_text, max_words = playbook.writer_rules(db, run, "Email writer"), playbook.rule_int(db, run, "email_words", 150)
        news = playbook.account_note(db, run, lead["company"])
    draft = _format_draft(lead, service)
    if draft is None:
        if not example:
            raise ValueError("There is no approved email to copy yet.")
        reserve_ai_draft()
        draft = ai_draft.write_draft({**dict(lead), "recent_news": news}, service, "First contact", room["room_notes"] if room else "", [], "", focus, rules_text, max_words, example)
    with connect() as db:
        tested = None if draft.get("code") else run(db, "SELECT subject FROM pb_subject_use WHERE item_id=?", (item_id,)).fetchone()  # a tested line stays, except under a format
        if draft.get("code"):
            run(db, "DELETE FROM pb_subject_use WHERE item_id=?", (item_id,))
        title = tested["subject"] if tested else draft["title"]
        changed = run(db, "UPDATE growth_items SET title=?, body=?, revision=revision+1, updated_at=? WHERE id=? AND state='pending'",
                      (title, draft["body"], now(), item_id))
        if changed.rowcount != 1:
            raise ValueError("That draft was approved or changed meanwhile; it was left as it is.")
        growth.event(db, run, service, item_id, lead["id"], "ai_redrafted", {"title": title, "kind": "outreach", "model": draft["model"]})
    _note_format(item_id, draft, service)
    return draft


def finish_search(run_id: int, meter: provider_search.Meter, error: str = "") -> None:
    """Record every provider request the search attempted, including failed ones."""
    with connect() as db:
        month = run(db, "SELECT month FROM search_runs WHERE id=?", (run_id,)).fetchone()["month"]
        for provider, operation in meter.calls:
            run(db, "INSERT INTO provider_usage (run_id, month, provider, operation, created_at) VALUES (?, ?, ?, ?, ?)",
                (run_id, month, provider, operation, now()))
        run(db, "UPDATE search_runs SET status=?, actual_json=?, error=?, finished_at=? WHERE id=?",
            ("failed" if error else "completed", json.dumps(meter.totals()), error[:500], now(), run_id))


def search_inputs(service: str) -> tuple[set, int]:
    """What a company search needs so it brings only new companies: the Apollo IDs already saved for this offering
    (whatever their review state) and the results page where the last search stopped."""
    with connect() as db:
        run(db, "CREATE TABLE IF NOT EXISTS lead_search_cursor (service TEXT PRIMARY KEY, page INTEGER NOT NULL DEFAULT 1)")
        seen = {row["source_id"].split("/", 1)[1] for row in run(db, "SELECT source_id FROM leads WHERE service=?", (service,))
                if row["source_id"].startswith("apollo/")}
        row = run(db, "SELECT page FROM lead_search_cursor WHERE service=?", (service,)).fetchone()
    return seen, (row["page"] if row else 1)


def persist_discovery(service, discovery, cursor=None):
    """cursor: where the next search starts, if not the workspace's own (the daily search keeps its own place)."""
    if isinstance(discovery.get("next_page"), int):
        with connect() as db:
            run(db, "CREATE TABLE IF NOT EXISTS lead_search_cursor (service TEXT PRIMARY KEY, page INTEGER NOT NULL DEFAULT 1)")
            run(db, "INSERT INTO lead_search_cursor (service, page) VALUES (?, ?) ON CONFLICT(service) DO UPDATE SET page=excluded.page",
                (cursor or service, max(1, discovery["next_page"])))
    companies = discovery["companies"]
    inserted = 0
    lead_ids = []
    skipped = discovery.get("skipped_reviewed", 0)
    no_email = 0
    with connect() as db:
        for company in companies:
            existing = run(db, "SELECT id, review_decision FROM leads WHERE service=? AND source_id=?", (service, company["source_id"])).fetchone()
            if existing and existing["review_decision"] != "active":
                skipped += 1  # A rejected or archived candidate keeps its saved record unchanged.
                continue
            if run(db, "SELECT 1 FROM leads WHERE LOWER(company)=LOWER(?) AND review_reason='partner' LIMIT 1", (company["company"],)).fetchone():
                skipped += 1  # Kunal Arora is already in touch with this company (sir, 30 Nov)
                continue
            if not growth.full_name(company.get("contact_name")):
                no_email += 1  # no person's full name, no lead (sir, 29 Nov); counted with those not found
                continue
            # Apollo leads are checked before they come in (sir, 29 Nov: no junk): the email (already verified by Apollo's
            # people match) must be at this company, not at another organisation; a missing country comes from the email.
            import ai_draft
            import lead_check
            email = str(company.get("email") or "")
            if email and ai_draft.contact_domain_mismatch(company) and not lead_check.same_company(company["company"], "", email.rsplit("@", 1)[-1].lower()):
                no_email += 1
                continue
            if not company.get("country"):
                company["country"] = lead_check.country_from_domain(email)
            screened = bool(company.get("ai_screened"))
            cur = run(db, """INSERT INTO leads
                (service, source_id, company, category, city, country, email, phone, website, source_url, contact_name, contact_title, evidence_url, ai_screened,
                 match_reason, ai_reason, ai_model, screened_at, discovered_at, updated_at, contact_linkedin, company_linkedin, company_facebook, company_twitter,
                 contact_photo, company_logo, contact_phone, company_size)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(service, source_id) DO UPDATE SET
                company_size=CASE WHEN excluded.company_size <> '' THEN excluded.company_size ELSE leads.company_size END,
                contact_phone=CASE WHEN excluded.contact_phone <> '' THEN excluded.contact_phone ELSE leads.contact_phone END,
                contact_photo=CASE WHEN excluded.contact_photo <> '' THEN excluded.contact_photo ELSE leads.contact_photo END,
                company_logo=CASE WHEN excluded.company_logo <> '' THEN excluded.company_logo ELSE leads.company_logo END,
                contact_linkedin=CASE WHEN excluded.contact_linkedin <> '' THEN excluded.contact_linkedin ELSE leads.contact_linkedin END,
                company_linkedin=CASE WHEN excluded.company_linkedin <> '' THEN excluded.company_linkedin ELSE leads.company_linkedin END,
                company_facebook=CASE WHEN excluded.company_facebook <> '' THEN excluded.company_facebook ELSE leads.company_facebook END,
                company_twitter=CASE WHEN excluded.company_twitter <> '' THEN excluded.company_twitter ELSE leads.company_twitter END,
                company=excluded.company,
                category=CASE WHEN excluded.category <> 'business' THEN excluded.category ELSE leads.category END,
                city=CASE WHEN excluded.city <> '' THEN excluded.city ELSE leads.city END,
                country=CASE WHEN excluded.country <> '' THEN excluded.country ELSE leads.country END,
                email=COALESCE(excluded.email, leads.email), phone=COALESCE(excluded.phone, leads.phone),
                website=excluded.website, source_url=excluded.source_url,
                contact_name=CASE WHEN excluded.contact_name <> '' THEN excluded.contact_name ELSE leads.contact_name END,
                contact_title=CASE WHEN excluded.contact_title <> '' THEN excluded.contact_title ELSE leads.contact_title END,
                evidence_url=excluded.evidence_url,
                ai_screened=CASE WHEN excluded.ai_screened=1 THEN 1 ELSE leads.ai_screened END,
                match_reason=CASE WHEN excluded.match_reason <> '' THEN excluded.match_reason ELSE leads.match_reason END,
                ai_reason=CASE WHEN excluded.ai_screened=1 THEN excluded.ai_reason ELSE leads.ai_reason END,
                ai_model=CASE WHEN excluded.ai_screened=1 THEN excluded.ai_model ELSE leads.ai_model END,
                screened_at=CASE WHEN excluded.ai_screened=1 THEN excluded.screened_at ELSE leads.screened_at END,
                updated_at=excluded.updated_at""",
                (service, company["source_id"], company["company"], company["category"], company["city"], company["country"], company["email"], company["phone"], company["website"], company["source_url"], company.get("contact_name", ""), company.get("contact_title", ""), company.get("evidence_url", ""), int(screened),
                 company.get("match_reason", ""), company.get("ai_reason", "") if screened else "", company.get("ai_model", "") if screened else "", now() if screened else "", now(), now(),
                 *(company.get(field, "") for field in provider_search.LEAD_EXTRA_FIELDS)))
            lead_id = existing["id"] if existing else run(db, "SELECT id FROM leads WHERE service=? AND source_id=?", (service, company["source_id"])).fetchone()["id"]
            if company.get("no_contact") and not company.get("email") and not (company.get("phone") or company.get("contact_phone")):
                # No verified email: kept hidden so the company is never shown and never looked up (paid) again.
                run(db, "UPDATE leads SET review_decision='archived', review_reason='no_contact', reviewed_at=?, updated_at=? WHERE id=? AND email IS NULL",
                    (now(), now(), lead_id))
                no_email += 1
                continue
            if company.get("email") and str(company["source_id"]).startswith("apollo/"):
                run(db, "UPDATE leads SET email_check='verified' WHERE id=? AND email_check=''", (lead_id,))
            lead_ids.append(lead_id)
            log_event(db, lead_id, service, "found_again" if existing else "discovered",
                      {"source": discovery.get("source", "OpenStreetMap"), "match_reason": company.get("match_reason", ""), "ai_screened": screened})
            inserted += int(existing is None and cur.rowcount > 0)
    return {"found": len(companies) - no_email, "no_email": no_email, "added": inserted, "source": discovery.get("source", "OpenStreetMap"), "coverage": discovery["coverage"], "warnings": discovery.get("warnings", []), "usage": discovery.get("usage"), "skipped_reviewed": skipped, "lead_ids": lead_ids}


def log_event(db, lead_id: int, service: str, event: str, detail: dict) -> None:
    run(db, "INSERT INTO lead_events (lead_id, service, event, detail_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (lead_id, service, event, json.dumps(detail), now()))


def storage_info(db) -> dict:
    """Non-secret description of where data is stored, for checking a deployment."""
    counts = {table: run(db, f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] for table in ("leads", "lead_events", "search_runs", "provider_usage")}
    if DATABASE_URL:
        host = urllib.parse.urlparse(DATABASE_URL).hostname or ""
        return {"database": "postgresql", "server_version": run(db, "SHOW server_version").fetchone()["server_version"],
                "render_internal_host": host.startswith("dpg-") and "." not in host, "row_counts": counts}
    return {"database": "sqlite", "data_directory_is_mount": os.path.ismount(DB_PATH.parent),
            "note": "SQLite keeps data only if its directory is on a persistent disk.", "row_counts": counts}


def get_icp(db, service: str) -> dict:
    row = run(db, "SELECT * FROM icps WHERE service = ?", (service,)).fetchone()
    result = dict(row)
    result["categories"] = json.loads(result["categories"])
    profile = json.loads(result["profile_json"] or "{}")
    if not profile.get("countries"):
        profile["countries"] = list(COUNTRIES.values())
    for key in ("employee_min", "employee_max", "titles", "keywords", "exclusions", "goal"):
        profile.setdefault(key, "")
    result.update(profile)
    result["search_mode"] = "Apollo + Brave" if (os.environ.get("APOLLO_API_KEY") or os.environ.get("BRAVE_SEARCH_API_KEY")) else "OpenStreetMap city samples"
    result["enrichment_enabled"] = os.environ.get("APOLLO_ENRICH_DETAILS") == "1"
    result["ai_qualification_enabled"] = bool(os.environ.get("GEMINI_API_KEY"))
    result["review_reasons"] = REVIEW_REASONS
    return result


def find_companies(icp: dict) -> dict:
    # Search only the selected countries with available city-sample adapters.
    # Public Overpass is not suitable for country-wide bulk prospecting.
    filters = list(dict.fromkeys(pair for category in icp["categories"] for pair in CATEGORIES[category]))
    companies = []
    coverage = []
    supported_count = 0
    endpoint = OVERPASS
    for country_name in icp["countries"]:
        location = LOCATION_BY_COUNTRY.get(country_name)
        if not location:
            coverage.append({"country": country_name, "city": None, "found": 0, "error": "No discovery provider connected for this country."})
            continue
        country, city, lat, lon = location
        if supported_count:
            time.sleep(1)
        supported_count += 1
        selectors = "".join(f'  nwr(around:12000,{lat},{lon})["{key}"="{value}"]["name"];\n' for key, value in filters)
        query = f"[out:json][timeout:20];\n(\n{selectors});\nout center 40;"
        data = urllib.parse.urlencode({"data": query}).encode()
        try:
            try:
                result = public_get(endpoint, data=data)
            except MapConnectionError as primary_error:
                if endpoint == OVERPASS_BACKUP:
                    raise
                # Switch once for this search, not for HTTP errors such as 429.
                endpoint = OVERPASS_BACKUP
                try:
                    result = public_get(endpoint, data=data)
                except RuntimeError as backup_error:
                    raise RuntimeError(f"Primary connection failed: {primary_error} Backup failed: {backup_error}") from backup_error
        except RuntimeError as exc:
            coverage.append({"country": country, "city": city, "found": 0, "error": str(exc)})
            continue
        count = 0
        for element in result.get("elements", []):
            tags = element.get("tags", {})
            name = tags.get("name", "").strip()
            if not name:
                continue
            email = tags.get("contact:email") or tags.get("email") or None
            phone = tags.get("contact:phone") or tags.get("phone") or None
            website = tags.get("contact:website") or tags.get("website") or None
            if website and not website.startswith(("https://", "http://")):
                website = None
            companies.append({
                "source_id": f'{element["type"]}/{element["id"]}',
                "company": name[:200], "category": next((tags.get(k) for k, _ in filters if tags.get(k)), "business")[:100],
                "city": city, "country": country,
                "email": email[:254] if email else None, "phone": phone[:100] if phone else None,
                "website": website[:500] if website else None,
                "source_url": f'https://www.openstreetmap.org/{element["type"]}/{element["id"]}',
                "match_reason": f"OpenStreetMap lists it as a {next((tags.get(k) for k, _ in filters if tags.get(k)), 'business')} within 12 km of {city}.",
            })
            count += 1
        coverage.append({"country": country, "city": city, "found": count})
    if not supported_count:
        raise ValueError("No search provider is connected for the selected countries. The free prototype currently searches USA, UAE, Saudi Arabia, India and Singapore city samples.")
    if not any("error" not in item for item in coverage):
        first_error = next(item["error"] for item in coverage if item["city"])
        raise RuntimeError(f"All supported public-map searches failed. First error: {first_error}")
    return {"companies": companies, "coverage": coverage}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code='-', size='-'):
        # OAuth callback codes and state must never appear in access logs.
        self.log_message('%s %s %s', getattr(self, 'command', ''), urllib.parse.urlparse(self.path).path, code)

    def do_HEAD(self) -> None:
        # Hosting probes use HEAD before the browser supplies demo credentials.
        if urllib.parse.urlparse(self.path).path != "/":
            self.send_response(404)
        else:
            self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def end_headers(self):
        # A sign-in in use is renewed on the way out, so it lasts SESSION_SECONDS from the last visit.
        renew, self._renew_session = getattr(self, "_renew_session", None), None
        if renew:
            self.send_header("Set-Cookie", self.session_cookie(renew, SESSION_SECONDS))
        super().end_headers()

    def authorized(self) -> bool:
        self._renew_session = None  # one handler can serve several requests on a kept-alive connection
        if PUBLIC_NO_AUTH or not (AUTH_USER and AUTH_PASSWORD):
            return True
        value = self.headers.get("Authorization", "")
        try:
            scheme, token = value.split(" ", 1)
            if scheme.lower() != "basic":
                raise ValueError("Unsupported authentication")
            decoded = base64.b64decode(token, validate=True).decode("utf-8")
            user, password = decoded.split(":", 1)
            if hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD):
                return True
        except (ValueError, UnicodeError, binascii.Error):
            pass
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            token = cookie["voxel1_session"].value if "voxel1_session" in cookie else ""
        except Exception:
            token = ""
        if token and signed_session_ok(token):
            if int(token.split(".", 1)[0]) - time.time() < SESSION_SECONDS - SESSION_RENEW_AFTER:
                self._renew_session = signed_session(int(time.time()) + SESSION_SECONDS)
            return True
        with session_lock:
            expires = sessions.get(token, 0) if token else 0
            if expires > time.time():
                if expires - time.time() < SESSION_SECONDS - SESSION_RENEW_AFTER:
                    sessions[token] = time.time() + SESSION_SECONDS
                    self._renew_session = token
                return True
            if token:
                sessions.pop(token, None)
        if not urllib.parse.urlparse(self.path).path.startswith("/api/"):
            self.send_response(302)
            self.send_header("Location", "/login")
        else:
            self.send_response(401)
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def session_cookie(self, token: str, max_age: int) -> str:
        host = self.headers.get("Host", "")
        secure = self.headers.get("X-Forwarded-Proto", "").lower() == "https" or not host.startswith(("localhost", "127.0.0.1"))
        # Lax, not Strict: opening the app from a link (WhatsApp, email) keeps the sign-in; cross-site writes are still
        # refused by same_origin_write.
        return f"voxel1_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}" + ("; Secure" if secure else "")

    def same_origin_write(self) -> bool:
        # Reject browser-initiated cross-site writes, including a form POST.
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site" or (
            origin and origin not in (f"https://{host}", f"http://{host}")
        ):
            self.respond(403, {"error": "Cross-site requests are not allowed."})
            return False
        return True

    def respond(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def apollo_phone(self) -> None:
        """Apollo posts a person's revealed mobile here (no sign-in); only a request carrying our secret is accepted."""
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        secret = os.environ.get("APOLLO_WEBHOOK_SECRET", "")
        token = (query.get("token") or [""])[0]
        if not secret or not hmac.compare_digest(token.encode(), secret.encode()):
            return self.respond(403, {"error": "Not allowed."})
        service, source_id = (query.get("service") or [""])[0], (query.get("lead") or [""])[0]
        if service not in SERVICES or not source_id.startswith("apollo/"):
            return self.respond(400, {"error": "Unknown lead."})
        try:
            number = provider_search.best_mobile(self.read_json())
        except (ValueError, json.JSONDecodeError):
            return self.respond(400, {"error": "Invalid body."})
        saved = False
        if number:
            with connect() as db:
                row = run(db, "SELECT id FROM leads WHERE service=? AND source_id=?", (service, source_id)).fetchone()
                if row:
                    run(db, "UPDATE leads SET contact_phone=?, updated_at=? WHERE id=?", (number[:40], now(), row["id"]))
                    log_event(db, row["id"], service, "mobile_revealed", {"source": "Apollo"})
                    saved = True
        self.respond(200, {"ok": True, "saved": saved})

    def read_optional_json(self) -> dict:
        return self.read_json() if int(self.headers.get("Content-Length", "0") or 0) else {}

    def read_json(self, limit: int = 40000) -> dict:
        size = int(self.headers.get("Content-Length", "0"))
        if size < 1 or size > limit:
            raise ValueError("Invalid request size.")
        payload = json.loads(self.rfile.read(size))
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        return payload

    def service_from_path(self, parts: list[str]) -> str:
        if len(parts) < 3 or parts[2] not in SERVICES:
            raise ValueError("Choose Training or BIM Services.")
        return parts[2]

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/outlook/callback":
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            browser = cookies["outlook_browser"].value if "outlook_browser" in cookies else ""
            try:
                outlook.callback(sys.modules[__name__], urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query), browser)
            except (ValueError, RuntimeError):
                # Do not echo authorization codes, provider errors, or query values.
                return self.respond(400, {"error": "Outlook connection failed. Use the requested mailbox, verify Microsoft permissions, then start Connect Outlook again."})
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "outlook_browser=; Path=/api/outlook; HttpOnly; SameSite=Lax; Max-Age=0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/linkedin/callback":
            # LinkedIn sends the page admin back here after Allow; the state and a browser cookie prove it is our request.
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            browser = cookies["linkedin_browser"].value if "linkedin_browser" in cookies else ""
            try:
                linkedin.callback(sys.modules[__name__], urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query), browser)
            except (ValueError, RuntimeError) as exc:
                return self.respond(400, {"error": "LinkedIn connection failed: " + str(exc)})
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "linkedin_browser=; Path=/api/linkedin; HttpOnly; SameSite=Lax; Max-Age=0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/public/answers.json":
            # Unauthenticated: the approved answer pages, for voxel1.com to publish by itself (sir, 1 Dec). Public text only.
            import aeo_pages
            with closing(connect()) as db:
                body = json.dumps(aeo_pages.feed(db, run), ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/version":
            # Unauthenticated so an uptime check can confirm the deployed build; no secrets or data.
            return self.respond(200, {"commit": git_commit()})
        if path == "/api/status":
            # Unauthenticated: counts and step errors only, no names, emails or text (sir, 3 Dec: "check yourself").
            return self.respond(200, __import__("ops_status").status(connect, run))
        if path == "/api/cron/tick":
            # Vercel's scheduler calls this every minute with "Bearer <CRON_SECRET>"; it replaces the always-on worker thread.
            secret = os.environ.get("CRON_SECRET", "")
            if not secret or not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
                return self.respond(401, {"error": "Not allowed."})
            return self.respond(200, cron_tick())
        if path.startswith("/media/own/") and path.endswith(".jpg"):
            # Unauthenticated so Instagram can fetch the image of an approved post; the token is random and per upload.
            try:
                tail = path[len("/media/own/"):-4]
                with closing(connect()) as db:
                    # /media/own/story/<token>.jpg: that carousel slide made into a 9:16 story picture.
                    body = own_posts.public_jpeg(db, run, tail.removeprefix("story/"), story=tail.startswith("story/"))
            except LookupError:
                return self.respond(404, {"error": "Not found."})
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/login":
            body = (ROOT / "web" / "login.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not self.authorized():
            return
        if path in ("/outlook-setup", "/draft-rhythm-guide"):
            body = (ROOT / ("OUTLOOK_SETUP.md" if path == "/outlook-setup" else "DRAFT_RHYTHM_GUIDE.md")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/" or path in ("/app.js", "/style.css", "/extra.css"):
            filename = "index.html" if path == "/" else path[1:]
            mime = "text/html" if filename.endswith(".html") else "text/javascript" if filename.endswith(".js") else "text/css"
            body = (ROOT / "web" / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            # The script and styles carry a version (?v=): the phone keeps them until the next deploy instead of
            # downloading them again on every open (sir, 29 Nov: slow to open). The page itself is never kept.
            self.send_header("Cache-Control", "private, max-age=31536000, immutable" if path != "/" and "?v=" in self.path else "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/voxel1-icon.png":
            # The Voxel1 mark, top left of every page.
            body = (ROOT / "web" / "voxel1-icon.png").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/fonts/") and path[7:].replace("-", "").replace(".", "").isalnum() and path.endswith(".woff2"):
            # The site's own typefaces (Inter, Inter Tight; SIL Open Font License, see web/fonts/*-OFL.txt).
            font = ROOT / "web" / "fonts" / path[7:]
            if font.is_file():
                body = font.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "font/woff2")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
                self.end_headers()
                self.wfile.write(body)
                return
        parts = path.strip("/").split("/")
        if len(parts) == 5 and parts[:3] == ["api", "growth", "own-posts"] and parts[4].endswith(".img"):
            try:
                with closing(connect()) as db:
                    body, mime = own_posts.image(db, run, parts[3], parts[4][:-4])
            except LookupError:
                return self.respond(404, {"error": "Image not found."})
            self.send_response(200)
            self.send_header("Content-Type", mime)
            # The address carries the post's revision (?r=N), so a changed image has a new address: kept by the browser
            # instead of downloaded again on every redraw (sir, 3 Dec: clicks ignored while pictures reloaded).
            self.send_header("Cache-Control", "private, max-age=31536000, immutable" if "r=" in urllib.parse.urlparse(self.path).query else "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if len(parts) == 5 and parts[:3] == ["api", "growth", "style-samples"] and parts[3] in SERVICES and parts[4].endswith(".jpg"):
            with connect() as db:
                row = run(db, "SELECT image FROM content_style_samples WHERE service=? AND id=?", (parts[3], parts[4][:-4])).fetchone()
            if not row:
                return self.respond(404, {"error": "Sample not found."})
            body = base64.b64decode(row["image"])
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "private, max-age=3600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if len(parts) == 4 and parts[:3] == ["api", "growth", "graphics"] and parts[3].endswith((".svg", ".png")) and parts[3][:-4].isdigit():
            with connect() as db:
                item = run(db, "SELECT * FROM growth_items WHERE id=? AND kind='content' AND channel IN ('LinkedIn','Instagram','Facebook')", (int(parts[3][:-4]),)).fetchone()
                meta = item and run(db, "SELECT graphic FROM content_workflow WHERE item_id=?", (item["id"],)).fetchone()
                custom = item and run(db, "SELECT image_data, slide_images FROM content_rhythm_posts WHERE item_id=?", (item["id"],)).fetchone()
            if not item:
                return self.respond(404, {"error": "Graphic draft not found."})
            requested = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("revision", [""])[0]
            if requested and requested != str(item["revision"]):
                return self.respond(409, {"error": "Graphic changed. Reload before reviewing."})
            # Any edit makes a new revision, so a link naming the current one can stay in the phone's cache;
            # without it the feed downloaded the graphic again on every redraw.
            cache = "private, max-age=604800, immutable" if requested else "no-store"
            slide = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("slide", [""])[0]
            slide = int(slide) if slide.isdigit() else 1
            # The AI image for this slide: the cover, or a carousel slide made from it.
            ai_slides = json.loads(custom["slide_images"]) if custom and custom["slide_images"] else []
            png = (custom["image_data"] if slide == 1 else ai_slides[slide - 2] if 2 <= slide <= len(ai_slides) + 1 else "") if custom else ""
            if parts[3].endswith(".png"):
                if not png:
                    return self.respond(404, {"error": "Custom graphic is not ready."})
                body = base64.b64decode(png)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", cache)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            graphic = json.loads(meta["graphic"]) if meta and meta["graphic"] else None
            if png:
                width, height = struct.unpack(">II", base64.b64decode(png[:32])[16:24])  # any Agent settings image size
                body = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><image width="{width}" height="{height}" href="data:image/png;base64,' + png + '"/></svg>').encode()
            elif slide >= 2:  # carousel slides after the cover, before (or without) AI slides
                try:
                    body = draft_outputs.slide_svg(item["title"], item["body"], graphic, item["service"], slide).encode()
                except ValueError:
                    return self.respond(404, {"error": "No such slide."})
            else:
                body = draft_outputs.graphic_svg(item["title"], item["body"], graphic, item["service"]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; style-src 'unsafe-inline'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts == ["api", "boot"]:
            # Everything the app needs to open, in one request on one connection (sir, 29 Nov: 10-30 s to open was
            # 15 separate requests, each possibly a new server copy with its own database connection).
            with connect() as db:
                shared = leads_shared(db)
                return self.respond(200, {"growth": growth_payload(db), "budget": budget_status(db), "playbook": playbook.snapshot(db, run),
                                          "icp": {s: get_icp(db, s) for s in SERVICES}, "leads": {s: leads_payload(db, s, shared) for s in SERVICES},
                                          "lead_states": lead_status.states(db, run), "email_plans": (plans := email_plan.plans(db, run)), "email_day": email_plan.day(db, run, plans)})
        if parts == ["api", "growth"]:
            with connect() as db:
                return self.respond(200, growth_payload(db))
        if parts == ["api", "playbook"]:
            with connect() as db:
                return self.respond(200, playbook.snapshot(db, run))
        if parts == ["api", "budget"]:
            with connect() as db:
                return self.respond(200, budget_status(db))
        if parts == ["api", "system"]:
            with connect() as db:
                return self.respond(200, storage_info(db))
        try:
            if parts[:2] != ["api", "services"]:
                return self.respond(404, {"error": "Not found"})
            service = self.service_from_path(parts)
            with connect() as db:
                if len(parts) == 4 and parts[3] == "icp":
                    return self.respond(200, get_icp(db, service))
                if len(parts) == 4 and parts[3] == "leads":
                    return self.respond(200, leads_payload(db, service))
                if len(parts) == 6 and parts[3] == "leads" and parts[5] == "history":
                    rows = run(db, "SELECT event, detail_json, created_at FROM lead_events WHERE lead_id=? AND service=? ORDER BY id DESC", (int(parts[4]), service)).fetchall()
                    history = [{"event": row["event"], "detail": json.loads(row["detail_json"]), "created_at": row["created_at"]} for row in rows]
                    history += growth.lead_history(db, run, service, int(parts[4]))
                    return self.respond(200, sorted(history, key=lambda item: item["created_at"], reverse=True))
        except ValueError as exc:
            return self.respond(400, {"error": str(exc)})
        self.respond(404, {"error": "Not found"})

    def do_PUT(self) -> None:
        if not self.authorized() or not self.same_origin_write():
            return
        if self.growth_write("PUT"):
            return
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        try:
            service = self.service_from_path(parts)
            if parts[:2] != ["api", "services"] or parts[3:] != ["icp"]:
                return self.respond(404, {"error": "Not found"})
            icp = validate_icp(self.read_json())
            with connect() as db:
                profile = {key: icp[key] for key in ("countries", "employee_min", "employee_max", "titles", "keywords", "exclusions", "goal")}
                run(db, "UPDATE icps SET name=?, country=?, city=?, categories=?, notes=?, profile_json=?, updated_at=? WHERE service=?",
                           (icp["name"], icp["country"], icp["city"], json.dumps(icp["categories"]), icp["notes"], json.dumps(profile), now(), service))
                return self.respond(200, get_icp(db, service))
        except (ValueError, json.JSONDecodeError) as exc:
            self.respond(400, {"error": str(exc)})

    def client_ip(self) -> str:
        """Address for the login limiter. Behind Render's proxy every request arrives from the
        proxy, so use the X-Forwarded-For entry appended by the trusted hop instead."""
        direct = getattr(self, "client_address", ("unknown",))[0]
        try:
            hops = int(os.environ.get("VOXEL1_TRUSTED_PROXY_HOPS", "1" if os.environ.get("RENDER") else "0"))
        except ValueError:
            hops = 0
        chain = [v.strip() for v in self.headers.get("X-Forwarded-For", "").split(",") if v.strip()]
        # Entries left of the trusted hops are client-supplied and could be spoofed.
        return chain[-hops] if hops > 0 and len(chain) >= hops else direct

    def do_POST(self) -> None:
        if urllib.parse.urlparse(self.path).path == "/api/login":
            if not self.same_origin_write():
                return
            remote = self.client_ip()
            with session_lock:
                recent = [attempt for attempt in failed_logins.get(remote, []) if time.time() - attempt < 60]
                failed_logins[remote] = recent
                if len(recent) >= 5:
                    return self.respond(429, {"error": "Too many sign-in attempts. Try again in a minute."})
            try:
                payload = self.read_json()
                user = str(payload.get("username", ""))
                password = str(payload.get("password", ""))
            except (ValueError, json.JSONDecodeError):
                return self.respond(400, {"error": "Enter username and password."})
            if not AUTH_USER or not AUTH_PASSWORD or not (hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD)):
                with session_lock:
                    failed_logins.setdefault(remote, []).append(time.time())
                return self.respond(401, {"error": "Invalid username or password."})
            token = signed_session(int(time.time()) + SESSION_SECONDS) if SESSION_SECRET else secrets.token_urlsafe(32)
            with session_lock:
                failed_logins.pop(remote, None)
                expired = [key for key, expiry in sessions.items() if expiry <= time.time()]
                for key in expired:
                    sessions.pop(key, None)
                if len(sessions) >= 100:
                    sessions.clear()
                if not SESSION_SECRET:
                    sessions[token] = time.time() + SESSION_SECONDS
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", self.session_cookie(token, SESSION_SECONDS))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if urllib.parse.urlparse(self.path).path == "/api/apollo/phone":
            return self.apollo_phone()
        if not self.authorized() or not self.same_origin_write():
            return
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if parts[:2] == ["api", "outlook"]:
            try:
                payload = self.read_json()
                outlook.require_private(sys.modules[__name__])
                import sellers
                account = sellers.account_of(int(payload["seller"])) if str(payload.get("seller") or "").isdigit() else 1
                if parts[2:] == ["connect"]:
                    url, browser = outlook.begin(sys.modules[__name__], account)
                    body = json.dumps({"url": url}).encode()
                    self.send_response(200)
                    secure = "; Secure" if os.environ.get("OUTLOOK_REDIRECT_URI", "").startswith("https:") else ""
                    self.send_header("Set-Cookie", f"outlook_browser={browser}; Path=/api/outlook; HttpOnly; SameSite=Lax; Max-Age=600{secure}")
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parts[2:] == ["test"]:
                    return self.respond(200, outlook.test_email(sys.modules[__name__], account))
                if parts[2:] == ["queue"]:
                    return self.respond(200, outlook.queue(sys.modules[__name__], payload))
                if parts[2:] == ["disconnect"]:
                    with outlook.LOCK, connect() as db:
                        run(db, "DELETE FROM outlook_account WHERE id=?", (account,))
                        run(db, "UPDATE outlook_queue SET state='cancelled', result='Outlook disconnected.' WHERE state='queued' AND sender=?", (account,))
                        growth.event(db, run, "global", None, None, "outlook_disconnected", {"sender": outlook.mailbox(sys.modules[__name__], account)[0]})
                    return self.respond(200, {"message": "Disconnected. Queued emails cancelled; a submission already in flight may finish."})
                if parts[2:] == ["cancel"]:
                    with connect() as db:
                        cancelled = run(db, "UPDATE outlook_queue SET state='cancelled', result='Cancelled by owner.' WHERE id=? AND state='queued' RETURNING id", (payload.get("id", ""),)).fetchone()
                        if cancelled:
                            growth.event(db, run, "global", None, None, "outlook_cancelled", {"queue_id": cancelled["id"]})
                    return self.respond(200, {"message": "Cancelled if still queued. A submission already in flight cannot be recalled."})
                return self.respond(404, {"error": "Unknown Outlook action."})
            except (ValueError, RuntimeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:2] == ["api", "linkedin"]:
            # The company LinkedIn Page: connect (a page admin allows access once), check its name, disconnect.
            try:
                self.read_optional_json()
                linkedin.require_private(sys.modules[__name__])
                if parts[2:] == ["connect"]:
                    url, browser = linkedin.begin(sys.modules[__name__])
                    body = json.dumps({"url": url}).encode()
                    self.send_response(200)
                    secure = "; Secure" if linkedin.redirect_uri().startswith("https:") else ""
                    self.send_header("Set-Cookie", f"linkedin_browser={browser}; Path=/api/linkedin; HttpOnly; SameSite=Lax; Max-Age=600{secure}")
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parts[2:] == ["check"]:
                    try:
                        return self.respond(200, linkedin.check(sys.modules[__name__]))
                    except urllib.error.HTTPError as exc:
                        raise ValueError(linkedin.safe_error(exc)) from None
                    except (urllib.error.URLError, TimeoutError, OSError):
                        raise RuntimeError("LinkedIn could not be reached. Try again in a minute.") from None
                if parts[2:] == ["disconnect"]:
                    linkedin.disconnect(sys.modules[__name__])
                    return self.respond(200, {"message": "LinkedIn disconnected. Nothing will post to LinkedIn until it is connected again."})
                return self.respond(404, {"error": "Unknown LinkedIn action."})
            except (ValueError, RuntimeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:2] == ["api", "services"] and len(parts) == 6 and parts[3] == "leads" and parts[4].isdigit() and parts[5] == "ai-draft":
            try:
                service = self.service_from_path(parts)
                return self.respond(200, ai_draft_lead(service, int(parts[4]), self.read_json()))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except provider_search.ProviderError as exc:
                return self.respond(502, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts == ["api", "playbook", "watch"]:
            # "Check the web now" in What happened: one watch round today, within the Brave cap.
            try:
                out = web_watch.run_watch(sys.modules[__name__], force=True)
                with connect() as db:
                    return self.respond(200, {**playbook.snapshot(db, run), "watch": out})
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except (provider_search.ProviderError, OSError, ValueError) as exc:
                return self.respond(502, {"error": f"The web watch could not finish: {exc}"})
        if parts[:3] == ["api", "playbook", "linkedin"] and len(parts) == 4 and parts[3].isdigit():
            try:
                with connect() as db:
                    return self.respond(200, playbook.linkedin_step(db, run, int(parts[3]), self.read_json()))
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:2] == ["api", "playbook"] and len(parts) in (3, 4, 5) and parts[2] in ("events", "clients", "questions", "pages"):
            # Events, client projects and their weekly update, questions buyers ask (checked in Gemini), answer pages.
            try:
                payload = self.read_json() if int(self.headers.get("Content-Length", "0") or 0) else {}
                with connect() as db:
                    kind, rest = parts[2], parts[3:]
                    if not rest:
                        out = {"events": playbook.add_event, "clients": playbook.add_client, "questions": playbook.add_question, "pages": playbook.add_page}[kind](db, run, payload)
                    elif kind == "clients" and len(rest) == 1 and rest[0].isdigit():
                        out = playbook.save_client(db, run, int(rest[0]), payload)
                    elif kind == "events" and len(rest) == 1 and rest[0].isdigit():
                        out = playbook.save_event(db, run, int(rest[0]), payload)
                    elif kind == "clients" and rest[1:] == ["update"] and rest[0].isdigit():
                        if os.environ.get("GEMINI_API_KEY"):
                            reserve_ai_draft(operation="client_update")
                        out = playbook.draft_update(db, run, int(rest[0]), payload)
                    elif kind == "events" and rest == ["search"]:
                        import events_agent
                        events_agent.search_now(db, run)
                        out = playbook.snapshot(db, run)
                    elif kind == "pages" and len(rest) == 1 and rest[0].isdigit():
                        # An answer page the agent wrote: {"action": "approve" | "save" | "live" | "redo"} (sir, 1 Dec).
                        import aeo_pages
                        aeo_pages.act(db, run, int(rest[0]), payload)
                        out = playbook.snapshot(db, run)
                    elif kind == "questions" and rest[1:] == ["check"] and rest[0].isdigit():
                        if os.environ.get("GEMINI_API_KEY"):
                            reserve_ai_draft(operation="visibility_check")
                        out = playbook.check_question(db, run, int(rest[0]))
                    else:
                        return self.respond(404, {"error": "Unknown action."})
                    return self.respond(200, out)
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except (urllib.error.URLError, TimeoutError, OSError, provider_search.ProviderError):
                return self.respond(502, {"error": "Gemini could not be reached. Try again in a minute."})
        if parts[:3] == ["api", "playbook", "sellers"] and len(parts) in (3, 4, 5):
            # The sales team: add a seller, change one (title, signature, phone, LinkedIn, daily maximum, warming/ready/paused),
            # or take one off the team (…/<id>/remove).
            import sellers
            try:
                payload = self.read_json()
                with connect() as db:
                    if len(parts) == 5:
                        if parts[4] != "remove" or not parts[3].isdigit():
                            return self.respond(404, {"error": "Unknown action."})
                        sellers.remove(db, run, int(parts[3]))
                    elif len(parts) == 3:
                        sellers.add(db, run, payload)
                    elif parts[3].isdigit():
                        sellers.save(db, run, int(parts[3]), payload)
                    else:
                        return self.respond(404, {"error": "Unknown seller."})
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts == ["api", "playbook", "plays"]:
            # A new play from the Playbook screen (sir, 29 Nov): {name, offering, who, trigger, offer, proof, channels}. It starts as a draft.
            try:
                payload = self.read_json()
                with connect() as db:
                    code = playbook.add_play(db, run, payload)
                    return self.respond(200, {**playbook.snapshot(db, run), "created": code})
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts == ["api", "playbook", "accounts"]:
            # Add a named account: {"add": company, "city"}. It goes on the owner play (made as a draft the first time).
            try:
                payload = self.read_json()
                with connect() as db:
                    playbook.add_named_account(db, run, payload)
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "leads"] and len(parts) == 5 and parts[3].isdigit() and parts[4] == "play":
            # Move a person to another play: {"play": code}. Their offering follows the play.
            try:
                payload = self.read_json()
                with connect() as db:
                    playbook.move_lead(db, run, int(parts[3]), payload.get("play"), log_event)
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "suggestions"] and len(parts) == 4 and parts[3].isdigit():
            # A weekly suggestion: {"op": "apply"} makes the change to the play; {"op": "ignore"} sets it aside.
            try:
                payload = self.read_json()
                with connect() as db:
                    learn.decide(db, run, int(parts[3]), payload.get("op"), playbook.play_links(db, run)["lead_plays"])
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "plays"] and len(parts) == 5 and parts[4] == "format":
            # A play's email format: {"action": "approve" | "save" | "redo", "subject", "body"} (sir, 1 Dec).
            import email_format
            try:
                payload = self.read_json()
                with connect() as db:
                    email_format.act(db, run, parts[3], payload)
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "plays"] and len(parts) == 5 and parts[4] == "seller":
            # Who runs the play: {"seller": id or name, or "none"}.
            import sellers
            try:
                payload = self.read_json()
                with connect() as db:
                    sellers.assign(db, run, parts[3], payload.get("seller"))
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "plays"] and len(parts) == 5 and parts[4] in ("accounts", "edit", "status"):
            # A play's named accounts ({"add": name, "city"} | {"approve": name} | {"remove": name}), its card, or its status
            # ({"status": "live" | "paused" | "draft" | "retired", "into": code}).
            try:
                payload = self.read_json()
                with connect() as db:
                    if parts[4] == "accounts":
                        playbook.account_action(db, run, parts[3].upper(), payload)
                    elif parts[4] == "edit":
                        playbook.edit_play(db, run, parts[3].upper(), payload)
                    else:
                        playbook.set_status(db, run, parts[3].upper(), payload.get("status"), payload.get("into"))
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "plays"] and len(parts) == 5 and parts[4] in ("brief", "search"):
            # A play's search brief (you edit it), or "Search now": this play's lead search, within the monthly caps.
            code = parts[3].upper()
            try:
                if parts[4] == "brief":
                    payload = self.read_json()
                    with connect() as db:
                        play_engine.save_brief(db, run, code, payload)
                        return self.respond(200, playbook.snapshot(db, run))
                if not search_lock.acquire(blocking=False):
                    return self.respond(409, {"error": "Another search is running. Try again in a minute."})
                try:
                    result = play_engine.search_play(sys.modules[__name__], code)
                finally:
                    search_lock.release()
                with connect() as db:
                    return self.respond(200, {**playbook.snapshot(db, run), "search": result})
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
            except (provider_search.ProviderError, OSError) as exc:
                return self.respond(502, {"error": f"The search could not finish: {exc}"})
        if parts[:3] == ["api", "playbook", "posts"] and len(parts) == 5 and parts[4] == "play":
            try:
                payload = self.read_json()
                with connect() as db:
                    play_engine.set_post_play(db, run, parts[3], str(payload.get("play") or "").upper())
                    return self.respond(200, playbook.snapshot(db, run))
            except LookupError as exc:
                return self.respond(404, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts == ["api", "playbook", "touch"]:
            try:
                payload = self.read_json()
                with connect() as db:
                    return self.respond(200, playbook.touch(db, run, payload))
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:2] == ["api", "playbook"] and parts[2:] in (["rules"], ["notes"]):
            try:
                payload = self.read_json()
                with connect() as db:
                    return self.respond(200, (playbook.set_rule if parts[2] == "rules" else playbook.add_note)(db, run, payload))
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if parts[:3] == ["api", "playbook", "notes"] and len(parts) == 5 and parts[4] == "remove" and parts[3].isdigit():
            with connect() as db:
                return self.respond(200, playbook.remove_note(db, run, parts[3]))
        if parts == ["api", "playbook", "transcribe"]:
            # A voice message, recorded quietly in the app: Gemini writes out what was said.
            try:
                payload = self.read_json(limit=8_500_000)
                with connect() as db:
                    reserve_ai_draft(operation="voice")
                    return self.respond(200, playbook.transcribe(db, run, payload))
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
            except Exception:
                logging.exception("Voice transcription failed")
                return self.respond(502, {"error": "Couldn't write out the recording just now. Try again."})
        if parts == ["api", "playbook", "chat"]:
            # The owner talks to the agent; it answers and may pause/resume a play, file a note or add an account.
            # Screenshots and files may come with the message (up to 10; the app makes pictures small so they fit 4.5 MB).
            try:
                payload = self.read_json(limit=8_500_000)
                with connect() as db:
                    waiting = {"emails": run(db, "SELECT COUNT(*) AS n FROM growth_items WHERE kind='outreach' AND state='pending'").fetchone()["n"],
                               "posts": run(db, "SELECT COUNT(*) AS n FROM own_posts WHERE state='draft'").fetchone()["n"]}
                    if os.environ.get("GEMINI_API_KEY"):
                        reserve_ai_draft(operation="playbook_chat")
                    return self.respond(200, playbook.chat(db, run, payload, waiting))
            except BudgetBlocked as exc:
                return self.respond(409, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                return self.respond(400, {"error": str(exc)})
        if self.growth_write("POST"):
            return
        try:
            service = self.service_from_path(parts)
            if parts[:2] != ["api", "services"] or parts[3:] != ["discover"]:
                return self.respond(404, {"error": "Not found"})
            if not search_lock.acquire(blocking=False):
                return self.respond(429, {"error": "Another search is running. Please try again shortly."})
            try:
                with connect() as db:
                    icp = get_icp(db, service)
                    if growth.is_paused(db, run, service):
                        return self.respond(409, {"error": "This workspace is paused. Resume it before starting a search."})
                provider_ready = bool(os.environ.get("APOLLO_API_KEY") or os.environ.get("BRAVE_SEARCH_API_KEY"))
                if provider_ready and PUBLIC_NO_AUTH and os.environ.get("VOXEL1_ALLOW_PUBLIC_SEARCH") != "1":
                    return self.respond(403, {"error": "API search is disabled on this public app. Set VOXEL1_ALLOW_PUBLIC_SEARCH=1 after accepting that visitors can use the search credits, or enable app authentication."})
                if provider_ready:
                    request = self.read_optional_json()
                    with connect() as db:
                        budget = budget_status(db)
                    if not budget["allowed"]:
                        return self.respond(409, {"error": " ".join(budget["blocked_reasons"]), "budget": budget})
                    # The browser must echo the exact estimate it showed, so a
                    # settings change between preview and click needs a new confirmation.
                    if request.get("confirmed") is not True or request.get("estimate") != budget["estimate"]:
                        return self.respond(409, {"error": "Review and confirm this search's estimated provider requests before searching.", "needs_confirmation": True, "budget": budget})
                    try:
                        run_id, allowance = reserve_search(service)
                    except BudgetBlocked as exc:
                        with connect() as db:
                            return self.respond(409, {"error": str(exc), "budget": budget_status(db)})
                    meter = provider_search.Meter(allowance)
                    try:
                        skip_ids, start_page = search_inputs(service)
                        discovery = provider_search.discover(icp, service, meter, skip_ids, start_page)
                    except Exception as exc:
                        finish_search(run_id, meter, str(exc) or exc.__class__.__name__)
                        raise
                    finish_search(run_id, meter)
                    discovery["usage"] = {"run_id": run_id, "estimate": allowance, "actual": meter.totals()}
                else:
                    discovery = find_companies(icp)
                return self.respond(200, persist_discovery(service, discovery))
            finally:
                search_lock.release()
        except ValueError as exc:
            self.respond(400, {"error": str(exc)})
        except RuntimeError as exc:
            self.respond(502, {"error": str(exc)})

    def do_PATCH(self) -> None:
        if not self.authorized() or not self.same_origin_write():
            return
        if self.growth_write("PATCH"):
            return
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        try:
            service = self.service_from_path(parts)
            if parts[:4] != ["api", "services", service, "leads"] or len(parts) != 6 or parts[5] not in ("status", "review"):
                return self.respond(404, {"error": "Not found"})
            lead_id = int(parts[4])
            payload = self.read_json()
            notes = str(payload.get("notes", "")).strip()[:500]
            if parts[5] == "status":
                status = payload.get("status")
                if status not in ("new", "interested", "not_interested"):
                    raise ValueError("Invalid interest status.")
            else:
                decision = payload.get("decision")
                reason = payload.get("reason") or ""
                if decision not in REVIEW_DECISIONS:
                    raise ValueError("Choose reject, archive or restore.")
                if decision != "active" and reason not in REVIEW_REASONS:
                    raise ValueError("Choose a reason for rejecting or archiving this company.")
                if decision != "active" and reason == "other" and not notes:
                    raise ValueError("Add a short note when the reason is Other.")
                if decision == "active":
                    reason = ""
            with connect() as db:
                current = run(db, "SELECT * FROM leads WHERE id=? AND service=?", (lead_id, service)).fetchone()
                if not current:
                    return self.respond(404, {"error": "Lead not found"})
                if parts[5] == "status":
                    run(db, "UPDATE leads SET status=?, notes=?, updated_at=? WHERE id=?", (status, notes, now(), lead_id))
                    log_event(db, lead_id, service, "interest", {"from": current["status"], "to": status, "note": notes})
                else:
                    run(db, "UPDATE leads SET review_decision=?, review_reason=?, review_note=?, reviewed_at=?, updated_at=? WHERE id=?",
                        (decision, reason, notes, now(), now(), lead_id))
                    log_event(db, lead_id, service, "review", {"from": current["review_decision"], "to": decision, "reason": reason, "note": notes})
                    if reason == "partner":  # the whole company is his: everyone else there is set aside too
                        run(db, """UPDATE leads SET review_decision=?, review_reason='partner', review_note=?, reviewed_at=?, updated_at=?
                                   WHERE LOWER(company)=LOWER(?) AND review_decision='active' AND id<>?""",
                            (decision, notes, now(), now(), current["company"], lead_id))
                return self.respond(200, dict(run(db, "SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()))
        except (ValueError, json.JSONDecodeError) as exc:
            self.respond(400, {"error": str(exc)})

    def growth_write(self, method):
        parts = urllib.parse.urlparse(self.path).path.strip("/").split("/")
        if parts[:2] != ["api", "growth"]:
            return False
        try:
            if len(parts) == 4 and parts[2] == "content" and parts[3].isdigit() and method == "POST":
                raise ValueError("Choose a content action.")
            if parts[2:] == ["companies"] and method == "POST":
                # Add a lead. "Playbook decides" (the default): saved, checked by Gemini now, then placed on the best play.
                payload = self.read_json()
                if not growth.full_name(payload.get("contact_name")):
                    raise ValueError("Add the person's first and last name. A lead is a person, not a company.")
                auto = payload.get("service") == "auto"
                with connect() as db:
                    # Added from a play (someone who engaged with its post, or added by you): stored under the play's
                    # offering and linked to the play.
                    play = run(db, "SELECT code, offering FROM plays WHERE code=?", (str(payload.get("play") or ""),)).fetchone() if payload.get("play") else None
                    if play:
                        auto, payload = False, {**payload, "service": playbook.OFFERING_SERVICE.get(play["offering"], "bim")}
                    lead = growth.add_company(db, run, {**payload, "service": playbook.first_service(db, run)} if auto else payload, log_event)
                    if auto:
                        playbook.mark_choosing(db, run, lead["id"])
                    if play:
                        via = "post" if payload.get("via") == "post" else "you"
                        play_engine.link(db, run, lead["id"], play["code"], via, str(payload.get("post_id") or "")[:64] if via == "post" else "")
                if auto:
                    try:
                        lead_fit.check(sys.modules[__name__], 1)
                        playbook.decide_offerings(sys.modules[__name__])
                    except Exception as exc:
                        logging.warning("Playbook could not place lead %s yet: %s", lead["id"], type(exc).__name__)
                    with connect() as db:
                        lead = dict(run(db, "SELECT * FROM leads WHERE id=?", (lead["id"],)).fetchone())
                self.respond(200, lead)
                return True
            if parts[2:] == ["lead-fit"] and method == "PUT":
                # The Yes / No a person picks for one offering on a lead; it always wins over Gemini's answer.
                with connect() as db:
                    self.respond(200, lead_fit.set_by_you(db, run, self.read_json()))
                return True
            if parts[2:] == ["ad-posts"] and method == "PUT":
                # The "Ad posts" switch in Agent settings: on, Gemini picks one post of every 5 for an ad; off, no ads.
                import ad_plan
                with connect() as db:
                    self.respond(200, ad_plan.set_enabled(db, run, self.read_json()))
                return True
            if parts[2:] == ["daily-leads"] and method == "PUT":
                # The daily lead search's switch and time (sir, 25 Nov: 5 a day against the whole ICP).
                with connect() as db:
                    self.respond(200, daily_leads.save(db, run, self.read_json()))
                return True
            if parts[2:] == ["daily-leads", "run"] and method == "POST":
                # "Search today now": today's search, if it has not run yet (outside a DB transaction: it waits on the network).
                self.respond(200, daily_leads.run_now(sys.modules[__name__]))
                return True
            if parts[2:] == ["lead-seen"] and method == "PUT":
                # Someone opened a new lead: its green dot goes away for everyone.
                with connect() as db:
                    self.respond(200, lead_fit.mark_seen(db, run, self.read_json()))
                return True
            if parts[2:] == ["lead-email"] and method == "PUT":
                # "Add to email list": Approve or Reject a lead (sir, 21 Nov); sending comes in a later step.
                with connect() as db:
                    out = lead_fit.decide(db, run, self.read_json())
                    out["lead_states"] = lead_status.states(db, run)  # every screen's numbers, fresh after the decision
                self.respond(200, out)
                if out.get("decision") == "approved":
                    # Approve starts outreach: the first email is drafted now with the lead's play offer (in the background).
                    threading.Thread(target=lambda: play_engine.draft_first_emails(sys.modules[__name__]), daemon=True).start()
                return True
            if parts[2:] == ["lead-fit", "check"] and method == "POST":
                # Ask Gemini now about leads that have no answers yet (outside a DB transaction: it waits on the network).
                self.respond(200, lead_fit.check(sys.modules[__name__], lead_fit.PER_CLICK))
                return True
            if parts[2:] == ["facebook", "check"] and method == "POST":
                self.respond(200, social_publish.check_connection())
                return True
            if len(parts) == 4 and parts[2] in social_accounts.CHECKS and parts[3] == "check" and method == "POST":
                self.respond(200, social_accounts.CHECKS[parts[2]]())
                return True
            if len(parts) >= 3 and parts[2] == "own-posts":
                # Posts from our own images: create, edit, upload an image, approve, test (posts nothing), retry, delete.
                if len(parts) == 7 and parts[4] == "image" and parts[6] == "remove" and method == "POST":
                    # The ✕ on a draft's image: take that one image off.
                    with closing(connect()) as db, db:
                        return self.respond(200, own_posts.public(own_posts.remove_image(db, run, parts[3], parts[5], self.read_optional_json()))) or True
                if len(parts) == 6 and parts[4] == "image" and method == "POST":
                    size = int(self.headers.get("Content-Length", "0") or 0)
                    if self.headers.get("Content-Type") not in ("image/png", "image/jpeg") or not 0 < size <= own_posts.MAX_IMAGE:
                        raise ValueError("Send a PNG or JPEG image up to 8 MB.")
                    data = self.rfile.read(size)
                    with closing(connect()) as db, db:
                        return self.respond(200, own_posts.public(own_posts.add_image(db, run, parts[3], parts[5], data))) or True
                payload = self.read_optional_json()
                if parts[3:] == ["schedule"] and method == "POST":
                    # Gemini picks the day and time of the drafts that have none (called after an upload); nothing is approved or posted.
                    import post_schedule
                    return self.respond(200, post_schedule.schedule(sys.modules[__name__], payload)) or True
                if len(parts) == 5 and parts[4] == "captions" and method == "POST":
                    # Gemini writes the captions from the image; outside a DB transaction because it waits on the network.
                    return self.respond(200, own_posts.public(own_posts.write_captions(sys.modules[__name__], parts[3], payload))) or True
                if len(parts) == 5 and parts[4] == "stats" and method == "POST":
                    # Read the post's latest numbers from each platform now (outside a DB transaction: it waits on the network).
                    return self.respond(200, own_posts.public(own_posts.refresh_stats(sys.modules[__name__], parts[3]))) or True
                if len(parts) == 6 and parts[4] == "ad" and parts[5] in ("create", "stop") and method == "POST":
                    # Make the post's ad, always paused, or stop it (outside a DB transaction: both wait on the network).
                    ad_step = meta_ads.create_paused if parts[5] == "create" else meta_ads.stop
                    return self.respond(200, own_posts.public(ad_step(sys.modules[__name__], parts[3]))) or True
                actions = {"approve": own_posts.approve, "unapprove": own_posts.unapprove, "delete": own_posts.delete, "reschedule": own_posts.reschedule,
                           "restore": own_posts.restore}
                with closing(connect()) as db, db:
                    if len(parts) == 3 and method == "POST":
                        result = own_posts.create(db, run, payload)
                    elif len(parts) == 4 and method == "PUT":
                        result = own_posts.save(db, run, parts[3], payload)
                    elif len(parts) == 5 and parts[4] == "reject" and method == "POST":
                        # Reject keeps the post (in Rejected, with the reason); the later posts move up to fill its day.
                        import post_schedule
                        before = own_posts.get(db, run, parts[3])
                        result = own_posts.reject(db, run, parts[3], payload)
                        result["moved_up"] = post_schedule.fill_gap(db, run, before)
                    elif len(parts) == 5 and parts[4] == "delete" and method == "POST":
                        # Removing a post ("Not approve"): the later posts move up one place each, so no day is left empty.
                        import post_schedule
                        removed = own_posts.get(db, run, parts[3])
                        result = own_posts.delete(db, run, parts[3], payload)
                        result["moved_up"] = post_schedule.fill_gap(db, run, removed)
                    elif len(parts) == 4 and parts[3] == "fill-days" and method == "POST":
                        import post_schedule
                        result = post_schedule.fill_free_days(db, run, payload)
                    elif len(parts) == 6 and parts[4] == "ad" and parts[5] in ("approve", "cancel") and method == "POST":
                        # A person approves the recommended ad (or takes it back before Meta has made it).
                        import ad_plan
                        result = (ad_plan.approve_ad if parts[5] == "approve" else ad_plan.cancel_ad)(db, run, parts[3], payload)
                    elif len(parts) == 5 and parts[4] in actions and method == "POST":
                        result = actions[parts[4]](db, run, parts[3], payload)
                    elif len(parts) == 5 and parts[4] == "test" and method == "POST":
                        result = own_posts.preview(db, run, parts[3])
                    elif len(parts) == 6 and parts[4] == "retry" and parts[5] in own_posts.PLATFORMS and method == "POST":
                        result = own_posts.retry(db, run, parts[3], parts[5], payload)
                    else:
                        raise LookupError("Unknown post action.")
                self.respond(200, own_posts.public(result))
                return True
            if len(parts) == 5 and parts[2] == "content" and parts[3].isdigit() and parts[4] == "approve-final" and method == "POST":
                import content_rhythm
                size = int(self.headers.get("Content-Length", "0") or 0)
                kind = self.headers.get("Content-Type")
                # A carousel sends every slide in one body: each PNG preceded by its 4-byte big-endian length.
                limit = social_publish.MAX_PNG * (4 if kind == "application/x-png-list" else 1)
                if kind not in ("image/png", "application/x-png-list") or not 0 < size <= limit:
                    raise ValueError("Send the reviewed graphic as a PNG up to 5 MB.")
                data = self.rfile.read(size)
                pngs = [data] if kind == "image/png" else []
                while kind != "image/png" and data:
                    length = int.from_bytes(data[:4], "big")
                    if length <= 0 or len(data) < 4 + length or len(pngs) == 4:
                        raise ValueError("The slides could not be read. Reload and approve again.")
                    pngs.append(data[4:4 + length])
                    data = data[4 + length:]
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                revision = query.get("revision", [""])[0]
                with closing(connect()) as db, db:
                    result = content_rhythm.approve_final(db, run, int(parts[3]), int(revision) if revision.isdigit() else None, pngs)
                self.respond(200, result)
                return True
            if len(parts) == 5 and parts[2] == "content" and parts[3].isdigit() and parts[4] == "samples" and method == "POST":
                import content_rhythm
                # Sample screenshots for the agent to follow: each image preceded by its 4-byte big-endian length.
                size = int(self.headers.get("Content-Length", "0") or 0)
                if self.headers.get("Content-Type") != "application/x-image-list" or not 0 < size <= 12 * 1024 * 1024:
                    raise ValueError("Attach up to three screenshots, 4 MB each.")
                data, images = self.rfile.read(size), []
                while data:
                    length = int.from_bytes(data[:4], "big")
                    if length <= 0 or len(data) < 4 + length or len(images) == content_rhythm.MAX_SAMPLES:
                        raise ValueError("The screenshots could not be read. Attach them again.")
                    images.append(data[4:4 + length])
                    data = data[4 + length:]
                keep = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("keep", [""])[0] == "1"
                with closing(connect()) as db, db:
                    result = content_rhythm.save_samples(db, run, int(parts[3]), images, keep)
                self.respond(200, result)
                return True
            if len(parts) == 6 and parts[2] == "content" and parts[3] == "style-samples" and parts[4] in SERVICES and parts[5] == "add" and method == "POST":
                import content_rhythm
                size = int(self.headers.get("Content-Length", "0") or 0)
                if self.headers.get("Content-Type") != "application/x-image-list" or not 0 < size <= 12 * 1024 * 1024:
                    raise ValueError("Add up to three screenshots, 4 MB each.")
                data, images = self.rfile.read(size), []
                while data:
                    length = int.from_bytes(data[:4], "big")
                    if length <= 0 or len(data) < 4 + length or len(images) == content_rhythm.MAX_SAMPLES:
                        raise ValueError("The screenshots could not be read. Add them again.")
                    images.append(data[4:4 + length])
                    data = data[4 + length:]
                with closing(connect()) as db, db:
                    result = content_rhythm.add_style_samples(db, run, parts[4], images)
                self.respond(200, result)
                return True
            if len(parts) == 7 and parts[2] == "content" and parts[3] == "style-samples" and parts[4] in SERVICES and parts[5] == "remove" and method == "POST":
                import content_rhythm
                with closing(connect()) as db, db:
                    result = content_rhythm.remove_style_sample(db, run, parts[4], parts[6])
                self.respond(200, result)
                return True
            if len(parts) == 5 and parts[2] == "content" and parts[3] == "style-samples" and parts[4] in SERVICES and method == "POST":
                import content_rhythm
                with closing(connect()) as db, db:
                    result = content_rhythm.clear_style_samples(db, run, parts[4])
                self.respond(200, result)
                return True
            if len(parts) == 6 and parts[2] == "content" and parts[3].isdigit() and parts[4:] == ["facebook", "publish"] and method == "POST":
                # The 1080 × 1080 PNG is the raw body (too large for the JSON limit); revision and confirmation are query values.
                size = int(self.headers.get("Content-Length", "0") or 0)
                if self.headers.get("Content-Type", "") != "image/png" or not 0 < size <= social_publish.MAX_PNG:
                    raise ValueError("Send the post's graphic as a PNG up to 5 MB.")
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                revision = query.get("revision", [""])[0]
                self.respond(200, social_publish.publish_facebook(sys.modules[__name__], int(parts[3]),
                    int(revision) if revision.isdigit() else None, self.rfile.read(size), query.get("confirm_unposted", [""])[0] == "1"))
                return True
            payload = self.read_json()
            if parts[2:] == ["content", "rhythm"] and method == "POST":
                import content_rhythm
                self.respond(200, content_rhythm.propose_week(sys.modules[__name__], payload.get("service"), payload.get("retry") is True))
                return True
            if parts[2:] == ["retry-draft"] and method == "POST":
                import job_recovery
                self.respond(200, job_recovery.retry(sys.modules[__name__], payload))
                return True
            with connect() as db:
                if len(parts) == 4 and parts[2] == "campaign" and method == "PUT":
                    result = automation.save(sys.modules[__name__], db, parts[3], payload)
                elif parts[2:] == ["output-draft"] and method == "POST":
                    result = draft_outputs.create(sys.modules[__name__], payload.get("service"), payload.get("kind"), payload.get("lead_id"), item_id=payload.get("item_id"), revision=payload.get("revision"))
                elif parts[2:] == ["apply-room"] and method == "POST":
                    result = draft_outputs.apply_room(db, run, payload)
                else:
                    result = growth.mutate(db, run, method, parts[2:], payload, log_event)
            if method == "PATCH" and len(parts) == 4 and parts[2] == "items" and payload.get("action") == "approve":
                try:  # an approved email is queued with Outlook at once, not on the next background run
                    playbook.send_approved(sys.modules[__name__])
                except Exception:
                    logging.exception("Could not queue the approved email at once; the next run will.")
            self.respond(200, result)
        except LookupError as exc:
            self.respond(404, {"error": str(exc)})
        except growth.Conflict as exc:
            self.respond(409, {"error": str(exc)})
        except BudgetBlocked as exc:
            self.respond(409, {"error": str(exc)})
        except RuntimeError as exc:
            self.respond(502, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            self.respond(400, {"error": str(exc)})
        return True


_commit = None


def git_commit() -> str:
    """Deployed commit: Render's RENDER_GIT_COMMIT, else the local checkout's HEAD."""
    global _commit
    if _commit is None:
        _commit = os.environ.get("RENDER_GIT_COMMIT", "") or os.environ.get("VERCEL_GIT_COMMIT_SHA", "")
        if not _commit:
            try:
                _commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                _commit = ""
    return _commit or "unknown"


def record_heartbeat(error: str = "") -> None:
    """Persist the worker's last tick so the UI can show whether planning is still running."""
    stamp = now()
    try:
        with closing(connect()) as db:
            with db:
                run(db, """INSERT INTO worker_heartbeat (name, last_tick, last_ok, last_error, last_error_at) VALUES ('rhythm', ?, ?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET last_tick=excluded.last_tick,
                    last_ok=CASE WHEN excluded.last_error='' THEN excluded.last_ok ELSE worker_heartbeat.last_ok END,
                    last_error=CASE WHEN excluded.last_error='' THEN worker_heartbeat.last_error ELSE excluded.last_error END,
                    last_error_at=CASE WHEN excluded.last_error='' THEN worker_heartbeat.last_error_at ELSE excluded.last_error_at END""",
                    (stamp, "" if error else stamp, error[:500], stamp if error else ""))
    except Exception:
        logging.exception("Could not record the worker heartbeat.")


def _playbook_tick() -> None:
    with connect() as db:
        growth.drop_nameless(db, run)  # a lead is a person: nameless ones are deleted (sir, 29 Nov)
        failed = {r["name"][4:] for r in run(db, "SELECT name FROM pb_ticks WHERE name LIKE 'err:%'").fetchall()}
    for name, step in (("autonomy", lambda api: __import__("autonomy").tick(api)), ("decide_offerings", playbook.decide_offerings), ("play_briefs", play_engine.draft_briefs), ("lead_check", lambda api: __import__("lead_check").check(api)), ("email_formats", lambda api: __import__("email_format").tick(api)), ("email_learn", lambda api: __import__("email_learn").tick(api)), ("event_dates", playbook.fill_event_dates), ("event_finder", lambda api: __import__("events_agent").find(api)), ("event_places", lambda api: __import__("events_agent").place(api)), ("event_links", playbook.fill_event_links), ("client_contacts", playbook.find_client_contacts), ("client_news", playbook.client_news),("aeo_questions", playbook.seed_questions), ("aeo_pages", lambda api: __import__("aeo_pages").tick(api)), ("aeo_live", lambda api: __import__("aeo_pages").check_live(api)), ("lead_top_up", play_engine.top_up), ("goal_check", lambda api: __import__("goals").check(api)), ("search_flagged", play_engine.search_flagged), ("first_emails", play_engine.draft_first_emails), ("follow_ups", play_engine.draft_followups), ("reply_drafts", play_engine.draft_replies), ("seller_sent", lambda api: __import__("sellers").read_sent(api)), ("weekly_review", learn.weekly), ("post_engagers", engagers.collect), ("seller_inboxes", lambda api: __import__("sellers").read_inboxes(api)), ("auto_approve", playbook.auto_approve), ("rewrite_drafts", playbook.rewrite_tick), ("subject_lab", lambda api: __import__("subject_lab").tick(api)), ("web_watch", web_watch.run_watch)):
        try:
            step(sys.modules[__name__])
            if name in failed:
                with connect() as db:
                    __import__("ops_status").step_ok(db, run, name)
        except Exception as exc:
            logging.warning("%s skipped this round: %s", name, type(exc).__name__)
            try:
                with connect() as db:
                    __import__("ops_status").step_failed(db, run, name, exc)
            except Exception:
                pass
    with connect() as db:
        playbook.scan_linkedin(db, run)
    with connect() as db:
        playbook.weekly_tick(db, run, reserve=lambda: reserve_ai_draft(operation="visibility_check"))


def worker_tick() -> None:
    """One planning pass. Each step runs on its own so one failure does not skip the others."""
    import content_rhythm
    steps = [("growth.tick_rhythms", _tick_rhythms), ("automation.tick", lambda: automation.tick(sys.modules[__name__])),
             ("content_rhythm.prepare", lambda: content_rhythm.prepare_approved(sys.modules[__name__]))]
    if os.environ.get("VOXEL1_CONTENT_ONLY_WORKER") == "1":
        steps = [("content_rhythm.prepare", lambda: content_rhythm.prepare_approved(sys.modules[__name__]))]
    # Queued emails go out in every worker mode (content-only too, which the live server uses): the sender only sends
    # emails a person approved and queued, after the mailbox passed its self-test, inside the sending rules.
    # Sir, 1 Dec ("not a single email went"): queuing used to be the last step of a long run of AI work, so it could be
    # starved; approved emails are now queued and sent first, every minute, before anything else.
    if not PUBLIC_NO_AUTH and AUTH_USER and AUTH_PASSWORD:
        steps = [("send_approved", lambda: playbook.send_approved(sys.modules[__name__])), ("outlook.tick", lambda: outlook.tick(sys.modules[__name__]))] + steps
    # Every lead gets Gemini's Yes / No for each offering, a few leads a minute (sir, 21 Nov); nothing to do once all are checked.
    steps.append(("lead_fit.tick", lambda: lead_fit.tick(sys.modules[__name__])))
    # The daily lead search: once a day after the set time, only while its switch is on (sir, 25 Nov).
    steps.append(("daily_leads.tick", lambda: daily_leads.tick(sys.modules[__name__])))
    import post_schedule
    steps.append(("post_schedule.tick", lambda: post_schedule.tick(sys.modules[__name__])))
    # Gemini chooses which published post should get the next ad, when the choice changes (nothing is spent).
    import ad_plan
    steps.append(("ad_plan.gemini_tick", lambda: ad_plan.gemini_tick(sys.modules[__name__])))
    steps.append(("playbook.weekly_tick", _playbook_tick))
    failed = []
    for name, step in steps:
        try:
            step()
        except Exception as exc:
            logging.exception("Worker step %s failed (commit %s); will retry in 30 seconds.", name, git_commit())
            failed.append(f"{name}: {type(exc).__name__}: {exc}")
    record_heartbeat("; ".join(failed))


def _tick_rhythms() -> None:
    with closing(connect()) as db:
        with db:
            growth.tick_rhythms(db, run)


def rhythm_worker(stop):
    """Plan enabled workspaces even when no browser is open."""
    with worker_runtime_lock:
        worker_runtime.update(running=True)
    try:
        while not stop.is_set():
            with worker_runtime_lock:
                worker_runtime.update(busy=True, started_at=now())
            try:
                worker_tick()
            except Exception:
                logging.exception("Worker tick failed; will retry in 30 seconds.")
            finally:
                with worker_runtime_lock:
                    worker_runtime.update(busy=False)
            stop.wait(30)
    finally:
        with worker_runtime_lock:
            worker_runtime.update(running=False, busy=False)


LEASE_SECONDS = 900  # longer than Vercel's longest run (800 s), so a cut-off tick frees the lease on its own


def take_lease(seconds: int = LEASE_SECONDS) -> bool:
    """Claim the tick; False while another tick still holds it."""
    until = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    with closing(connect()) as db, db:
        run(db, "INSERT INTO worker_lease (name, held_until) VALUES ('tick', '') ON CONFLICT(name) DO NOTHING")
        return run(db, "UPDATE worker_lease SET held_until=? WHERE name='tick' AND held_until<?", (until, now())).rowcount == 1


def release_lease() -> None:
    with closing(connect()) as db, db:
        run(db, "UPDATE worker_lease SET held_until='' WHERE name='tick'")


def recover_stale(minutes: int = 20) -> None:
    """Without a long-running server there is no restart to recover on, so jobs cut off by the
    run time limit are marked once they are older than any run can last. Never replayed."""
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with closing(connect()) as db, db:
        run(db, "UPDATE agent_jobs SET state='interrupted', result=? WHERE state='running' AND updated_at<?",
            (json.dumps({"message": "This job was cut off before it finished. Review results; it was not repeated to avoid duplicate charges or drafts."}), cutoff))
        run(db, "UPDATE outlook_queue SET state='uncertain', result='Submission was cut off. Check Sent Items; this email will not be retried automatically.' WHERE state='sending' AND attempted_at<>'' AND attempted_at<?", (cutoff,))


def cron_tick() -> dict:
    """One scheduled pass on Vercel: the same work the worker thread does every 30 seconds on Render."""
    if not take_lease():
        return {"ran": False, "reason": "The previous tick is still running."}
    try:
        recover_stale()
        worker_tick()
    finally:
        release_lease()
    return {"ran": True}


SESSION_SECRET = os.environ.get("VOXEL1_SESSION_SECRET", "")
if not SESSION_SECRET and AUTH_USER and AUTH_PASSWORD:
    # Without its own secret a sign-in lived only in one server copy's memory, so every deploy or new copy signed
    # everyone out (sir, 30 Nov). The sign-in details are server-only and fixed, so a key made from them survives;
    # changing the password still signs everyone out.
    SESSION_SECRET = hashlib.sha256(f"voxel1-session|{AUTH_USER}|{AUTH_PASSWORD}".encode()).hexdigest()


def _session_signature(expires: str) -> str:
    # The sign-in details are part of the key, so changing the password signs everyone out.
    key = hashlib.sha256(f"{SESSION_SECRET}|{AUTH_USER}|{AUTH_PASSWORD}".encode()).digest()
    return hmac.new(key, expires.encode(), hashlib.sha256).hexdigest()


def signed_session(expires: int) -> str:
    """A sign-in that any copy of the app can check, so it survives Vercel starting new copies."""
    return f"{expires}.{_session_signature(str(expires))}"


def signed_session_ok(token: str) -> bool:
    if not SESSION_SECRET:
        return False
    expires, _, signature = token.partition(".")
    return expires.isdigit() and int(expires) > time.time() and hmac.compare_digest(signature, _session_signature(expires))


if __name__ == "__main__":
    if HOST not in ("127.0.0.1", "localhost", "::1") and not (PUBLIC_NO_AUTH or (AUTH_USER and AUTH_PASSWORD)):
        raise SystemExit("Public binding requires credentials or VOXEL1_PUBLIC_NO_AUTH=1.")
    init_db()
    print(f"Voxel1 prototype: http://{HOST}:{PORT}")
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    automation.recover(sys.modules[__name__])
    outlook.recover(sys.modules[__name__])
    stop = threading.Event()
    worker = threading.Thread(target=rhythm_worker, args=(stop,), daemon=True)
    worker.start()
    try:
        httpd.serve_forever()
    finally:
        stop.set()
        worker.join(timeout=12)
        httpd.server_close()

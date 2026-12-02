"""The daily lead search: once a day after the set time (only while its switch is on), the running plays take their
turn, each with its own search brief (play_engine). The old search against the whole ICP is gone (sir, 29 Nov).
Each day's search runs once and is never repeated that day, so a failure costs at most one search."""
import json
import logging
import os
import re
from contextlib import closing
from datetime import datetime, timezone

import growth
import provider_search

PER_DAY = 5
# The brief's focus countries for every offering (Qatar kept: leads elsewhere are welcome).
COUNTRIES = ["India", "UAE", "Saudi Arabia", "Qatar", "USA", "UK", "Germany", "Singapore"]
DEFAULT = {"enabled": True, "time": "10:00"}  # on by itself (sir, 2 Dec: the app searches on its own)


def init(db, run):
    run(db, "CREATE TABLE IF NOT EXISTS daily_leads (id TEXT PRIMARY KEY, config TEXT NOT NULL, updated_at TEXT NOT NULL)")
    run(db, """CREATE TABLE IF NOT EXISTS daily_leads_runs (
        day TEXT PRIMARY KEY, state TEXT NOT NULL, result TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL)""")


def config(db, run):
    row = run(db, "SELECT config FROM daily_leads WHERE id='daily'").fetchone()
    return {**DEFAULT, **(json.loads(row["config"]) if row else {})}


def save(db, run, payload):
    """The switch and the time (India time) on the Leads page."""
    current = config(db, run)
    if "enabled" in payload:
        if type(payload["enabled"]) is not bool:
            raise ValueError("enabled must be true or false.")
        current["enabled"] = payload["enabled"]
    if "time" in payload:
        value = str(payload["time"])
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Use a time in HH:MM format.")
        current["time"] = value
    run(db, """INSERT INTO daily_leads (id, config, updated_at) VALUES ('daily', ?, ?)
               ON CONFLICT(id) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at""",
        (json.dumps(current), growth.stamp()))
    return status(db, run)


def status(db, run):
    runs = []
    for row in run(db, "SELECT * FROM daily_leads_runs ORDER BY day DESC LIMIT 7"):
        runs.append({"day": row["day"], "state": row["state"], **(json.loads(row["result"]) if row["result"] else {})})
    try:
        import playbook
        per_day = playbook.rule_int(db, run, "daily_leads", PER_DAY)
    except Exception:
        per_day = PER_DAY
    return {**config(db, run), "per_day": per_day, "countries": COUNTRIES, "runs": runs}


def today(instant=None):
    local = (instant or datetime.now(timezone.utc)).astimezone(growth.IST)
    return local.date().isoformat(), local.strftime("%H:%M")


def claim(server, day):
    """Take today's search; False when it already ran (or is running) today."""
    with closing(server.connect()) as db, db:
        return bool(server.run(db, """INSERT INTO daily_leads_runs (day, state, updated_at) VALUES (?, 'running', ?)
            ON CONFLICT(day) DO NOTHING RETURNING day""", (day, growth.stamp())).fetchone())


def finish(server, day, state, result):
    with closing(server.connect()) as db, db:
        server.run(db, "UPDATE daily_leads_runs SET state=?, result=?, updated_at=? WHERE day=?",
                   (state, json.dumps(result), growth.stamp(), day))


class Busy(Exception):
    """A search by hand is running; today's search waits for the next minute (nothing was spent)."""


def search(server):
    """One search: up to PER_DAY new companies that Gemini approves as buyers of at least one offering."""
    if not all(os.environ.get(k) for k in ("APOLLO_API_KEY", "BRAVE_SEARCH_API_KEY", "GEMINI_API_KEY")):
        raise ValueError("The daily search needs APOLLO_API_KEY, BRAVE_SEARCH_API_KEY and GEMINI_API_KEY on the server.")
    if server.PUBLIC_NO_AUTH:
        raise ValueError("The daily search needs the app's sign-in turned on.")
    if not server.search_lock.acquire(blocking=False):
        raise Busy()
    try:
        # Plays run the lead search (sir, 28 Nov): today's plays take their turn, each with its brief.
        import play_engine
        with closing(server.connect()) as rdb:
            turn = play_engine.rotation(rdb, server.run)
        if not turn["today"]:
            # The old search against the whole ICP is gone (sir, 29 Nov): the plays are the only searches.
            raise ValueError("No running plays. Add a play in the Playbook and start it; the plays search in turn.")
        return play_engine.search_today(server)
    finally:
        server.search_lock.release()


def run_day(server, day):
    """Today's search, once. Returns the result saved for the day."""
    if not claim(server, day):
        return None
    try:
        result = search(server)
        state = "done"
    except Busy:
        with closing(server.connect()) as db, db:
            server.run(db, "DELETE FROM daily_leads_runs WHERE day=? AND state='running'", (day,))
        return None
    except (ValueError, provider_search.ProviderError, server.BudgetBlocked) as exc:
        result, state = {"message": str(exc)[:300]}, "failed"
    except Exception as exc:
        logging.exception("Daily lead search failed")
        result, state = {"message": f"The search failed ({type(exc).__name__}); it is tried again tomorrow."}, "failed"
    finish(server, day, state, result)
    return {"day": day, "state": state, **result}


def tick(server, instant=None):
    """Background step: after the set time, today's search runs once (only while the switch is on)."""
    with closing(server.connect()) as db:
        current = config(db, server.run)
    if not current["enabled"]:
        return
    # Round the clock (sir, 2 Dec: "It's not IST exercise"): the next play due searches whenever its turn comes, one at a time.
    import play_engine
    return play_engine.search_next(server, instant)


def run_now(server):
    """The "Search today now" button: today's search, if it has not run yet today."""
    day, _ = today()
    result = run_day(server, day)
    if result is None:
        raise ValueError("Today's search has already run (or another search is running). The next one is tomorrow.")
    return result

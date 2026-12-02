"""Delegated Microsoft Graph connection and explicit, revision-bound delivery queue."""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import growth

# The one mailbox allowed to send. OUTLOOK_SENDER on the server changes it without a code change.
SENDER = (os.environ.get("OUTLOOK_SENDER", "").strip() or "info@voxel1.com").lower()
SCOPES = "offline_access User.Read Mail.Send"
# A seller's mailbox also reads its inbox, so replies and bounces come back to the app (sellers.py).
SELLER_SCOPES = "offline_access User.Read Mail.Send Mail.ReadWrite"
LOCK = threading.RLock()
REQUIRED = ("OUTLOOK_CLIENT_ID", "OUTLOOK_CLIENT_SECRET", "OUTLOOK_TENANT_ID", "OUTLOOK_REDIRECT_URI", "OUTLOOK_TOKEN_KEY")


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS outlook_account (
        id INTEGER PRIMARY KEY, email TEXT NOT NULL, tokens TEXT NOT NULL, tested INTEGER NOT NULL DEFAULT 0)""")
    run(db, """CREATE TABLE IF NOT EXISTS outlook_states (
        state TEXT PRIMARY KEY, browser TEXT NOT NULL, verifier TEXT NOT NULL, expires BIGINT NOT NULL)""")
    run(db, """CREATE TABLE IF NOT EXISTS outlook_queue (
        id TEXT PRIMARY KEY, item_id BIGINT UNIQUE, revision INTEGER, service TEXT NOT NULL,
        recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
        timezone TEXT NOT NULL, state TEXT NOT NULL, result TEXT NOT NULL DEFAULT '',
        attempted_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""")
    # Which mailbox: 1 is the main mailbox; a seller's is sellers.ACCOUNT_BASE + their id (sir, 28 Nov).
    for table, column, kind in (("outlook_queue", "sender", "BIGINT NOT NULL DEFAULT 1"), ("outlook_states", "account", "BIGINT NOT NULL DEFAULT 1"),
                                ("outlook_queue", "graph_id", "TEXT NOT NULL DEFAULT ''"), ("outlook_queue", "conversation_id", "TEXT NOT NULL DEFAULT ''"),
                                ("outlook_account", "auth_error", "TEXT NOT NULL DEFAULT ''")):
        if os.environ.get("DATABASE_URL"):
            run(db, f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
        elif column not in [c[1] for c in run(db, f"PRAGMA table_info({table})").fetchall()]:
            run(db, f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def mailbox(api, account):
    """(email, scopes) of a mailbox: the main one, or a seller's."""
    if int(account) == 1:
        return SENDER, SCOPES
    import sellers
    with closing(api.connect()) as db:
        seller = sellers.get(db, api.run, sellers.seller_of_account(account))
    if not seller:
        raise ValueError("Seller not found.")
    return seller["email"].lower(), SELLER_SCOPES


def cipher():
    from cryptography.fernet import Fernet
    try:
        return Fernet(os.environ.get("OUTLOOK_TOKEN_KEY", ""))
    except (ValueError, TypeError):
        raise ValueError("OUTLOOK_TOKEN_KEY must be a valid Fernet encryption key.") from None


def require_private(api):
    if api.PUBLIC_NO_AUTH or not (api.AUTH_USER and api.AUTH_PASSWORD):
        raise ValueError("Enable private app sign-in before connecting Outlook or sending email.")


def settings():
    missing = [k for k in REQUIRED if not os.environ.get(k)]
    if missing:
        raise ValueError("Configure on the server: " + ", ".join(missing))
    tenant = os.environ["OUTLOOK_TENANT_ID"]
    if not re.fullmatch(r"[A-Za-z0-9.-]+", tenant):
        raise ValueError("Invalid Microsoft tenant ID.")
    redirect = os.environ["OUTLOOK_REDIRECT_URI"]
    parsed = urllib.parse.urlparse(redirect)
    if parsed.path != "/api/outlook/callback" or (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"))):
        raise ValueError("Use an HTTPS Outlook callback URL (HTTP is allowed only on localhost).")
    cipher()
    return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0"


def http(url, *, form=None, token=None, data=None, method=None, extra=None):
    headers = dict(extra or {})
    raw = None
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        raw = urllib.parse.urlencode(form).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
        raw = json.dumps(data).encode()
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=raw, headers=headers, method=method), timeout=25) as response:
            content = response.read()
            return response.status, json.loads(content) if content else {}
    except urllib.error.HTTPError as exc:
        # Never expose provider responses containing credentials, codes, or messages; only Microsoft's error name and code.
        code = ""
        try:
            data = json.loads(exc.read() or b"{}")
            name = re.sub(r"[^a-z_]", "", str(data.get("error") if isinstance(data.get("error"), str) else (data.get("error") or {}).get("code", "")).lower())[:40]
            nums = [str(n) for n in (data.get("error_codes") or []) if str(n).isdigit()][:2]
            code = ", ".join([name] + [f"AADSTS{n}" for n in nums] if name else [f"AADSTS{n}" for n in nums])
        except Exception:
            pass
        raise ValueError(f"Microsoft request failed (HTTP {exc.code}{': ' + code if code else ''}). Check account permissions and reconnect if needed.") from None
    except (OSError, ValueError):
        raise RuntimeError("Microsoft response was unavailable. Check Sent Items before retrying a send.") from None


def begin(api, account=1):
    require_private(api)
    authority = settings()
    email, scopes = mailbox(api, account)
    state, browser, verifier = (secrets.token_urlsafe(40) for _ in range(3))
    with closing(api.connect()) as db, db:
        api.run(db, "DELETE FROM outlook_states WHERE expires<?", (int(time.time()),))
        api.run(db, "INSERT INTO outlook_states (state, browser, verifier, expires, account) VALUES (?, ?, ?, ?, ?)",
                (state, hashlib.sha256(browser.encode()).hexdigest(), verifier, int(time.time()) + 600, int(account)))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {"client_id": os.environ["OUTLOOK_CLIENT_ID"], "response_type": "code", "response_mode": "query",
              "redirect_uri": os.environ["OUTLOOK_REDIRECT_URI"], "scope": scopes, "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256", "login_hint": email, "prompt": "select_account"}
    return authority + "/authorize?" + urllib.parse.urlencode(params), browser


def callback(api, query, browser):
    require_private(api)
    authority = settings()
    state, code = query.get("state", [""])[0], query.get("code", [""])[0]
    with closing(api.connect()) as db, db:
        row = api.run(db, "DELETE FROM outlook_states WHERE state=? RETURNING *", (state,)).fetchone()
    if not row or row["expires"] < time.time() or not browser or not secrets.compare_digest(row["browser"], hashlib.sha256(browser.encode()).hexdigest()):
        raise ValueError("Outlook sign-in expired or the browser changed. Start Connect Outlook again.")
    if not code or "error" in query:
        raise ValueError("Microsoft sign-in was cancelled or permission was not granted.")
    account = int(row["account"] if "account" in row.keys() else 1)
    email, scopes = mailbox(api, account)
    _, tokens = http(authority + "/token", form={"client_id": os.environ["OUTLOOK_CLIENT_ID"],
        "client_secret": os.environ["OUTLOOK_CLIENT_SECRET"], "grant_type": "authorization_code", "code": code,
        "code_verifier": row["verifier"], "redirect_uri": os.environ["OUTLOOK_REDIRECT_URI"], "scope": scopes})
    _, user = http("https://graph.microsoft.com/v1.0/me?$select=mail,userPrincipalName", token=tokens["access_token"])
    if email not in {str(user.get(k, "")).lower() for k in ("mail", "userPrincipalName")}:
        raise ValueError("Connect the requested mailbox: " + email)
    if not tokens.get("refresh_token"):
        raise ValueError("Microsoft did not grant offline access. Reconnect and grant the requested permissions.")
    tokens["expires_at"] = time.time() + int(tokens.get("expires_in", 3600))
    encrypted = cipher().encrypt(json.dumps(tokens).encode()).decode()
    with LOCK, closing(api.connect()) as db, db:
        reconnect = api.run(db, "SELECT tested FROM outlook_account WHERE id=? AND email=?", (account, email)).fetchone()
        # Signing the same mailbox in again keeps its tested state, so emails held by an expired sign-in go out at once.
        api.run(db, """INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET email=excluded.email, tokens=excluded.tokens, tested=excluded.tested, auth_error=''""",
                (account, email, encrypted, int(bool(reconnect and reconnect["tested"]))))
        api.run(db, "UPDATE outlook_queue SET result='' WHERE sender=? AND state='queued'", (account,))
        growth.event(db, api.run, "global", None, None, "outlook_connected", {"sender": email})


def access_token(api, account=1):
    settings()
    scopes = SCOPES if int(account) == 1 else SELLER_SCOPES
    with LOCK:
        with closing(api.connect()) as db:
            row = api.run(db, "SELECT * FROM outlook_account WHERE id=?", (int(account),)).fetchone()
        if not row:
            raise ValueError("Connect Outlook first.")
        try:
            tokens = json.loads(cipher().decrypt(row["tokens"].encode()))
        except Exception:
            raise ValueError("Stored Outlook connection cannot be decrypted. Restore its encryption key or reconnect.") from None
        if tokens.get("expires_at", 0) < time.time() + 90:
            try:
                _, fresh = http(settings() + "/token", form={"client_id": os.environ["OUTLOOK_CLIENT_ID"],
                    "client_secret": os.environ["OUTLOOK_CLIENT_SECRET"], "grant_type": "refresh_token",
                    "refresh_token": tokens["refresh_token"], "scope": scopes})
            except ValueError as exc:
                # Sir, 1 Dec: Mirah's renewal failed after a password change and nothing said so. It shows on her card now.
                with closing(api.connect()) as db, db:
                    api.run(db, "UPDATE outlook_account SET auth_error=? WHERE id=?", (str(exc)[:300], int(account)))
                raise
            tokens.update(fresh)
            tokens["expires_at"] = time.time() + int(fresh.get("expires_in", 3600))
            with closing(api.connect()) as db, db:
                api.run(db, "UPDATE outlook_account SET tokens=?, auth_error='' WHERE id=?", (cipher().encrypt(json.dumps(tokens).encode()).decode(), int(account)))
        return tokens["access_token"]


def status(db, run):
    import growth
    account, queue = growth.fetch_many(db, run, [("SELECT email, tested FROM outlook_account WHERE id=1",),
        ("SELECT id, item_id, service, recipient, timezone, state, result, created_at FROM outlook_queue ORDER BY created_at DESC LIMIT 50",)])
    row = account[0] if account else None
    return {"sender": SENDER, "connected": bool(row), "tested": bool(row and row["tested"]),
            "missing": [k for k in REQUIRED if not os.environ.get(k)],
            "queue": [dict(r) for r in queue]}


def queue(api, payload):
    require_private(api)
    with LOCK, closing(api.connect()) as db, db:
        item = api.run(db, "SELECT * FROM growth_items WHERE id=?", (payload.get("item_id"),)).fetchone()
        # Lead emails go from the lead's seller's mailbox (sir, 28 Nov); client updates and leads with no seller from the main one.
        import sellers
        seller = sellers.seller_for_lead(db, api.run, item["lead_id"]) if item and item["lead_id"] is not None else sellers.default_seller(db, api.run)
        if not seller:
            # Sir, 1 Dec: "I'm not sending anything from my email": nothing automated goes from the main mailbox.
            raise ValueError("No one from the sales team sends this email. Give its play to someone on the Sales team, or set "
                             "Rules › Signature › Who sends when no one is set. Nothing goes from your own mailbox.")
        account = sellers.account_of(seller["id"])
        row = api.run(db, "SELECT tested FROM outlook_account WHERE id=?", (account,)).fetchone()
        if seller and seller["state"] != "ready":
            raise ValueError(seller["name"] + "'s mailbox is " + ("warming up" if seller["state"] == "warming" else "paused") + ". The email waits until it is ready.")
        if not row or not row["tested"]:
            raise ValueError(("Connect " + seller["name"] + "'s mailbox (" + seller["email"] + ") and send its self-test" if seller else "Connect Outlook and send the self-test") + " before queuing lead outreach.")
        if not item or item["kind"] != "outreach" or item["channel"] != "Email" or item["state"] != "approved" or type(payload.get("revision")) is not int or item["revision"] != payload["revision"]:
            raise ValueError("Review and approve the current email draft before sending.")
        if growth.is_paused(db, api.run, item["service"]):
            raise ValueError("Resume this workspace before queuing email.")
        client = None
        if item["lead_id"] is None:
            import playbook
            client = playbook.client_recipient(db, api.run, item["id"])
            if not client:
                raise ValueError("This email has no lead or client contact to send to.")
            recipient = client["email"].strip()
        else:
            lead = api.run(db, "SELECT * FROM leads WHERE id=? AND service=?", (item["lead_id"], item["service"])).fetchone()
            if not lead or lead["review_decision"] != "active" or lead["status"] == "not_interested":
                raise ValueError("This lead is inactive or not interested.")
            recipient = str(lead["email"] or "").strip()
            import playbook
            if item["label"] == "First contact" and playbook.rule(db, api.run, "no_clients_cold")[0] and playbook.is_client_company(db, api.run, lead["company"]):
                raise ValueError("This company is a client. Send them a client update instead of a first-contact email.")
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", recipient) or payload.get("recipient") != recipient:
            raise ValueError("Confirm the lead's current business email address.")
        if payload.get("permission_confirmed") is not True:
            raise ValueError("Confirm permission to contact this recipient.")
        zone = payload.get("timezone", "")
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            raise ValueError("Enter a valid recipient timezone, such as Asia/Riyadh.") from None
        api.run(db, "DELETE FROM outlook_queue WHERE item_id=? AND state='cancelled'", (item["id"],))
        if api.run(db, "SELECT id FROM outlook_queue WHERE item_id=?", (item["id"],)).fetchone():
            raise ValueError("This draft already has a delivery record. Do not queue it twice.")
        job_id = secrets.token_urlsafe(18)
        api.run(db, """INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at, sender)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)""", (job_id, item["id"], item["revision"], item["service"], recipient, item["title"], with_signature(db, api.run, item["body"], seller), zone, api.now(), account))
        growth.event(db, api.run, item["service"], item["id"], item["lead_id"], "email_queued", {"recipient": recipient, "timezone": zone, "revision": item["revision"], "permission_confirmed": True})
    return {"message": "Queued for 09:00–17:00 weekdays in the recipient's timezone. Pause controls apply."}


def with_signature(db, run, body, seller=None, sig=None):
    """The signature goes under "Kind regards," in every email, once: the seller's, or yours for the main mailbox.
    `sig` may be given when it was already built (the previews build each seller's once)."""
    import playbook
    sig = playbook.signature_block(db, run, seller) if sig is None else sig
    if sig:
        if sig in body:
            return body
        # The signature goes under "Kind regards," and above the opt-out line, with the seller's name once
        # (sir, 29 Nov: name, phone, email and website; no image). An old opt-out line becomes the short one (30 Nov).
        import ai_draft
        body = ai_draft.OPT_OUT_OLD.sub(ai_draft.OPT_OUT, body)
        head, mark, tail = body.partition(ai_draft.OPT_OUT)
        lines = head.rstrip().split("\n")
        closes = [i for i, x in enumerate(lines) if x.strip().lower().rstrip(",") in ("kind regards", "best regards", "regards")]
        if closes:
            lines = lines[:closes[-1] + 1]  # whatever the writer put under "Kind regards," is replaced by the real signature
        names = {"The Voxel1 team"} | ({seller["name"], seller["name"].split()[0]} if seller and seller.get("name") else set())
        if lines and lines[-1].strip().rstrip(",") in names:
            lines.pop()
        head = "\n".join(lines).rstrip()
        joined = head + ("\n" if head.endswith(",") else "\n\n") + sig
        return joined + ("\n\n" + mark + tail if mark else "")
    import ai_draft
    return ai_draft.OPT_OUT_OLD.sub(ai_draft.OPT_OUT, body)


def to_html(text):
    """The email as simple HTML (sir, 30 Nov: the name and company in bold): paragraphs and line breaks as written, **...**
    in bold, the signature's website as a link (1 Dec), nothing else: no images, colours or fonts, so it still reads and
    lands like a plain email."""
    import html
    import re as _re
    paras = [p for p in str(text or "").replace("\r", "").split("\n\n")]
    out = []
    import ai_draft
    for p in paras:
        safe = html.escape(p).replace("\n", "<br>")
        if p.strip() == ai_draft.OPT_OUT:
            # A footnote (sir, 30 Nov): set apart by a thin line, small and grey; the only styling in the email.
            out.append(f'<p style="margin:22px 0 0;padding-top:10px;border-top:1px solid #e4e4e7;font-size:11px;line-height:15px;color:#8a8a8f">{safe}</p>')
            continue
        line = _re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
        # The website in the signature is a real link (sir, 1 Dec: "www.voxel1.com is not turning blue as a URL").
        line = _re.sub(r"(?<![\w/@.])(www\.[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})(?![\w.])", r'<a href="https://\1">\1</a>', line, flags=_re.I)
        out.append("<p>" + line + "</p>")
    return "<html><body>" + "".join(out) + "</body></html>"


def sending_rules(api):
    """The sending rules, or None when they cannot be read (then nothing is sent this round, so pauses are never skipped)."""
    try:
        import playbook
        with closing(api.connect()) as db:
            return playbook.send_rules(db, api.run)
    except Exception as exc:
        import logging
        logging.error("Sending rules could not be read; nothing is sent this round: %s", type(exc).__name__)
        return None


def paused_play(api, job):
    """True when the email's lead belongs to a paused play."""
    try:
        import playbook
        with closing(api.connect()) as db:
            item = api.run(db, "SELECT lead_id FROM growth_items WHERE id=?", (job["item_id"],)).fetchone()
            play = playbook.play_for_lead(db, api.run, item["lead_id"]) if item and item["lead_id"] else None
            return bool(play and play["status"] == "paused")
    except Exception:
        return False


def send(token, recipient, subject, body):
    code, _ = http("https://graph.microsoft.com/v1.0/me/sendMail", token=token, data={"message": {
        "subject": subject, "body": {"contentType": "HTML", "content": to_html(body)},
        "toRecipients": [{"emailAddress": {"address": recipient}}]}, "saveToSentItems": True})
    if code != 202:
        raise RuntimeError("Microsoft did not acknowledge the send. Check Sent Items before retrying.")


FREE_MAIL_DOMAINS = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "hotmail.com", "outlook.com", "live.com", "icloud.com", "rediffmail.com", "proton.me", "zoho.com", "aol.com"}
GRAPH = "https://graph.microsoft.com/v1.0/me/messages"
IMMUTABLE = {"Prefer": 'IdType="ImmutableId"'}  # ids that stay the same after the message moves to Sent Items


def send_threaded(token, recipient, subject, body, reply_to="", quote=False):
    """A seller's email: a follow-up goes as a reply to the first email, so the buyer sees one conversation.
    Returns (message id, conversation id) so replies can be matched to it."""
    if reply_to:
        _, draft = http(f"{GRAPH}/{urllib.parse.quote(reply_to)}/createReply", token=token, data={}, extra=IMMUTABLE)
        content = to_html(body)
        if quote:  # an answer to their message keeps it quoted underneath
            content += str(((draft.get("body") or {}).get("content")) or "")
        http(f"{GRAPH}/{urllib.parse.quote(draft['id'])}", token=token, method="PATCH", extra=IMMUTABLE,
             data={"body": {"contentType": "HTML", "content": content}, "toRecipients": [{"emailAddress": {"address": recipient}}]})
    else:
        _, draft = http(GRAPH, token=token, extra=IMMUTABLE, data={"subject": subject, "body": {"contentType": "HTML", "content": to_html(body)},
                                                                    "toRecipients": [{"emailAddress": {"address": recipient}}]})
    code, _ = http(f"{GRAPH}/{urllib.parse.quote(draft['id'])}/send", token=token, data={}, extra=IMMUTABLE)
    if code != 202:
        raise RuntimeError("Microsoft did not acknowledge the send. Check Sent Items before retrying.")
    return draft.get("id", ""), draft.get("conversationId", "")


APPROVED_SUBJECT = "Saving on structural steel"


def safe_subject(db, run, subject, lead=None):
    """The subject as it may go out: the company name cut to how people say it, sentence case, and never a word the owner
    ruled out (then the owner's approved subject is used, kept as a reply's "Re:" when it is one)."""
    import subject_lab
    company = ""
    try:
        company = (dict(lead) if lead is not None else {}).get("company") or ""
    except (TypeError, ValueError):
        company = ""
    text = str(subject or "").strip()
    reply = re.match(r"^\s*re:\s*", text, re.I)
    core = text[reply.end():] if reply else text
    core = subject_lab.clean(core, company)
    if company:
        # A long name written another way (e.g. "AFCONS Infrastructure Limited - A Shapoorji Pallonji Group Company").
        short = subject_lab.short_company(company)
        tail = company[len(short):] if company.lower().startswith(short.lower()) else ""
        if tail.strip(" ,.-"):
            core = core.replace(tail.strip(), "").replace(tail, "").strip(" ,.-") or core
    if subject_lab.has_banned(core, subject_lab.banned(db, run)) or not core:
        core = APPROVED_SUBJECT
    return ("Re: " if reply else "") + core


def _subject_ok(db, run, subject, lead_id):
    lead = run(db, "SELECT company FROM leads WHERE id=?", (lead_id,)).fetchone()
    return safe_subject(db, run, subject, lead) == str(subject or "").strip()


def thread_of(db, run, job):
    """The first email sent to the same person from the same mailbox: a follow-up replies to it. Our answer to their
    reply replies to their message itself (it is in this seller's inbox)."""
    item = run(db, "SELECT lead_id, label FROM growth_items WHERE id=?", (job["item_id"],)).fetchone()
    if not item or item["lead_id"] is None:
        return ""
    if item["label"] == "Reply":
        try:
            row = run(db, """SELECT d.reply_id FROM pb_reply_draft d JOIN pb_replies r ON r.id=d.reply_id
                             WHERE d.item_id=? AND ?=r.seller_id + 1000""", (job["item_id"], int(job["sender"]))).fetchone()
        except Exception:
            row = None
        if row:
            return row["reply_id"]
    row = run(db, """SELECT q.graph_id, q.subject FROM outlook_queue q JOIN growth_items g ON g.id=q.item_id WHERE g.lead_id=? AND q.sender=? AND q.state='accepted'
                     AND q.graph_id<>'' ORDER BY q.attempted_at LIMIT 1""", (item["lead_id"], job["sender"])).fetchone()
    if row and not _subject_ok(db, run, row["subject"], item["lead_id"]):
        # The first email went with a subject that breaks the owner's rules (sir, 1 Dec: AFCONS): the follow-up starts a
        # fresh email with a clean subject instead of repeating "RE: <that subject>" to the same person.
        return ""
    return row["graph_id"] if row else ""


def test_email(api, account=1):
    require_private(api)
    email, _ = mailbox(api, account)
    token = access_token(api, account)
    job_id = secrets.token_urlsafe(18)
    with LOCK, closing(api.connect()) as db, db:
        if growth.is_paused(db, api.run, "global"):
            raise ValueError("Clear the global pause before sending the self-test.")
        count = api.run(db, "SELECT COUNT(*) AS n FROM outlook_queue WHERE service='test' AND attempted_at>=?", (datetime.now(timezone.utc).date().isoformat(),)).fetchone()["n"]
        if count >= 3:
            raise ValueError("Three test attempts have been used today. Check your mailbox before trying tomorrow.")
        api.run(db, "INSERT INTO outlook_queue (id, service, recipient, subject, body, timezone, state, attempted_at, created_at, sender) VALUES (?, 'test', ?, 'Outlook connection test', '', 'UTC', 'sending', ?, ?, ?)",
                (job_id, email, api.now(), api.now(), int(account)))
    try:
        send(token, email, "Voxel1 Growth Engine — Outlook connection test", "This test confirms that Growth Engine can submit email through your connected Outlook mailbox. No lead outreach has been sent by this test.")
    except Exception:
        with closing(api.connect()) as db, db:
            api.run(db, "UPDATE outlook_queue SET state='uncertain', result='Self-test outcome unknown. Check Inbox and Sent Items.' WHERE id=?", (job_id,))
        raise ValueError("Self-test outcome unknown. Check Inbox and Sent Items before trying again.") from None
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE outlook_account SET tested=1 WHERE id=?", (int(account),))
        api.run(db, "UPDATE outlook_queue SET state='accepted', result='Microsoft accepted self-test; check Inbox and Sent Items.' WHERE id=?", (job_id,))
    return {"message": "Microsoft accepted the test email to " + email + ". Check Inbox and Sent Items; acceptance is not proof of delivery."}


def recover(api):
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE outlook_queue SET state='uncertain', result='Server restarted during submission. Check Sent Items; this email will not be retried automatically.' WHERE state='sending'")


def _from_sellers_only(db, run):
    """An email queued on the main mailbox before 1 Dec moves to the seller who now sends it; with nobody, it waits there and
    is never sent from the main mailbox (sir, 1 Dec: "if anything goes from my email, it's by my choice and manually done")."""
    import sellers
    for job in [dict(r) for r in run(db, "SELECT q.id, g.lead_id FROM outlook_queue q LEFT JOIN growth_items g ON g.id=q.item_id "
                                         "WHERE q.state='queued' AND q.sender=1").fetchall()]:
        seller = sellers.seller_for_lead(db, run, job["lead_id"]) if job["lead_id"] is not None else sellers.default_seller(db, run)
        if seller:
            run(db, "UPDATE outlook_queue SET sender=?, result='' WHERE id=?", (sellers.account_of(seller["id"]), job["id"]))
        else:
            run(db, "UPDATE outlook_queue SET result=? WHERE id=?", ("Waiting: give its play to someone on the Sales team.", job["id"]))


def gap_minutes(key):
    """Minutes a mailbox waits before its next email: 3 to 6, varied, the way a person sends (sir, 1 Dec: a burst of
    emails in the same minute looks like a campaign to spam filters)."""
    return 3 + int(hashlib.sha256(str(key).encode()).hexdigest(), 16) % 4


def fair_order(items, group_of):
    """items, already in queue order, taken in turns by group: the oldest of each group, then the second oldest of each,
    and so on (sir, 3 Dec: the day's emails shared between the plays, not whoever queued first). group_of(item) is the
    item's (mailbox, play). A group with nothing left drops out, so its turns go to the others."""
    seen, ranked = {}, []
    for index, item in enumerate(items):
        group = group_of(item)
        seen[group] = seen.get(group, 0) + 1
        ranked.append((seen[group], index, item))
    return [item for _, _, item in sorted(ranked, key=lambda r: (r[0], r[1]))]


def _share_between_plays(db, run, jobs):
    """The queued emails in turns between the plays, within each mailbox."""
    ids = sorted({j["item_id"] for j in jobs if j["item_id"] is not None})
    if len(jobs) < 2 or not ids:
        return jobs
    import sellers
    lead_of = {r["id"]: r["lead_id"] for r in run(db, f"SELECT id, lead_id FROM growth_items WHERE id IN ({','.join('?' * len(ids))})", tuple(ids)).fetchall()}
    play_of = {}
    sellers.sellers_for_leads(db, run, list(lead_of.values()), play_of)
    return fair_order(jobs, lambda j: (int(j["sender"] or 1), play_of.get(lead_of.get(j["item_id"]), "")))


def tick(api, instant=None):
    require_private(api)
    instant = instant or datetime.now(timezone.utc)
    with closing(api.connect()) as db, db:
        _from_sellers_only(db, api.run)
        tested = {r["id"] for r in api.run(db, "SELECT id FROM outlook_account WHERE tested=1").fetchall()}
        jobs = [dict(r) for r in api.run(db, "SELECT * FROM outlook_queue WHERE state='queued' AND sender<>1 ORDER BY created_at")
                if int(r["sender"] or 1) in tested]
        jobs = _share_between_plays(db, api.run, jobs)
    if not jobs:
        return
    sr = sending_rules(api)
    if sr is None:
        return
    import playbook
    for job in jobs:
        local = instant.astimezone(ZoneInfo(job["timezone"]))
        if not playbook.can_send_now(sr, job["timezone"], local):
            continue
        if paused_play(api, job):
            continue  # its play is paused: the email waits in the queue until the play runs again
        sender = int(job.get("sender") or 1)
        try:
            token = access_token(api, sender)
        except (ValueError, RuntimeError):
            with closing(api.connect()) as db, db:
                import sellers as _s
                who = (_s.get(db, api.run, _s.seller_of_account(sender)) or {}).get("name", "This mailbox") if sender != 1 else "The main mailbox"
                api.run(db, "UPDATE outlook_queue SET result=? WHERE state='queued' AND sender=?",
                        (f"Waits: {who}'s Outlook sign-in has expired; it goes out as soon as {who.split()[0]} signs in again", sender))
            continue
        with LOCK, closing(api.connect()) as db, db:
            if growth.is_paused(db, api.run, job["service"]):
                continue
            item = api.run(db, "SELECT * FROM growth_items WHERE id=?", (job["item_id"],)).fetchone()
            lead = api.run(db, "SELECT * FROM leads WHERE id=?", (item["lead_id"] if item else -1,)).fetchone()
            if item and item["lead_id"] is None:
                # A client update: it goes to the client project's contact, checked again at send time.
                import playbook
                client = playbook.client_recipient(db, api.run, item["id"])
                lead = {"email": client["email"], "review_decision": "active", "status": "client"} if client else None
            if not item or item["state"] != "approved" or item["revision"] != job["revision"] or not lead or lead["email"] != job["recipient"] or lead["review_decision"] != "active" or lead["status"] == "not_interested":
                api.run(db, "UPDATE outlook_queue SET state='cancelled', result='Draft or lead changed; review and queue again.' WHERE id=? AND state='queued'", (job["id"],))
                continue
            # One person, one conversation (sir, 1 Dec: "the same lead will not receive two different emails from us"): the
            # address is checked, not only the lead, since one person can be saved twice (two offerings, a manual add).
            # A second first email to an address we already wrote to is never sent, nor anything to an address that said stop.
            blocked = None
            if item["lead_id"] is not None:
                if api.run(db, "SELECT 1 FROM leads WHERE LOWER(TRIM(email))=LOWER(TRIM(?)) AND status='not_interested' LIMIT 1", (job["recipient"],)).fetchone():
                    blocked = "Not sent: this person asked not to be emailed."
                elif item["label"] == "First contact" and api.run(db, """SELECT 1 FROM outlook_queue q JOIN growth_items g ON g.id=q.item_id
                        WHERE LOWER(TRIM(q.recipient))=LOWER(TRIM(?)) AND q.id<>? AND g.id<>? AND q.state IN ('accepted', 'sending', 'uncertain') LIMIT 1""",
                        (job["recipient"], job["id"], item["id"])).fetchone():
                    blocked = "Not sent: this person already had an email from us."
            if blocked:
                api.run(db, "UPDATE outlook_queue SET state='cancelled', result=? WHERE id=? AND state='queued'", (blocked, job["id"]))
                continue
            # One company hears from us at most once a week across all plays (sir, 29 Nov): an email to another person at
            # the same company waits. Follow-ups to the same person are not held back.
            domain = str(job["recipient"]).rsplit("@", 1)[-1].strip().lower()
            if item["lead_id"] is not None and domain and domain not in FREE_MAIL_DOMAINS:
                week = (instant - timedelta(days=7)).astimezone(timezone.utc).isoformat()
                if api.run(db, """SELECT 1 FROM outlook_queue WHERE state IN ('accepted', 'sending', 'uncertain') AND attempted_at>=?
                                  AND LOWER(recipient) LIKE ? AND LOWER(recipient)<>LOWER(?) AND service<>'test' LIMIT 1""", (week, f"%@{domain}", job["recipient"])).fetchone():
                    api.run(db, "UPDATE outlook_queue SET result='Waits: someone else at this company was emailed in the last 7 days.' WHERE id=?", (job["id"],))
                    continue
            # UTC-day cap includes uncertain attempts; never reset on a restart.
            day = instant.astimezone(timezone.utc).date().isoformat()
            if sender == 1:
                count = api.run(db, "SELECT COUNT(*) AS n FROM outlook_queue WHERE service=? AND attempted_at>=? AND sender=1", (job["service"], day)).fetchone()["n"]
                if count >= sr["cap"]:
                    continue
            else:
                # A seller's mailbox: its own ramped cap (warming or paused sends nothing).
                import sellers
                seller = sellers.get(db, api.run, sellers.seller_of_account(sender))
                if not seller or sellers.sent_today(db, api.run, seller["id"], day) >= sellers.cap_today(seller, instant.date()):
                    continue
                last = api.run(db, "SELECT MAX(attempted_at) AS t FROM outlook_queue WHERE sender=? AND attempted_at IS NOT NULL AND attempted_at<>''", (sender,)).fetchone()["t"]
                try:
                    if last and datetime.fromisoformat(str(last).replace("Z", "+00:00")) > instant - timedelta(minutes=gap_minutes(job["id"])):
                        continue  # this mailbox sent a moment ago: the next email waits a few minutes
                except ValueError:
                    pass
            claimed = api.run(db, "UPDATE outlook_queue SET state='sending', attempted_at=? WHERE id=? AND state='queued' RETURNING id", (instant.isoformat(), job["id"])).fetchone()
            if not claimed:
                continue
            # The signature and opt-out line as they are now, not as they were when it was queued (sir, 30 Nov: a queued
            # email still had the old signature). The approved wording itself is unchanged.
            import sellers as _sellers
            fresh = with_signature(db, api.run, item["body"], _sellers.get(db, api.run, _sellers.seller_of_account(sender)) if sender != 1 else None)
            if fresh != job["body"]:
                api.run(db, "UPDATE outlook_queue SET body=? WHERE id=?", (fresh, job["id"]))
                job["body"] = fresh
            # The last check before anything leaves (sir, 1 Dec: "a shit subject went to a very important potential
            # client"): whoever wrote it, the subject goes with the company as people say it and without a word you ruled out.
            subject = safe_subject(db, api.run, job["subject"], lead)
            if subject != job["subject"]:
                api.run(db, "UPDATE outlook_queue SET subject=? WHERE id=?", (subject, job["id"]))
                job["subject"] = subject
        ids = ("", "")
        try:
            if sender == 1:
                send(token, job["recipient"], job["subject"], job["body"])
            else:
                with closing(api.connect()) as db:
                    reply_to = thread_of(db, api.run, job)
                if not reply_to and str(job["subject"]).lower().startswith("re:") and item["label"] in ("Follow-up", "Last follow-up"):
                    job["subject"] = job["subject"][3:].strip()  # a fresh email, not a reply: no "Re:"
                ids = send_threaded(token, job["recipient"], job["subject"], job["body"], reply_to, quote=item["label"] == "Reply")
        except Exception:
            with closing(api.connect()) as db, db:
                api.run(db, "UPDATE outlook_queue SET state='uncertain', result='Submission failed or outcome unknown. Check Sent Items; no automatic retry.' WHERE id=?", (job["id"],))
            continue
        with closing(api.connect()) as db, db:
            api.run(db, "UPDATE outlook_queue SET state='accepted', result='Microsoft accepted submission; delivery is not confirmed.', graph_id=?, conversation_id=? WHERE id=?",
                    (ids[0] or "", ids[1] or "", job["id"]))
            api.run(db, "UPDATE growth_items SET state='done', revision=revision+1, updated_at=? WHERE id=? AND revision=?", (api.now(), job["item_id"], job["revision"]))
            growth.event(db, api.run, job["service"], job["item_id"], item["lead_id"], "outlook_accepted", {"recipient": job["recipient"], "revision": job["revision"]})

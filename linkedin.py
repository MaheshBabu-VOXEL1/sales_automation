"""The company LinkedIn Page (Voxel1 BIM): connect once, post approved images with a caption, read their numbers.

Only the Page is ever used: the app asks LinkedIn for company-page permissions (w_organization_social,
r_organization_social, rw_organization_admin), never for posting as a person, and every post's author is the Page.

Setup (server environment, never sent to the browser):
  LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET  the "Voxel1 Growth Engine" app at linkedin.com/developers
  LINKEDIN_TOKEN_KEY                          a Fernet key that encrypts the stored connection
  optional LINKEDIN_ORGANIZATION_ID (default 35917912, Voxel1 BIM), LINKEDIN_REDIRECT_URI (default this site's
  /api/linkedin/callback, which must also be listed under the app's Auth tab), LINKEDIN_VERSION (YYYYMM).

A page admin clicks Connect LinkedIn once and allows access. LinkedIn's access lasts about 60 days; when LinkedIn also
gives a refresh token the connection renews itself, otherwise the screen asks for Connect again before it runs out.
Posting needs the Community Management API to be approved for the app.
"""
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

import growth

AUTHORIZE = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
API = "https://api.linkedin.com/rest/"
SCOPES = "w_organization_social r_organization_social rw_organization_admin"
DEFAULT_ORGANIZATION = "35917912"  # linkedin.com/company/35917912: Voxel1 BIM
DEFAULT_VERSION = "202610"
CAPTION_LIMIT = 3000
REQUIRED = ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_TOKEN_KEY")
LOCK = threading.RLock()


def init(db, run):
    run(db, """CREATE TABLE IF NOT EXISTS linkedin_account (
        id INTEGER PRIMARY KEY, page TEXT NOT NULL, tokens TEXT NOT NULL, connected_at TEXT NOT NULL)""")
    run(db, """CREATE TABLE IF NOT EXISTS linkedin_states (
        state TEXT PRIMARY KEY, browser TEXT NOT NULL, expires BIGINT NOT NULL)""")


def env(name):
    return os.environ.get(name, "").strip()


def organization():
    org = env("LINKEDIN_ORGANIZATION_ID") or DEFAULT_ORGANIZATION
    if not org.isdigit():
        raise ValueError("LINKEDIN_ORGANIZATION_ID must be the number in the Page's address (linkedin.com/company/<number>).")
    return "urn:li:organization:" + org


def version():
    v = env("LINKEDIN_VERSION") or DEFAULT_VERSION
    return v if re.fullmatch(r"20\d{4}", v) else DEFAULT_VERSION


def redirect_uri():
    import own_posts
    uri = env("LINKEDIN_REDIRECT_URI") or (own_posts.public_url() + "/api/linkedin/callback" if own_posts.public_url() else "")
    parsed = urllib.parse.urlparse(uri)
    if parsed.path != "/api/linkedin/callback" or (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"))):
        raise ValueError("Set LINKEDIN_REDIRECT_URI to this site's https address ending in /api/linkedin/callback.")
    return uri


def configured():
    return all(env(k) for k in REQUIRED)


def cipher():
    from cryptography.fernet import Fernet
    try:
        return Fernet(env("LINKEDIN_TOKEN_KEY"))
    except (ValueError, TypeError):
        raise ValueError("LINKEDIN_TOKEN_KEY must be a valid Fernet encryption key.") from None


def settings():
    missing = [k for k in REQUIRED if not env(k)]
    if missing:
        raise ValueError("LinkedIn is not set up on the server: add " + ", ".join(missing) + ".")
    cipher()
    organization()
    return redirect_uri()


def require_private(api):
    if api.PUBLIC_NO_AUTH or not (api.AUTH_USER and api.AUTH_PASSWORD):
        raise ValueError("Enable private app sign-in before connecting LinkedIn.")


def stored(db, run):
    row = run(db, "SELECT * FROM linkedin_account WHERE id=1").fetchone()
    if not row:
        return None
    try:
        return {"page": row["page"], "connected_at": row["connected_at"], **json.loads(cipher().decrypt(row["tokens"].encode()))}
    except Exception:
        return {"page": row["page"], "connected_at": row["connected_at"], "broken": True}


def status(db, run):
    """For the screen: set up or not, connected or not, and until when. Never includes tokens."""
    out = {"configured": configured(), "connected": False, "page": "", "until": "", "renews": False}
    if not out["configured"]:
        return out
    try:
        account = stored(db, run)
    except ValueError:
        return out
    if not account or account.get("broken"):
        return out
    renews = bool(account.get("refresh_token")) and account.get("refresh_expires_at", 0) > time.time()
    until = account.get("refresh_expires_at", 0) if renews else account.get("expires_at", 0)
    out.update(connected=until > time.time(), page=account["page"], renews=renews,
               until=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)) if until else "")
    return out


def safe_error(exc):
    """A reason that is safe to show: LinkedIn's message without tokens or codes."""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = json.loads(exc.read().decode("utf-8", "replace"))
            message = str(body.get("message") or body.get("error_description") or "")[:300]
        except (ValueError, AttributeError):
            message = ""
        hint = {401: " (reconnect LinkedIn)", 403: " (LinkedIn has not given this app the Page permission yet: check the Community Management API approval)"}.get(exc.code, "")
        return f"LinkedIn returned HTTP {exc.code}" + (f": {message}" if message else "") + hint
    return "LinkedIn could not be reached"


def call(method, url, token=None, body=None, form=None, raw=None, content_type=None, timeout=60):
    """One LinkedIn request; returns (headers, parsed JSON or {})."""
    headers = {"LinkedIn-Version": version(), "X-Restli-Protocol-Version": "2.0.0"} if url.startswith(API) else {}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if form is not None:
        data, headers["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    elif body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    elif raw is not None:
        data, headers["Content-Type"] = raw, content_type or "application/octet-stream"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=timeout) as response:
        content = response.read()
        return response.headers, (json.loads(content) if content else {})


def begin(api):
    require_private(api)
    redirect = settings()
    state, browser = secrets.token_urlsafe(40), secrets.token_urlsafe(40)
    with closing(api.connect()) as db, db:
        api.run(db, "DELETE FROM linkedin_states WHERE expires<?", (int(time.time()),))
        api.run(db, "INSERT INTO linkedin_states (state, browser, expires) VALUES (?, ?, ?)",
                (state, hashlib.sha256(browser.encode()).hexdigest(), int(time.time()) + 600))
    params = {"response_type": "code", "client_id": env("LINKEDIN_CLIENT_ID"), "redirect_uri": redirect, "state": state, "scope": SCOPES}
    return AUTHORIZE + "?" + urllib.parse.urlencode(params), browser


def page_name(token):
    """The Page's name, read with the new token; also proves the signed-in person administers that Page."""
    org = organization()
    _, acls = call("GET", API + "organizationAcls?q=roleAssignee&role=ADMINISTRATOR&state=APPROVED", token)
    pages = {str(e.get("organization") or e.get("organizationTarget") or "") for e in acls.get("elements", [])}
    if org not in pages:
        raise ValueError("The LinkedIn account that allowed access is not an admin of the Voxel1 BIM page. Sign in to LinkedIn as a page admin and connect again.")
    _, info = call("GET", API + "organizations/" + org.rsplit(":", 1)[1], token)
    return str(info.get("localizedName") or "LinkedIn page")[:200]


def keep(tokens):
    now = time.time()
    tokens["expires_at"] = now + int(tokens.get("expires_in", 0) or 0)
    if tokens.get("refresh_token"):
        tokens["refresh_expires_at"] = now + int(tokens.get("refresh_token_expires_in", 0) or 0)
    return {k: tokens[k] for k in ("access_token", "expires_at", "refresh_token", "refresh_expires_at", "scope") if k in tokens}


def callback(api, query, browser):
    require_private(api)
    redirect = settings()
    state, code = query.get("state", [""])[0], query.get("code", [""])[0]
    with closing(api.connect()) as db, db:
        row = api.run(db, "SELECT * FROM linkedin_states WHERE state=?", (state,)).fetchone()
        api.run(db, "DELETE FROM linkedin_states WHERE state=?", (state,))
    if not row or row["expires"] < time.time() or not browser or not secrets.compare_digest(row["browser"], hashlib.sha256(browser.encode()).hexdigest()):
        raise ValueError("LinkedIn sign-in expired or the browser changed. Start Connect LinkedIn again.")
    if not code or "error" in query:
        raise ValueError("LinkedIn sign-in was cancelled or access was not allowed.")
    try:
        _, tokens = call("POST", TOKEN, form={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                                                "client_id": env("LINKEDIN_CLIENT_ID"), "client_secret": env("LINKEDIN_CLIENT_SECRET")})
        if not tokens.get("access_token"):
            raise ValueError("LinkedIn did not give access. Connect again.")
        page = page_name(tokens["access_token"])
    except urllib.error.HTTPError as exc:
        raise ValueError(safe_error(exc)) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("LinkedIn could not be reached. Try Connect LinkedIn again.") from None
    encrypted = cipher().encrypt(json.dumps(keep(tokens)).encode()).decode()
    with LOCK, closing(api.connect()) as db, db:
        api.run(db, "DELETE FROM linkedin_account WHERE id=1")
        api.run(db, "INSERT INTO linkedin_account (id, page, tokens, connected_at) VALUES (1, ?, ?, ?)", (page, encrypted, growth.stamp()))
        growth.event(db, api.run, "global", None, None, "linkedin_connected", {"page": page})
    return page


def disconnect(api):
    with LOCK, closing(api.connect()) as db, db:
        api.run(db, "DELETE FROM linkedin_account WHERE id=1")
        growth.event(db, api.run, "global", None, None, "linkedin_disconnected", {})


def access_token(api):
    """A working access token, renewed with the refresh token when LinkedIn gave one."""
    settings()
    with LOCK:
        with closing(api.connect()) as db:
            account = stored(db, api.run)
        if not account:
            raise ValueError("LinkedIn is not connected: a page admin clicks Connect LinkedIn in Agent settings.")
        if account.get("broken"):
            raise ValueError("The saved LinkedIn connection cannot be read (the key changed). Connect LinkedIn again.")
        if account.get("expires_at", 0) > time.time() + 300:
            return account["access_token"]
        if not account.get("refresh_token") or account.get("refresh_expires_at", 0) < time.time():
            raise ValueError("The LinkedIn connection has run out. A page admin clicks Connect LinkedIn in Agent settings.")
        try:
            _, fresh = call("POST", TOKEN, form={"grant_type": "refresh_token", "refresh_token": account["refresh_token"],
                                                   "client_id": env("LINKEDIN_CLIENT_ID"), "client_secret": env("LINKEDIN_CLIENT_SECRET")})
        except urllib.error.HTTPError as exc:
            raise ValueError(safe_error(exc) + ". Connect LinkedIn again.") from None
        if not fresh.get("access_token"):
            raise ValueError("LinkedIn did not renew the connection. Connect LinkedIn again.")
        fresh.setdefault("refresh_token", account["refresh_token"])
        if "refresh_token_expires_in" not in fresh:
            fresh["refresh_token_expires_in"] = max(0, int(account.get("refresh_expires_at", 0) - time.time()))
        tokens = keep(fresh)
        with closing(api.connect()) as db, db:
            api.run(db, "UPDATE linkedin_account SET tokens=? WHERE id=1", (cipher().encrypt(json.dumps(tokens).encode()).decode(),))
        return tokens["access_token"]


def check(api):
    """The Check button: reads the connected Page's name. Posts nothing."""
    return {"page": page_name(access_token(api))}


# LinkedIn's post text ("little text") treats these characters as markup, so they are escaped; #words become hashtags.
RESERVED = re.compile(r"([\\|{}@\[\]()<>*_~#])")


def commentary(text):
    out = []
    for part in re.split(r"(#\w+)", text):
        if re.fullmatch(r"#\w+", part):
            out.append("{hashtag|\\#|" + part[1:] + "}")
        else:
            out.append(RESERVED.sub(r"\\\1", part))
    return "".join(out)


def publish(api, db_image, post):
    """Upload the image for the Page, then post it with the caption. Returns the result to record."""
    token, org = access_token(api), organization()
    data, mime = db_image
    try:
        _, upload = call("POST", API + "images?action=initializeUpload", token, body={"initializeUploadRequest": {"owner": org}})
        value = upload.get("value") or {}
        if not value.get("uploadUrl") or not str(value.get("image", "")).startswith("urn:li:image:"):
            raise ValueError("LinkedIn did not give an image upload address.")
        call("PUT", value["uploadUrl"], token, raw=data, content_type=mime, timeout=120)
        headers, _ = call("POST", API + "posts", token, body={
            "author": org, "commentary": commentary(post["plan"]["linkedin"]["caption"]), "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "content": {"media": {"id": value["image"], "altText": post["title"][:120]}},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False})
    except urllib.error.HTTPError as exc:
        raise ValueError(safe_error(exc)) from None
    urn = str(headers.get("x-restli-id") or headers.get("X-RestLi-Id") or "")
    if not re.fullmatch(r"urn:li:(share|ugcPost):\d+", urn):
        raise ValueError("LinkedIn did not return the post ID")
    return {"state": "sent", "id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/", "at": growth.stamp()}


def stats(api, urn):
    """Impressions, unique views, clicks, likes, comments and shares of one Page post."""
    if not re.fullmatch(r"urn:li:(share|ugcPost):\d+", urn):
        raise ValueError("Unknown LinkedIn post ID")
    kind = "shares" if ":share:" in urn else "ugcPosts"
    url = (API + "organizationalEntityShareStatistics?q=organizationalEntity&organizationalEntity="
           + urllib.parse.quote(organization(), safe="") + f"&{kind}=List(" + urllib.parse.quote(urn, safe="") + ")")
    try:
        _, data = call("GET", url, access_token(api), timeout=20)
    except urllib.error.HTTPError as exc:
        raise ValueError(safe_error(exc)) from None
    rows = data.get("elements") or []
    s = (rows[0].get("totalShareStatistics") if rows else None) or {}
    return {"views": s.get("impressionCount"), "reached": s.get("uniqueImpressionsCount"), "clicks": s.get("clickCount"),
            "likes": s.get("likeCount"), "comments": s.get("commentCount"), "shares": s.get("shareCount")}

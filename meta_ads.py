"""Run an approved post as a Meta ad: Learn more button to the registration page, in Instagram and Facebook feed, Reels and stories.

Spending is off by default. An ad is always created PAUSED, which spends nothing. It only starts when the post's time
comes, Auto-publish is on for the offering, and META_ADS_LIVE=1 is set on the server. Each ad has a lifetime budget, so
Meta cannot spend past it, capped by META_ADS_MAX_BUDGET. An ad with few link clicks after two days is stopped.

Configuration (server environment, never sent to the browser):
  META_AD_ACCOUNT_ID (digits, without act_), META_ADS_TOKEN (needs ads_management and ads_read),
  FACEBOOK_PAGE_ID, INSTAGRAM_ACCOUNT_ID; optional META_ADS_LIVE, META_ADS_MAX_BUDGET, META_ADS_MIN_CLICKS,
  META_ADS_EXCLUDE (countries left out of worldwide, default TW SG TH), META_ADS_ADVERTISER (the name shown in Europe as who promotes and pays; default Voxel1 Solutions Pvt. Ltd.).
"""
import base64
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone

import growth
import social_publish

HEADLINE = "Contact us to know more"  # sir, 16 Nov 2026
DEFAULTS = {"on": False, "budget": 1500, "days": 5, "countries": "worldwide"}
BUSY_MINUTES = 20  # longer than any run can last, so a run that was cut off can be tried again
REVIEW_DAYS = 2  # how long an ad runs before its clicks are judged
READ_EVERY = timedelta(hours=1)


def env(name):
    return os.environ.get(name, "").strip()


def number(name, default):
    return int(env(name)) if env(name).isdigit() else default


def config():
    account, instagram = env("META_AD_ACCOUNT_ID").removeprefix("act_"), env("INSTAGRAM_ACCOUNT_ID")
    fb = social_publish.config()
    return {"account": account if account.isdigit() else "", "token": env("META_ADS_TOKEN"), "page": fb["page"],
            "instagram": instagram if instagram.isdigit() else "", "version": fb["version"]}


def status():
    """Readiness for the UI. Never includes the token or account IDs."""
    c = config()
    return {"configured": all(c[k] for k in ("account", "token", "page", "instagram")), "live": live(), "max_budget": number("META_ADS_MAX_BUDGET", 5000)}


def live():
    return env("META_ADS_LIVE") == "1"


def settings(stored):
    given = json.loads(stored) if isinstance(stored, str) else (stored or {})
    return {**DEFAULTS, **given}


def clean(given):
    """The ad settings to store from the editor; whether they are usable is checked by issues()."""
    given = given if isinstance(given, dict) else {}

    def whole(key):
        try:
            return int(given.get(key, DEFAULTS[key]))
        except (TypeError, ValueError):
            return 0
    return {"on": given.get("on") is True, "budget": whole("budget"), "days": whole("days"),
            "countries": str(given.get("countries", DEFAULTS["countries"]))[:500]}


def country_list(text):
    """ISO country codes, or None for worldwide."""
    words = [w.strip().upper() for w in re.split(r"[,\s]+", text) if w.strip()]
    return None if words == ["WORLDWIDE"] else words


def feed_slot(images):
    return next((s for s in ("portrait", "square") if s in images), "")


def issues(post, images):
    """Everything that would stop this post from running as an ad; empty when it is ready."""
    ad, found = settings(post["ad"]), []
    limit = number("META_ADS_MAX_BUDGET", 5000)
    if not status()["configured"]:
        found.append("Meta ads are not connected on the server: add META_AD_ACCOUNT_ID, META_ADS_TOKEN and INSTAGRAM_ACCOUNT_ID.")
    if not post["link"].startswith("https://"):
        found.append("Ads need the registration link, starting with https://, for the Learn more button.")
    if not 100 <= ad["budget"] <= limit:
        found.append(f"Set the ad budget between Rs. 100 and Rs. {limit}.")
    if not 1 <= ad["days"] <= 30:
        found.append("Run the ad for 1 to 30 days.")
    codes = country_list(ad["countries"])
    if codes is not None and (not codes or not all(re.fullmatch(r"[A-Z]{2}", c) for c in codes)):
        found.append("Countries must be two-letter codes such as IN, AE, SG, or the word worldwide.")
    if not feed_slot(images):
        found.append("Ads need the Portrait or Square image for the feed.")
    if not (post["plan"]["facebook"].get("caption") or post["plan"]["instagram"].get("caption") or "").strip():
        found.append("Ads need a Facebook or Instagram caption for their text.")
    return found


def call(method, path, fields=None):
    c = config()
    url = f"https://graph.facebook.com/{c['version']}/{path}"
    headers = {"Authorization": "Bearer " + c["token"]}
    body = None
    if method == "POST":
        body = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in (fields or {}).items()}).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif fields:
        url += "?" + urllib.parse.urlencode(fields)
    with urllib.request.urlopen(urllib.request.Request(url, data=body, method=method, headers=headers), timeout=60) as response:
        return json.load(response)


def safe(exc):
    """A UI-safe reason, using Meta's own explanation where it gives one."""
    if not isinstance(exc, urllib.error.HTTPError):
        return "No answer from Meta. Nothing is running; try again."
    try:
        error = json.loads(exc.read().decode("utf-8", "replace")).get("error", {})
        message = str(error.get("error_user_msg") or error.get("message") or "")[:300]
    except (ValueError, AttributeError):
        message = ""
    token = config()["token"]
    return f"Meta returned HTTP {exc.code}" + (": " + message.replace(token, "[token]") if message and token else (": " + message if message else ""))


def utc(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


def window(post, ad, now):
    """When the ad runs: from the post's time, or just after now if that has passed."""
    scheduled = datetime.fromisoformat(post["scheduled_at"]) if post["scheduled_at"] else now
    start = max(scheduled, now + timedelta(minutes=10))
    return start, start + timedelta(days=ad["days"])


def targeting(ad, story):
    codes = country_list(ad["countries"])
    # Some places only take ads from advertisers verified there (Taiwan, Singapore, Thailand), so "worldwide" leaves them out.
    skip = country_list(env("META_ADS_EXCLUDE") or "TW SG TH") or []
    places = {"geo_locations": {"country_groups": ["worldwide"]}, "excluded_geo_locations": {"countries": skip}} if codes is None else         {"geo_locations": {"countries": [c for c in codes if c not in skip]}}
    return {**places,
            "publisher_platforms": ["facebook", "instagram"],
            "facebook_positions": ["feed", "facebook_reels", "story"] if story else ["feed", "facebook_reels"],
            "instagram_positions": ["stream", "reels", "story"] if story else ["stream", "reels"]}


def creative_spec(post, hashes):
    """One ad with the feed image in feeds and, when there is one, the tall image in stories, all with a Learn more button and the headline sir chose. Reels show the feed image."""
    c = config()
    text = post["plan"]["facebook"].get("caption") or post["plan"]["instagram"].get("caption")
    identity = {"page_id": c["page"], "instagram_user_id": c["instagram"]}
    if "story" not in hashes:
        return {"object_story_spec": {**identity, "link_data": {"image_hash": hashes["feed"], "link": post["link"], "message": text, "name": HEADLINE,
                                                                "call_to_action": {"type": "LEARN_MORE", "value": {"link": post["link"]}}}}}
    both = {"publisher_platforms": ["facebook", "instagram"]}
    return {"object_story_spec": identity,
            "asset_feed_spec": {"images": [{"hash": hashes[n], "adlabels": [{"name": n}]} for n in ("feed", "story")],
                                "bodies": [{"text": text}], "titles": [{"text": HEADLINE}], "link_urls": [{"website_url": post["link"]}],
                                "call_to_action_types": ["LEARN_MORE"], "ad_formats": ["SINGLE_IMAGE"],
                                "asset_customization_rules": [
                                    {"customization_spec": {**both, "facebook_positions": ["feed", "facebook_reels"], "instagram_positions": ["stream", "reels"]}, "image_label": {"name": "feed"}},
                                    {"customization_spec": {**both, "facebook_positions": ["story"], "instagram_positions": ["story"]}, "image_label": {"name": "story"}}]}}


def advertiser(account):
    """The name Europe's law (DSA) shows as who the ad promotes and who pays: META_ADS_ADVERTISER, else the name
    Meta itself suggests for this ad account (it can refuse a name it does not recognise), else the company name."""
    if env("META_ADS_ADVERTISER"):
        return env("META_ADS_ADVERTISER")
    try:
        for row in call("GET", f"{account}/dsa_recommendations").get("data", []):
            for name in row.get("recommendations") or []:
                if str(name).strip():
                    return str(name).strip()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, AttributeError):
        pass
    return "Voxel1 Solutions Pvt. Ltd."


def build(post, pictures, result, keep):
    """Make the paused ad step by step, keeping each ID, so a retry carries on instead of making a second one."""
    account = "act_" + config()["account"]
    ad, now = settings(post["ad"]), datetime.now(timezone.utc)
    name = f"Growth Engine: {post['title']}"[:200]
    start, end = window(post, ad, now)
    hashes = result.setdefault("images", {})
    for label, data in pictures.items():
        if label not in hashes:
            made = call("POST", f"{account}/adimages", {"bytes": base64.b64encode(data).decode("ascii")})
            hashes[label] = next(iter(made["images"].values()))["hash"]
            keep(result)
    steps = (("campaign", "campaigns", lambda: {"name": name, "objective": "OUTCOME_TRAFFIC", "status": "PAUSED", "special_ad_categories": [], "is_adset_budget_sharing_enabled": False}),
             ("adset", "adsets", lambda: {"name": name, "campaign_id": result["campaign"], "status": "PAUSED", "lifetime_budget": ad["budget"] * 100,
                                          "start_time": utc(start), "end_time": utc(end), "billing_event": "IMPRESSIONS", "optimization_goal": "LINK_CLICKS",  # Meta refuses pay-per-click on new ad accounts
                                          # EU law (DSA) needs who the ad promotes and who pays, since worldwide includes Europe.
                                          "dsa_beneficiary": advertiser(account), "dsa_payor": advertiser(account),
                                          "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "targeting": targeting(ad, "story" in hashes)}),
             ("creative", "adcreatives", lambda: {"name": name, **creative_spec(post, hashes)}),
             ("ad", "ads", lambda: {"name": name, "adset_id": result["adset"], "creative": {"creative_id": result["creative"]}, "status": "PAUSED"}))
    for key, edge, fields in steps:
        if key not in result:
            result["step"] = key  # so a refusal says which step Meta stopped at
            result[key] = call("POST", f"{account}/{edge}", fields())["id"]
            keep(result)
    result["preview"] = call("GET", result["ad"], {"fields": "preview_shareable_link"}).get("preview_shareable_link", "")
    return result


def store(api, post_id, result):
    with closing(api.connect()) as db, db:
        api.run(db, "UPDATE own_posts SET ad_result=? WHERE id=?", (json.dumps(result), post_id))


def create_paused(api, post_id):
    """Create the post's ad, paused: spends nothing. A failed attempt carries on from where it stopped."""
    import own_posts
    with closing(api.connect()) as db, db:
        post = own_posts.get(db, api.run, post_id)
        images = {r["slot"] for r in api.run(db, "SELECT slot FROM own_post_images WHERE post_id=?", (post_id,))}
        if not settings(post["ad"])["on"]:
            raise ValueError("Turn on Run as ad for this post first.")
        found = issues(post, images)
        if found:
            raise ValueError(" ".join(found))
        result = json.loads(post["ad_result"])
        now = datetime.now(timezone.utc)
        busy = result.get("state") == "creating" and datetime.fromisoformat(result["at"]) > now - timedelta(minutes=BUSY_MINUTES)
        if busy or result.get("state") in ("paused", "active", "finished", "stopped"):
            raise ValueError("This post already has an ad.")
        claimed = {**result, "state": "creating", "at": now.isoformat(timespec="seconds")}
        claimed.pop("error", None)
        # Claim first, so a second click or worker never makes a second ad.
        if api.run(db, "UPDATE own_posts SET ad_result=? WHERE id=? AND ad_result=?", (json.dumps(claimed), post_id, post["ad_result"])).rowcount != 1:
            raise ValueError("This post already has an ad.")
        pictures = {"feed": own_posts.image(db, api.run, post_id, feed_slot(images))[0]}
        if "story" in images:
            pictures["story"] = own_posts.image(db, api.run, post_id, "story")[0]
    try:
        made = build(post, pictures, claimed, lambda r: store(api, post_id, r))
        result = {**made, "state": "paused", "at": growth.stamp()}
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, StopIteration, ValueError) as exc:
        step = f" (at the {claimed['step']} step)" if claimed.get("step") else ""
        result = {**claimed, "state": "failed", "error": safe(exc) + step, "at": growth.stamp()}
    store(api, post_id, result)
    with closing(api.connect()) as db, db:
        growth.event(db, api.run, post["service"], None, None, f"own_post_ad_{result['state']}", {"id": post_id, "title": post["title"]})
        return own_posts.get(db, api.run, post_id)


def activate(api, post):
    """Start a paused ad; only with META_ADS_LIVE=1. The campaign goes last, so nothing runs if an earlier step fails."""
    if not live():
        raise ValueError("Ads are not switched on for spending.")
    result, ad, now = json.loads(post["ad_result"]), settings(post["ad"]), datetime.now(timezone.utc)
    start, end = window(post, ad, now)
    try:
        call("POST", result["ad"], {"status": "ACTIVE"})
        call("POST", result["adset"], {"status": "ACTIVE", "start_time": utc(start), "end_time": utc(end)})
        call("POST", result["campaign"], {"status": "ACTIVE"})
        result.update(state="active", started_at=start.isoformat(timespec="seconds"), ends_at=end.isoformat(timespec="seconds"), at=growth.stamp())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        # Pausing the campaign keeps it safe if Meta took some of the steps; the person decides what to do next.
        result.update(state="stopped", error=safe(exc), at=growth.stamp())
        try:
            call("POST", result["campaign"], {"status": "PAUSED"})
        except (urllib.error.URLError, TimeoutError, OSError):
            result["error"] += " Could not confirm it is paused: check Ads Manager."
    store(api, post["id"], result)


def stop(api, post_id, reason="Stopped by you."):
    """Pause the campaign. Stopping always works, whatever the spending switch says."""
    import own_posts
    with closing(api.connect()) as db:
        post = own_posts.get(db, api.run, post_id)
    result = json.loads(post["ad_result"])
    if result.get("state") not in ("active", "paused"):
        raise ValueError("This post has no ad to stop.")
    try:
        call("POST", result["campaign"], {"status": "PAUSED"})
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(safe(exc) + " Stop it in Ads Manager if it is running.") from None
    store(api, post_id, {**result, "state": "stopped", "reason": reason, "at": growth.stamp()})
    with closing(api.connect()) as db:
        return own_posts.get(db, api.run, post_id)


# Meta's names for what people did on the ad (across Facebook and Instagram, feed and stories).
ACTIONS = {"likes": "post_reaction", "comments": "comment", "shares": "post", "saves": "onsite_conversion.post_save"}


def read_numbers(result):
    rows = call("GET", f"{result['ad']}/insights", {"fields": "impressions,reach,inline_link_clicks,spend,actions", "date_preset": "maximum"}).get("data", [])
    row = rows[0] if rows else {}
    done = {a.get("action_type"): a.get("value", 0) for a in row.get("actions") or [] if isinstance(a, dict)}
    return {"views": int(row.get("impressions", 0)), "reached": int(row.get("reach", 0)), "clicks": int(row.get("inline_link_clicks", 0)),
            **{key: int(float(done.get(kind, 0))) for key, kind in ACTIONS.items()},
            "spent": float(row.get("spend", 0)), "checked": growth.stamp()}


def watch(api, post):
    """Read a running ad's numbers hourly, stop it if clicks are low after two days, and close it when it ends."""
    result, now = json.loads(post["ad_result"]), datetime.now(timezone.utc)
    checked = (result.get("numbers") or {}).get("checked")
    if checked and now - datetime.fromisoformat(checked) < READ_EVERY:
        return
    try:
        result["numbers"] = read_numbers(result)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        logging.warning("Reading ad results failed: %s", type(exc).__name__)
        return
    store(api, post["id"], result)
    started, minimum = datetime.fromisoformat(result["started_at"]), number("META_ADS_MIN_CLICKS", 10)
    if now >= datetime.fromisoformat(result["ends_at"]):
        store(api, post["id"], {**result, "state": "finished", "at": growth.stamp()})
    elif now - started >= timedelta(days=REVIEW_DAYS) and result["numbers"]["clicks"] < minimum:
        stop(api, post["id"], f"Stopped automatically: fewer than {minimum} clicks after {REVIEW_DAYS} days.")


def due(api, released):
    """Worker: make the ad for each post whose time has come, start it if spending is on, and watch running ads."""
    import own_posts
    now = datetime.now(timezone.utc)
    with closing(api.connect()) as db:
        posts = [own_posts.get(db, api.run, r["id"]) for r in api.run(db, "SELECT id FROM own_posts WHERE state IN ('approved','done') AND scheduled_at<>''")]
        try:  # "Ad posts" switched off in Agent settings: no ad is made or started (a running one can still be stopped)
            import ad_plan
            allowed = ad_plan.enabled(db, api.run)
        except Exception:
            allowed = True
    for post in posts:
        if not settings(post["ad"])["on"] or post["service"] not in released or datetime.fromisoformat(post["scheduled_at"]) > now:
            continue
        state = json.loads(post["ad_result"]).get("state", "")
        if not allowed and state in ("", "paused"):
            continue
        try:
            if state == "":
                post = create_paused(api, post["id"])
                state = json.loads(post["ad_result"]).get("state", "")
            if state == "paused" and live():
                activate(api, post)
            elif state == "active":
                watch(api, post)
        except (ValueError, RuntimeError) as exc:
            logging.warning("Ad step for post %s failed: %s", post["id"], str(exc)[:200])

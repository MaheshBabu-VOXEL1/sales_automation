import os
import sqlite3
import unittest
from unittest import mock

import playbook

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


def run(db, statement, values=()):
    return db.execute(statement, values)


class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        run(self.db, "CREATE TABLE leads (company TEXT, status TEXT, review_decision TEXT, discovered_at TEXT)")
        run(self.db, "CREATE TABLE outlook_queue (recipient TEXT, subject TEXT, service TEXT, state TEXT, attempted_at TEXT, created_at TEXT)")
        run(self.db, "CREATE TABLE own_posts (title TEXT, state TEXT, updated_at TEXT)")
        playbook.init(self.db, run, "INTEGER")

    def test_seeds_plays_once_and_marks_accounts_found_in_leads(self):
        playbook.init(self.db, run, "INTEGER")
        self.assertEqual([p["accounts"] for p in playbook.plays(self.db, run) if p["accounts"]], [])  # named accounts start empty (sir, 28 Nov)
        playbook.account_action(self.db, run, "R1", {"add": "PSP Projects", "city": "Ahmedabad"})
        playbook.account_action(self.db, run, "R1", {"add": "Sobha", "city": "Bengaluru"})
        run(self.db, "INSERT INTO leads VALUES ('PSP Projects', 'new', 'active', '2026-11-27T05:00:00')")
        plays = playbook.plays(self.db, run)
        self.assertEqual(len(plays), len(playbook.SEED))
        r1 = next(p for p in plays if p["code"] == "R1")
        self.assertEqual(next(a for a in r1["accounts"] if a["name"] == "PSP Projects")["stage"], "In Leads")
        self.assertEqual(next(a for a in r1["accounts"] if a["name"] == "Sobha")["stage"], "Not found yet")

    def test_feed_mixes_sent_posts_leads_and_notes_newest_first(self):
        run(self.db, "INSERT INTO outlook_queue VALUES ('a@x.com', 'Hello', 'rebar', 'accepted', '2026-11-27T08:00:00', '2026-11-27T07:00:00')")
        run(self.db, "INSERT INTO outlook_queue VALUES ('b@x.com', 'Queued', 'rebar', 'queued', '', '2026-11-27T09:00:00')")
        run(self.db, "INSERT INTO own_posts VALUES ('Rebar post', 'done', '2026-11-26T10:00:00')")
        run(self.db, "INSERT INTO playbook_notes (kind, text, play, created_at) VALUES ('heard', 'Gaurs detailer is slow', 'R1', '2026-11-27T09:30:00')")
        feed = playbook.feed(self.db, run)
        whats = [f["what"] for f in feed]
        self.assertNotIn("Email sent: Queued", whats)
        self.assertLess(whats.index("Gaurs detailer is slow"), whats.index("Email sent: Hello"))
        self.assertIn("Posted: Rebar post", whats)
        self.assertEqual(feed[0]["detail"], "Heard · not confirmed · R1")

    def test_chat_without_key_saves_message_and_says_so(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            out = playbook.chat(self.db, run, {"text": "Pause R2"}, {"emails": 0, "posts": 0})
        self.assertEqual([m["role"] for m in out["messages"]], ["you", "agent"])
        self.assertIn("GEMINI_API_KEY", out["messages"][-1]["text"])
        self.assertEqual(next(p for p in out["plays"] if p["code"] == "R2")["status"], "live")

    def test_chat_applies_only_allowed_actions(self):
        answer = {"reply": "Paused R2 and noted it.", "actions": [
            {"type": "pause_play", "play": "R2"},
            {"type": "note", "kind": "heard", "text": "Al Fanar is unhappy", "play": "R1"},
            {"type": "add_account", "play": "R2", "company": "Afcons", "city": "Mumbai"},
            {"type": "pause_play", "play": "ZZ"},
            {"type": "send_email", "to": "x@y.com"},
        ]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "Pause R2, heard Al Fanar is unhappy, add Afcons"}, {"emails": 1, "posts": 0}, ask=lambda prompt: answer)
        r2 = next(p for p in out["plays"] if p["code"] == "R2")
        self.assertEqual(r2["status"], "paused")
        self.assertIn("Afcons", [a["name"] for a in r2["accounts"]])
        self.assertEqual(out["feed"][0]["what"], "Al Fanar is unhappy")
        self.assertTrue(out["messages"][-1]["text"].startswith("Paused R2 and noted it. (Not done: pause play: no play called 'ZZ'"))

    def test_ad_screenshots_become_named_accounts_with_their_project(self):
        # Sir, 30 Nov: Instagram ads of new launches become named accounts; the project is the first email's opening line.
        import base64
        shots = [{"name": f"ad{k}.jpg", "type": "image/jpeg", "data": base64.b64encode(b"jpg").decode()} for k in range(10)]
        answer = {"reply": "Added two launches.", "actions": [
            {"type": "add_named_account", "company": "Aparna Constructions", "city": "Hyderabad", "project": "Aparna Zenon", "seen_in": "an Instagram ad"},
            {"type": "add_named_account", "company": "My Home Group", "city": "Hyderabad", "project": "My Home Akrida"}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "add these", "files": shots}, {}, ask=lambda p, files=(): answer)
        named = {a["name"]: a for a in playbook.named_accounts(self.db, run)}
        self.assertEqual(named["Aparna Constructions"]["source"], "ad")
        self.assertTrue(named["Aparna Constructions"]["note"].startswith("Launch: Aparna Zenon, Hyderabad (seen in an Instagram ad, "))
        self.assertIn("added Aparna Constructions to named accounts with Aparna Zenon", out["messages"][-1]["text"])
        playbook.add_named_account(self.db, run, {"add": "Aparna Constructions", "note": "Launch: Aparna Sarovar Zenith"})  # a second project
        self.assertIn("Sarovar Zenith", playbook.account_note(self.db, run, "aparna constructions"))
        self.assertIn("Aparna Zenon", playbook.account_note(self.db, run, "Aparna Constructions"))
        self.assertEqual(playbook.account_note(self.db, run, "Someone Else"), "")
        import ai_draft
        facts = ai_draft.lead_facts({"company": "Aparna Constructions", "contact_name": "Anil S", "recent_news": "Launch: Aparna Zenon"}, "bim", "", [])
        self.assertEqual(facts["recent_news"], "Launch: Aparna Zenon")

    def test_screenshots_of_emails_posts_and_ideas_each_go_where_they_belong(self):
        # Sir, 30 Nov: "I should be able to share screenshots for emails, for posts, for ideas also."
        import base64
        shot = lambda n: {"name": n, "type": "image/jpeg", "data": base64.b64encode(b"jpg").decode()}
        answer = {"reply": "Done for all three.", "actions": [
            {"type": "set_email_model", "subject": "Cutting steel waste on your towers", "body": "Dear Name,\n\nShort text.\n\nKind regards,"},
            {"type": "note", "kind": "idea", "text": "Carousel: before/after bar bending schedule, hook '3% steel saved'"},
            {"type": "note", "kind": "said", "text": "Mention VITALS only after the first reply"}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "use these", "files": [shot("email.jpg"), shot("post.jpg"), shot("idea.jpg")]}, {}, ask=lambda p, files=(): answer)
        self.assertEqual(playbook.email_model(self.db, run)["subject"], "Cutting steel waste on your towers")
        self.assertIn("new first emails now follow 'Cutting steel waste on your towers'", out["messages"][-1]["text"])
        self.assertEqual([i["text"][:8] for i in out["ideas"]], ["Carousel"])
        self.assertIn("Post idea", [f["detail"] for f in out["feed"]])
        gone = playbook.remove_note(self.db, run, out["ideas"][0]["id"])
        self.assertEqual(gone["ideas"], [])
        self.assertTrue(playbook.set_email_model(self.db, run, "", "text").startswith("could not"))

    def test_chat_rejects_empty_or_long_messages(self):
        for text in ("", "   ", "x" * 1001, None):
            with self.assertRaises(ValueError):
                playbook.chat(self.db, run, {"text": text}, {})

    def test_chat_takes_screenshots_and_files(self):
        import base64
        png = base64.b64encode(b"PNG fake screenshot").decode()
        seen = {}
        def ask(prompt, files=()):
            seen["files"], seen["prompt"] = files, prompt
            return {"reply": "The screenshot shows R2 has no replies.", "actions": []}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "", "files": [{"name": "inbox.png", "type": "image/png", "data": png}]}, {}, ask=ask)
        self.assertEqual([(f["name"], f["type"]) for f in seen["files"]], [("inbox.png", "image/png")])  # the file goes to Gemini
        self.assertIn("inbox.png", seen["prompt"])
        self.assertIn("[Attached: inbox.png]", out["messages"][-2]["text"])  # the chat shows what was attached, not the file
        for bad in ([{"name": "x.exe", "type": "application/x-msdownload", "data": png}], [{"name": "a.png", "type": "image/png", "data": "not base64!"}],
                    [{"name": f"{k}.png", "type": "image/png", "data": png} for k in range(11)]):
            with self.assertRaises(ValueError):
                playbook.chat(self.db, run, {"text": "look", "files": bad}, {})

    def test_the_agent_knows_the_app_and_opens_screens(self):
        seen = {}
        def ask(prompt):
            seen["prompt"] = prompt
            return {"reply": "R2's results are on its Results tab.", "actions": [{"type": "open", "screen": "play", "play": "R2", "tab": "results"},
                                                                               {"type": "open", "screen": "not_a_screen"}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "show me how R2 is doing", "where": {"screen": "overview", "evil": "x"}, "counts": {"leads_review": 0, "posts": 6, "bad": "x"}}, {}, ask=ask)
        self.assertEqual(out["open"], {"screen": "play", "play": "R2", "tab": "results", "lead": ""})  # the app goes there
        self.assertIn("named_accounts", seen["prompt"])  # every screen it can open
        self.assertIn("Three emails, then stop", seen["prompt"])  # how the app works
        self.assertIn('"where": {"screen": "overview"}', seen["prompt"])  # and where the owner is
        self.assertIn('"on_screen_now": {"leads_review": 0, "posts": 6}', seen["prompt"])  # and what each screen holds now
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "hello"}, {}, ask=lambda p: {"reply": "Hi", "actions": [{"type": "open", "screen": "nowhere"}]})
        self.assertNotIn("open", out)  # an unknown screen is ignored

    def test_the_agent_finds_a_play_by_name_and_says_when_nothing_changed(self):
        name = next(p["name"] for p in playbook.plays(self.db, run) if p["code"] == "R2")
        answers = iter([
            {"reply": "I've renamed it.", "actions": [{"type": "edit_play", "play": name, "name": "Rebar Studio - Precast"}]},
            {"reply": "I've renamed it.", "actions": [{"type": "edit_play", "play": "Nothing like this", "name": "X"}]},
            {"reply": "I have updated the name of the play.", "actions": []},
        ])
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "rename it"}, {}, ask=lambda p: next(answers))
            self.assertEqual(next(p["name"] for p in out["plays"] if p["code"] == "R2"), "Rebar Studio - Precast")  # found by its name
            out = playbook.chat(self.db, run, {"text": "rename it"}, {}, ask=lambda p: next(answers))
            self.assertTrue(out["messages"][-1]["text"].startswith("That didn't work"))
            out = playbook.chat(self.db, run, {"text": "rename it"}, {}, ask=lambda p: next(answers))
            self.assertIn("Nothing was changed", out["messages"][-1]["text"])

    def test_the_agent_never_says_it_changed_drafts_when_nothing_changed(self):
        # Sir, 30 Nov: "Yes, all 21 draft emails have been updated", and nothing had been.
        for claim in ("Yes, all 21 draft emails have been updated to match that style.", "I trimmed the email draft waiting in your review queue.",
                      "I'll update the remaining draft emails to match that style."):
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
                out = playbook.chat(self.db, run, {"text": "Updated?"}, {}, ask=lambda p, c=claim: {"reply": c, "actions": []})
            self.assertTrue(out["messages"][-1]["text"].startswith("Nothing was changed"), claim)
        for fact in ("One email was sent this week.", "I'll open Emails to approve for you."):
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
                out = playbook.chat(self.db, run, {"text": "status?"}, {}, ask=lambda p, f=fact: {"reply": f, "actions": []})
            self.assertEqual(out["messages"][-1]["text"], fact)

    def test_voice_is_written_out_with_the_apps_words(self):
        import base64
        seen = {}
        def ask(prompt, files=()):
            seen["prompt"], seen["files"] = prompt, files
            return {"text": "add a new play for metro rail"}
        wav = base64.b64encode(b"RIFF fake wav").decode()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.transcribe(self.db, run, {"audio": wav, "type": "audio/wav"}, ask=ask)
        self.assertEqual(out["text"], "add a new play for metro rail")
        self.assertEqual(seen["files"][0]["type"], "audio/wav")
        self.assertIn("new play", seen["prompt"])  # the app's words as hints
        self.assertIn("R2", seen["prompt"])  # and the plays by code
        for bad in ({"audio": wav, "type": "video/mp4"}, {"audio": "%%%", "type": "audio/wav"}, {"audio": "", "type": "audio/wav"}):
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), self.assertRaises(ValueError):
                playbook.transcribe(self.db, run, bad, ask=ask)

    def test_gemini_failure_keeps_the_message(self):
        def broken(prompt):
            raise ValueError("bad json")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.chat(self.db, run, {"text": "How is R1?"}, {}, ask=broken)
        self.assertIn("couldn't reach Gemini", out["messages"][-1]["text"])


class RulesAndNotesTests(PlaybookTests):
    def rule(self, key):
        return next(r for r in playbook.rules(self.db, run) if r["key"] == key)

    def test_rules_seeded_and_a_text_rule_changes_at_once(self):
        self.assertEqual(self.rule("free_poc")["value"], "Free POCs and free tools are allowed; never offer a discount")
        out = playbook.set_rule(self.db, run, {"key": "ad_spend", "value": "Only ads you approve, at most 10,000 a week"})
        self.assertEqual(self.rule("ad_spend")["value"], "Only ads you approve, at most 10,000 a week")
        self.assertEqual(out["feed"][0]["what"], "Rule changed: Ad spend → Only ads you approve, at most 10,000 a week")

    def test_writer_rules_and_only_optional_behaviours_switch(self):
        self.assertIn("One easy question", playbook.writer_rules(self.db, run, "Email writer"))
        self.assertNotIn("Format mix", playbook.writer_rules(self.db, run, "Email writer"))
        self.assertIn("Format mix", playbook.writer_rules(self.db, run, "Post writer"))
        for key in ("one_ask", "send_hours", "workweek", "posts_per_day", "sig_company"):
            with self.assertRaises(ValueError):
                playbook.set_rule(self.db, run, {"key": key, "on": False})
        playbook.set_rule(self.db, run, {"key": "weekly_check", "on": False})
        self.assertFalse(self.rule("weekly_check")["on"])

    def test_fixed_rules_and_bad_values_are_refused(self):
        for payload in ({"key": "nope", "value": "x"}, {"key": "approval", "value": "x"}, {"key": "posts_per_day", "value": "four"},
                        {"key": "send_hours", "value": "nine to five"}, {"key": "workweek", "value": "Sun–Thu: Atlantis"}, {"key": "pauses", "value": "next week"},
                        {"key": "one_ask", "on": "yes"}):
            with self.assertRaises(ValueError):
                playbook.set_rule(self.db, run, payload)
        with self.assertRaises(ValueError):
            playbook.add_note(self.db, run, {"kind": "gossip", "text": "x"})

    def test_numbers_feed_the_limits(self):
        self.assertEqual(playbook.rule_int(self.db, run, "posts_per_day", 4), 4)
        playbook.set_rule(self.db, run, {"key": "posts_per_day", "value": "3"})
        self.assertEqual(playbook.rule_int(self.db, run, "posts_per_day", 4), 3)

    def test_working_days_by_country_hours_and_pauses(self):
        import datetime
        sr = playbook.send_rules(self.db, run)
        riyadh, dubai = "Asia/Riyadh", "Asia/Dubai"
        sunday, friday = datetime.datetime(2026, 11, 29, 10), datetime.datetime(2026, 11, 27, 10)
        self.assertTrue(playbook.can_send_now(sr, riyadh, sunday))
        self.assertFalse(playbook.can_send_now(sr, riyadh, friday))
        self.assertFalse(playbook.can_send_now(sr, dubai, sunday))
        self.assertTrue(playbook.can_send_now(sr, dubai, friday))
        self.assertFalse(playbook.can_send_now(sr, dubai, friday.replace(hour=18)))
        playbook.set_rule(self.db, run, {"key": "pauses", "value": "2026-11-29 to 2026-12-03: Saudi Arabia"})
        sr = playbook.send_rules(self.db, run)
        self.assertFalse(playbook.can_send_now(sr, riyadh, sunday))
        self.assertTrue(playbook.can_send_now(sr, dubai, datetime.datetime(2026, 11, 30, 10)))
        playbook.set_rule(self.db, run, {"key": "send_hours", "value": "10:00–16:00: Saudi Arabia, Qatar\n09:00–17:00: everywhere else"})
        sr = playbook.send_rules(self.db, run)
        monday = datetime.datetime(2026, 11, 30, 9, 30)
        self.assertTrue(playbook.can_send_now(sr, dubai, monday))
        self.assertFalse(playbook.can_send_now(sr, riyadh, datetime.datetime(2026, 12, 6, 9, 30)))  # Sunday 09:30, Riyadh opens at 10
        self.assertTrue(playbook.can_send_now(sr, riyadh, datetime.datetime(2026, 12, 6, 10, 30)))

    def test_note_from_add(self):
        out = playbook.add_note(self.db, run, {"kind": "heard", "text": "Gaurs is opening a second plant", "play": "r1"})
        self.assertEqual(out["feed"][0]["detail"], "Heard · not confirmed · R1")

    def test_steps_only_show_what_runs_and_where(self):
        steps = playbook.snapshot(self.db, run)["steps"]
        where = {st["title"]: st["view"] for ph in steps for st in ph["steps"]}
        self.assertEqual(where["First email with the play's offer"], "emails:email")
        self.assertEqual(where["LinkedIn connection request"], "emails:linkedin")
        self.assertNotIn("Warm up with ads", where)


class RuleLibraryTests(unittest.TestCase):
    def test_every_rule_is_used_by_something(self):
        import rules_library
        keys = set()
        for r in playbook.RULES:
            self.assertNotIn(r["key"], keys); keys.add(r["key"])
            self.assertIn(r["area"], rules_library.AREAS)
            self.assertIn(r["kind"], ("fixed", "text", "number", "toggle", "hours", "workweek", "pauses"))
            self.assertTrue(r["used_by"] and r["why"])
            if r["url"]:
                self.assertTrue(r["url"].startswith("https://"))
            if r["kind"] == "workweek":
                playbook.parse_workweek(r["value"])

    def test_email_word_count_ignores_optout_and_signoff(self):
        import ai_draft
        body = "Hi Ravi,\n\none two three four five.\n\nThe Voxel1 team\nIf you would rather not hear from us, reply and we will not contact you again."
        self.assertEqual(ai_draft.words_before_optout(body), 7)


class SendCountryTests(unittest.TestCase):
    def test_every_daily_search_country_can_be_sent_to_automatically(self):
        import daily_leads
        missing = [c for c in daily_leads.COUNTRIES if c.lower() not in playbook.COUNTRY_TZ]
        self.assertEqual(missing, [])
        self.assertEqual(playbook.COUNTRY_TZ["germany"], "Europe/Berlin")
        self.assertEqual(playbook.parse_workweek("Mon–Fri: Germany")[1], {"Europe/Berlin": {0, 1, 2, 3, 4}})


class MoreTests(unittest.TestCase):
    def test_a_client_company_is_recognised(self):
        playbook.add_client(self.db, run, {"name": "My Home", "service": "vitals", "email": "a@myhome.example"})
        self.assertTrue(playbook.is_client_company(self.db, run, " my home "))
        self.assertFalse(playbook.is_client_company(self.db, run, "Brigade"))

    def test_held_meeting_gets_a_follow_up_due(self):
        ev = playbook.add_event(self.db, run, {"name": "Big 5"})["events"][0]
        playbook.save_event(self.db, run, ev["id"], {"meeting": {"account": "Al Fanar"}})
        out = playbook.save_event(self.db, run, ev["id"], {"meeting_state": [0, "Held"]})
        m = out["events"][0]["meetings"][0]
        self.assertEqual(m[4], "Held")
        self.assertTrue(m[5] and m[6] and m[6] != "overdue")

    def test_client_without_updates_is_flagged_after_the_rule_days(self):
        import datetime
        playbook.add_client(self.db, run, {"name": "Old Client", "service": "bim", "email": "o@client.example"})
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=12)).isoformat()
        run(self.db, "UPDATE pb_clients SET created_at=?", (old,))
        self.assertGreaterEqual(playbook.snapshot(self.db, run)["clients"][0]["overdue_days"], 12)

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        run(self.db, "CREATE TABLE leads (company TEXT, status TEXT, review_decision TEXT, discovered_at TEXT)")
        run(self.db, "CREATE TABLE outlook_queue (recipient TEXT, subject TEXT, service TEXT, state TEXT, attempted_at TEXT, created_at TEXT)")
        run(self.db, "CREATE TABLE own_posts (title TEXT, state TEXT, updated_at TEXT)")
        run(self.db, """CREATE TABLE growth_items (id INTEGER PRIMARY KEY, service TEXT, kind TEXT, lead_id BIGINT, title TEXT, body TEXT, owner TEXT,
            channel TEXT, label TEXT, due TEXT, due_time TEXT, state TEXT, revision INTEGER, created_at TEXT, updated_at TEXT)""")
        playbook.init(self.db, run, "INTEGER")

    def test_event_dates_for_the_calendar(self):
        ev = playbook.add_event(self.db, run, {"name": "Big 5 Qatar", "starts": "2027-05-12", "ends": "2027-05-14"})["events"][0]
        self.assertEqual((ev["starts_on"], ev["ends_on"]), ("2027-05-12", "2027-05-14"))
        one = playbook.add_event(self.db, run, {"name": "Site visit", "starts": "2027-06-03", "ends": "2027-06-01"})["events"][0]
        self.assertEqual((one["starts_on"], one["ends_on"]), ("2027-06-03", "2027-06-03"))  # an end before the start is the same day
        none = playbook.add_event(self.db, run, {"name": "Webinar", "when": "Some time in July"})["events"][0]
        self.assertEqual((none["starts_on"], none["ends_on"]), ("", ""))
        with self.assertRaises(ValueError):
            playbook.add_event(self.db, run, {"name": "Bad", "starts": "next week"})

    def test_event_add_and_update(self):
        out = playbook.add_event(self.db, run, {"name": "Big 5 Construct Qatar", "when": "12-14 May", "where": "Doha"})
        ev = out["events"][0]
        out = playbook.save_event(self.db, run, ev["id"], {"status": "booked", "meeting": {"account": "Al Fanar", "when": "Day 1 11:00"}, "prep": {"what": "Visas"}})
        ev = out["events"][0]
        self.assertEqual(ev["status"], "booked")
        self.assertEqual(ev["meetings"][0][1], "Al Fanar")
        out = playbook.save_event(self.db, run, ev["id"], {"prep_done": 0, "meeting_state": [0, "Confirmed"]})
        self.assertEqual(out["events"][0]["prep"][0][2], "Done")
        self.assertEqual(out["events"][0]["meetings"][0][4], "Confirmed")
        with self.assertRaises(ValueError):
            playbook.save_event(self.db, run, ev["id"], {"status": "flying"})

    def test_client_update_becomes_a_pending_email_to_the_contact(self):
        out = playbook.add_client(self.db, run, {"name": "My Home", "project": "Vyoma", "service": "vitals", "contact": "Srinivas M", "email": "s@myhome.in"})
        cid = out["clients"][0]["id"]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            out = playbook.draft_update(self.db, run, cid, {"stats": [["96%", "of spaces captured"], ["14", "clashes caught"]], "note": "Level 15 is 2 days ahead."})
        item = run(self.db, "SELECT * FROM growth_items WHERE id=?", (out["new_item"],)).fetchone()
        self.assertEqual((item["kind"], item["state"], item["channel"], item["service"]), ("outreach", "pending", "Email", "vitals"))
        self.assertIn("96% of spaces captured", item["body"])
        self.assertEqual(playbook.client_recipient(self.db, run, item["id"])["email"], "s@myhome.in")
        self.assertEqual(out["clients"][0]["last_update"]["state"], "pending")
        with self.assertRaises(ValueError):
            playbook.draft_update(self.db, run, cid, {"stats": []})
        with self.assertRaises(ValueError):
            playbook.add_client(self.db, run, {"name": "X", "service": "nope", "email": "x@x.example"})

    def test_gemini_draft_that_breaks_rules_falls_back_to_template(self):
        cid = playbook.add_client(self.db, run, {"name": "Aparna", "project": "Zenith", "service": "vitals", "email": "pm@aparna.example"})["clients"][0]["id"]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            out = playbook.draft_update(self.db, run, cid, {"stats": [["91%", "captured"]]}, ask=lambda p: {"subject": "Big discount", "body": "Get a discount now"})
        item = run(self.db, "SELECT title FROM growth_items WHERE id=?", (out["new_item"],)).fetchone()
        self.assertEqual(item["title"], "Zenith this week: 91% captured")

    def test_question_check_records_whether_voxel1_is_named(self):
        qid = playbook.add_question(self.db, run, {"text": "Who does precast shop drawings from India?", "play": "r1"})["questions"][0]["id"]
        out = playbook.check_question(self.db, run, qid, ask=lambda p: {"answer": "Try Elematic or Voxel1.", "companies": ["Elematic", "Voxel1"]})
        check = out["questions"][0]["checks"]["Gemini"]
        self.assertEqual(check["named"], 1)
        self.assertEqual(check["named_instead"], "Elematic")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertRaises(ValueError):
                playbook.check_question(self.db, run, qid)

    def test_weekly_tick_checks_one_question_per_run_once_a_week(self):
        import datetime
        playbook.add_question(self.db, run, {"text": "Q1"})
        playbook.add_question(self.db, run, {"text": "Q2"})
        ask = lambda p: {"answer": "Nobody.", "companies": []}
        monday, tuesday = datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday()), None
        self.assertEqual(playbook.weekly_tick(self.db, run, monday, ask=ask), 1)
        self.assertEqual(playbook.weekly_tick(self.db, run, monday, ask=ask), 1)
        self.assertEqual(playbook.weekly_tick(self.db, run, monday, ask=ask), 0)
        def broken(p):
            raise OSError("connection reset")
        playbook.add_question(self.db, run, {"text": "Q3"})
        self.assertEqual(playbook.weekly_tick(self.db, run, monday, ask=broken), 0)
        self.assertEqual(playbook.weekly_tick(self.db, run, monday, ask=ask), 0)  # Q3's failed try counts for this week
        playbook.set_rule(self.db, run, {"key": "weekly_check", "on": False})
        self.assertEqual(playbook.weekly_tick(self.db, run, monday + datetime.timedelta(days=7), ask=ask), 0)

    def test_client_update_goes_out_on_the_channel_the_client_has(self):
        out = playbook.add_client(self.db, run, {"name": "Phone Only", "service": "vitals", "contact": "Ravi", "phone": "+91 98480 12345"})
        cid = out["clients"][0]["id"]
        self.assertEqual(out["clients"][0]["channel"], "WhatsApp")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            item_id = playbook.draft_update(self.db, run, cid, {"stats": [["90%", "captured"]]})["new_item"]
        self.assertEqual(run(self.db, "SELECT channel FROM growth_items WHERE id=?", (item_id,)).fetchone()["channel"], "WhatsApp")

    def test_client_with_no_contact_waits_for_one(self):
        out = playbook.add_client(self.db, run, {"name": "No Contact", "service": "bim"})
        cid = out["clients"][0]["id"]
        self.assertEqual(out["clients"][0]["channel"], "")
        with self.assertRaises(ValueError):
            playbook.draft_update(self.db, run, cid, {"stats": [["1", "x"]]})
        with self.assertRaises(ValueError):
            playbook.save_client(self.db, run, cid, {})
        with self.assertRaises(ValueError):
            playbook.save_client(self.db, run, cid, {"linkedin": "https://evil.example/in/x"})
        out = playbook.save_client(self.db, run, cid, {"linkedin": "https://www.linkedin.com/in/someone", "contact": "Asha"})
        self.assertEqual((out["clients"][0]["channel"], out["clients"][0]["contact"]), ("LinkedIn", "Asha"))

    def test_page_needs_a_real_link(self):
        out = playbook.add_page(self.db, run, {"title": "BBS reconciliation", "url": "https://voxel1.com/bbs", "status": "Live"})
        self.assertEqual(out["pages"][0]["status"], "Live")
        with self.assertRaises(ValueError):
            playbook.add_page(self.db, run, {"title": "X", "url": "javascript:alert(1)"})


class LinkedInRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        run(self.db, """CREATE TABLE leads (id INTEGER PRIMARY KEY, service TEXT, company TEXT, status TEXT, review_decision TEXT, review_reason TEXT,
            discovered_at TEXT, updated_at TEXT, email TEXT, phone TEXT, contact_phone TEXT, contact_name TEXT, contact_title TEXT,
            contact_linkedin TEXT, company_linkedin TEXT, company_size TEXT, country TEXT, category TEXT DEFAULT '', match_reason TEXT DEFAULT '')""")
        run(self.db, "CREATE TABLE outlook_queue (recipient TEXT, subject TEXT, service TEXT, state TEXT, attempted_at TEXT, created_at TEXT)")
        run(self.db, "CREATE TABLE own_posts (title TEXT, state TEXT, updated_at TEXT)")
        run(self.db, "CREATE TABLE growth_items (id INTEGER PRIMARY KEY, state TEXT)")
        playbook.init(self.db, run, "INTEGER")

    def lead(self, **kw):
        row = {"service": "rebar", "company": "Acme", "status": "new", "review_decision": "archived", "review_reason": "no_contact", "discovered_at": "2026-11-27",
               "updated_at": "", "email": None, "phone": "", "contact_phone": "", "contact_name": "Asha Rao", "contact_title": "", "contact_linkedin": "",
               "company_linkedin": "", "company_size": "", "country": "India", **kw}
        run(self.db, f"INSERT INTO leads ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        return run(self.db, "SELECT max(id) AS id FROM leads").fetchone()["id"]

    def test_only_promising_leads_with_a_profile_go_on_the_route(self):
        playbook.account_action(self.db, run, "R1", {"add": "PSP Projects"})
        good = self.lead(company="PSP Projects", contact_title="Head of Precast", company_size="800", contact_linkedin="https://www.linkedin.com/in/x")
        self.lead(company="Tiny Co", contact_title="Engineer", company_size="12", contact_linkedin="https://www.linkedin.com/in/y")
        self.lead(company="Big No Profile", contact_title="Director", company_size="900")
        self.assertEqual(playbook.scan_linkedin(self.db, run), 1)
        self.assertEqual(playbook.scan_linkedin(self.db, run), 0)  # each lead is looked at once
        items = playbook.linkedin_list(self.db, run)["items"]
        self.assertEqual([i["lead_id"] for i in items], [good])
        self.assertIn("named account in R1", items[0]["why"])
        self.assertLessEqual(len(items[0]["note"]), 300)

    def test_daily_cap_and_moving_to_email(self):
        ids = [self.lead(company=f"Co {i}", contact_title="Director", company_size="500", contact_linkedin=f"https://www.linkedin.com/in/{i}") for i in range(4)]
        playbook.set_rule(self.db, run, {"key": "linkedin_daily", "value": "2"})
        playbook.scan_linkedin(self.db, run)
        listing = playbook.linkedin_list(self.db, run)
        self.assertEqual((len(listing["items"]), listing["waiting"]), (2, 2))
        playbook.linkedin_step(self.db, run, ids[0], {"stage": "request_sent"})
        playbook.linkedin_step(self.db, run, ids[0], {"stage": "connected"})
        with self.assertRaises(ValueError):
            playbook.linkedin_step(self.db, run, ids[0], {"stage": "email", "email": "nope"})
        playbook.linkedin_step(self.db, run, ids[0], {"stage": "email", "email": "asha@co0.example"})
        lead = run(self.db, "SELECT email, review_decision, review_reason FROM leads WHERE id=?", (ids[0],)).fetchone()
        self.assertEqual(tuple(lead), ("asha@co0.example", "active", ""))

    def test_leads_belong_to_plays_and_plays_count_real_activity(self):
        named = self.lead(company="PSP Projects", review_decision="active", review_reason="", email="a@psp.example")
        barrier = self.lead(company="Highway Co", category="precast crash barrier maker", review_decision="active", review_reason="", email="b@hw.example")
        vitals = self.lead(service="vitals", company="Tower Dev", category="developer towers under construction", review_decision="active", review_reason="", email="c@t.example")
        links = playbook.play_links(self.db, run)
        self.assertEqual(links["lead_plays"][str(named)], "R1")
        self.assertEqual(links["lead_plays"][str(barrier)], "R3")
        self.assertTrue(links["lead_plays"][str(vitals)].startswith("V"))
        self.assertEqual(links["play_stats"]["R1"]["leads"], 1)
        self.assertEqual(links["play_leads"]["R1"][0]["company"], "PSP Projects")
        playbook._apply(self.db, run, [{"type": "pause_play", "play": "R1"}], {"R1"})
        self.assertEqual(playbook.play_for_lead(self.db, run, named)["status"], "paused")

    def test_older_leads_waiting_for_a_contact_are_found_by_their_play(self):
        active = self.lead(company="PSP Projects", review_decision="active", review_reason="", email="a@psp.example")
        old = self.lead(company="PSP Projects", contact_name="Ravi K")  # hidden: no email or phone yet
        self.lead(company="PSP Projects", contact_name="Gone", review_decision="rejected")
        links = playbook.play_links(self.db, run)
        self.assertEqual(links["lead_plays"][str(old)], "R1")
        self.assertEqual((links["play_stats"]["R1"]["leads"], links["play_stats"]["R1"]["waiting"]), (1, 1))  # Leads stays the approved count
        listed = [(l["id"], l["waiting"]) for l in links["play_leads"]["R1"]]
        self.assertEqual(listed, [(active, False), (old, True)])  # active first, the rejected one never

    def test_chat_adds_plays_clients_events_questions_and_settings(self):
        done = playbook._apply(self.db, run, [
            {"type": "add_play", "name": "UK housing groups over 18 m", "offering": "VITALS", "offer": "Free POC: one building's handover record", "accounts": ["L&Q", "Wates"]},
            {"type": "add_client", "name": "Prestige", "project": "Lakeside", "offering": "VITALS", "phone": "+91 98480 12345"},
            {"type": "add_event", "name": "Big 5 Qatar", "when": "12-14 May", "where": "Doha"},
            {"type": "add_question", "text": "Who does BBS for precast in Qatar?", "play": "R1"},
            {"type": "set_rule", "key": "posts_per_day", "value": "3"},
            {"type": "add_client", "name": "Bad", "offering": "Nope"},
        ], {"R1"})
        snap = playbook.snapshot(self.db, run)
        new_play = next(p for p in snap["plays"] if p["name"] == "UK housing groups over 18 m")
        self.assertEqual((new_play["code"], [a["name"] for a in new_play["accounts"]]), ("V4", ["L&Q", "Wates"]))
        self.assertEqual(snap["clients"][0]["channel"], "WhatsApp")
        self.assertEqual(snap["events"][0]["name"], "Big 5 Qatar")
        self.assertEqual(snap["questions"][0]["play"], "R1")
        self.assertEqual(playbook.rule_int(self.db, run, "posts_per_day", 4), 3)
        self.assertTrue(any(d.startswith("could not add client") for d in done))

    def test_older_leads_without_contact_are_looked_at_and_approved_ones_join_the_route(self):
        run(self.db, "CREATE TABLE lead_email_list (person TEXT PRIMARY KEY, decision TEXT, decided_at TEXT)")
        old = self.lead(company="Old Co", review_decision="active", review_reason="", discovered_at="2026-10-15", contact_title="Director",
                        company_size="500", contact_linkedin="https://www.linkedin.com/in/old")
        weak = self.lead(company="Weak Co", contact_name="Ravi K", contact_title="Engineer", company_size="20",
                         contact_linkedin="https://www.linkedin.com/in/weak")
        has_mail = self.lead(company="Mail Co", review_decision="active", review_reason="", email="a@mail.example",
                             contact_title="Director", company_size="900", contact_linkedin="https://www.linkedin.com/in/m")
        self.assertEqual(playbook.scan_linkedin(self.db, run), 1)  # the older active one now counts too
        stage = lambda i: (run(self.db, "SELECT stage FROM pb_linkedin WHERE lead_id=?", (i,)).fetchone() or {"stage": None})["stage"]
        self.assertEqual((stage(old), stage(weak), stage(has_mail)), ("to_connect", "skipped", None))
        run(self.db, "INSERT INTO lead_email_list (person, decision, decided_at) VALUES ('weak co|ravi k', 'approved', 'x')")
        self.assertEqual(playbook.scan_linkedin(self.db, run), 1)  # approved by you: it joins the route
        self.assertEqual(stage(weak), "to_connect")
        self.assertTrue(run(self.db, "SELECT note FROM pb_linkedin WHERE lead_id=?", (weak,)).fetchone()["note"].startswith("Hi Ravi"))
        self.assertEqual(playbook.snapshot_linkedin_stages(self.db, run)[str(old)], "to_connect")

    def test_switched_off_means_no_route(self):
        self.lead(contact_title="Director", company_size="500", contact_linkedin="https://www.linkedin.com/in/z")
        playbook.set_rule(self.db, run, {"key": "linkedin_potential", "on": False})
        self.assertEqual(playbook.scan_linkedin(self.db, run), 0)


if __name__ == "__main__":
    unittest.main()

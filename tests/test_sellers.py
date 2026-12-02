import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import growth
import outlook
import playbook
import sellers
import server

os.environ.setdefault("VOXEL1_SAMPLE_PLAYS", "1")  # the tests run on the sample plays; a real database starts with none


def playbook_rule(db, key):
    import playbook
    return playbook.rule(db, server.run, key)[1]


class SellersTest(unittest.TestCase):
    """Sales team mailboxes: each lead's emails go from its play's seller, within a ramped cap; replies come back."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"),
                        patch.object(server, "AUTH_USER", "owner"), patch.object(server, "AUTH_PASSWORD", "test-password"),
                        patch.object(server, "PUBLIC_NO_AUTH", False), patch.dict(os.environ, {
                            "OUTLOOK_CLIENT_ID": "id", "OUTLOOK_CLIENT_SECRET": "secret", "OUTLOOK_TENANT_ID": "tenant",
                            "OUTLOOK_REDIRECT_URI": "https://example.test/api/outlook/callback", "OUTLOOK_TOKEN_KEY": Fernet.generate_key().decode()})]
        for p in self.patches:
            p.start()
        os.environ.pop("GEMINI_API_KEY", None)
        server.init_db()
        # The team starts empty; sir adds people on the Sales team screen. The tests add two the same way.
        with closing(server.connect()) as db, db:
            for name, email, plays in (("Mirah Sen", "mirah.s@voxel1.ai", ["R1", "R2", "R3", "V1", "V2", "X1", "X2", "X3"]),
                                       ("Risha Mehta", "risha.m@voxel1.ai", ["B1", "A1", "R4", "B2", "V3", "B3", "C1", "C2"])):
                sellers.add(db, server.run, {"name": name, "email": email})
                for code in plays:
                    if server.run(db, "SELECT code FROM plays WHERE code=?", (code,)).fetchone():
                        sellers.assign(db, server.run, code, email)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass  # Windows keeps the SQLite file open a moment longer

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cur = server.run(db, statement, values)
            return [dict(r) for r in cur] if cur.description else []

    def connect_mailbox(self, seller_id):
        tokens = outlook.cipher().encrypt(json.dumps({"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}).encode()).decode()
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, 'x', ?, 1)", (sellers.account_of(seller_id), tokens))

    def mirah(self):
        with closing(server.connect()) as db:
            return sellers.find(db, server.run, "mirah")

    def approved_r2_email(self, company="KNR Constructions", email="s@knr.example"):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": company, "contact_name": "S Reddy", "email": email, "country": "India"}, server.log_event)
            server.run(db, "UPDATE plays SET accounts_json=? WHERE code='R2'", (json.dumps([[company, "Hyderabad"]]),))
            item = growth.save_item(db, server.run, None, {"service": "rebar", "kind": "outreach", "title": "Steel on your next tower", "body": "Hello.\n\nMirah",
                                                           "channel": "Email", "lead_id": lead["id"]})
            return growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]}), lead

    def test_a_new_database_has_no_sales_team(self):
        with patch.object(server, "DB_PATH", Path(self.temp.name) / "fresh.db"):
            server.init_db()
            with closing(server.connect()) as db:
                self.assertEqual(sellers.overview(db, server.run), [])
                self.assertEqual(sellers.play_sellers(db, server.run), {})

    def test_plays_can_be_given_to_a_person(self):
        with closing(server.connect()) as db:
            team = sellers.overview(db, server.run)
        self.assertEqual([(s["name"], s["email"], s["state"]) for s in team], [("Mirah Sen", "mirah.s@voxel1.ai", "warming"), ("Risha Mehta", "risha.m@voxel1.ai", "warming")])
        self.assertIn("R2", team[0]["plays"])
        with closing(server.connect()) as db, db:
            sellers.assign(db, server.run, "r2", "risha")
            self.assertEqual(sellers.play_sellers(db, server.run)["R2"], team[1]["id"])
            with self.assertRaises(ValueError):
                sellers.assign(db, server.run, "R2", "nobody")
            server.run(db, "UPDATE plays SET kind='owner' WHERE code='R2'")  # the named accounts' play can be given to a seller too
            sellers.assign(db, server.run, "R2", "risha")
            self.assertEqual(sellers.play_sellers(db, server.run)["R2"], team[1]["id"])

    def test_the_first_deploys_placeholders_go_unless_used(self):
        with closing(server.connect()) as db, db:
            for email, name in sellers.FIRST_SEED:
                sellers.add(db, server.run, {"name": name, "email": email})
            isha = sellers.find(db, server.run, "isha@voxel1.ai")
            sellers.assign(db, server.run, "R3", isha["id"])
            placeholder_mirah = sellers.find(db, server.run, "mirah@voxel1.ai")
        self.connect_mailbox(placeholder_mirah["id"])  # someone connected this one: it stays
        with closing(server.connect()) as db, db:
            sellers.drop_first_seed(db, server.run)
            sellers.drop_first_seed(db, server.run)  # running again changes nothing
            emails = [s["email"] for s in sellers.overview(db, server.run)]
            self.assertNotIn("isha@voxel1.ai", emails)
            self.assertIn("mirah@voxel1.ai", emails)
            self.assertNotIn("R3", sellers.play_sellers(db, server.run))
            self.assertIn("risha.m@voxel1.ai", emails)  # people you added are never touched

    def test_with_no_seller_on_the_play_mirah_sends(self):
        # Sir, 30 Nov: "I haven't assigned myself or my email to a play yet. Mirah is added. Let her send the email."
        item, lead = self.approved_r2_email()
        with closing(server.connect()) as db, db:
            self.assertEqual(playbook_rule(db, "default_sender"), "Mirah")  # set once for him
            server.run(db, "DELETE FROM pb_play_seller WHERE code='R2'")
            self.assertEqual(sellers.seller_for_lead(db, server.run, lead["id"])["name"], "Mirah Sen")
            self.assertEqual(sellers.sellers_for_leads(db, server.run, [lead["id"]])[lead["id"]]["name"], "Mirah Sen")
            sellers.assign(db, server.run, "R2", "risha")
            self.assertEqual(sellers.seller_for_lead(db, server.run, lead["id"])["name"], "Risha Mehta")  # a play's own seller still sends
            import playbook
            playbook.set_rule(db, server.run, {"key": "default_sender", "value": ""})
            server.run(db, "DELETE FROM pb_play_seller WHERE code='R2'")
            self.assertIsNone(sellers.seller_for_lead(db, server.run, lead["id"]))  # empty: the main mailbox

    def test_mirah_and_risha_get_a_title_once(self):
        # Sir, 30 Nov: their signatures had no title line.
        import playbook
        self.sql("UPDATE pb_sellers SET title='Head of Sales' WHERE name='Risha Mehta'")  # a title someone set is kept
        self.sql("DELETE FROM pb_migrations WHERE key='seller_titles'")
        with closing(server.connect()) as db, db:
            playbook.init(db, server.run, "INTEGER PRIMARY KEY AUTOINCREMENT")
            team = {s["name"]: s for s in sellers.overview(db, server.run)}
        self.assertEqual(team["Mirah Sen"]["title"], "Business Development Manager")
        self.assertEqual(team["Risha Mehta"]["title"], "Head of Sales")
        self.assertIn("**Mirah Sen**\nBusiness Development Manager\n**Voxel1 Construction Technologies**", team["Mirah Sen"]["signature"])

    def test_the_daily_cap_ramps_up(self):
        s = {"state": "warming", "ready_at": "", "daily_max": 50}
        self.assertEqual(sellers.cap_today(s), 0)
        start = date(2026, 12, 1)
        s = {"state": "ready", "ready_at": "2026-12-01T09:00:00+00:00", "daily_max": 50}
        self.assertEqual([sellers.cap_today(s, start + timedelta(days=d)) for d in (0, 6, 7, 13, 14, 20, 21, 40)], [10, 10, 20, 20, 30, 30, 50, 50])
        self.assertEqual(sellers.cap_today({**s, "state": "paused"}, start), 0)

    def test_emails_go_from_the_sellers_mailbox_with_their_signature(self):
        item, lead = self.approved_r2_email()
        payload = {"item_id": item["id"], "revision": item["revision"], "recipient": lead["email"], "timezone": "UTC", "permission_confirmed": True}
        with self.assertRaises(ValueError) as err:
            outlook.queue(server, payload)
        self.assertIn("Mirah Sen's mailbox is warming up", str(err.exception))
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready", "title": "Business Development", "phone": "+91 98480 12345"})
        with self.assertRaises(ValueError) as err:
            outlook.queue(server, payload)
        self.assertIn("mirah.s@voxel1.ai", str(err.exception))
        self.connect_mailbox(m["id"])
        outlook.queue(server, payload)
        job = self.sql("SELECT * FROM outlook_queue WHERE item_id=?", (item["id"],))[0]
        self.assertEqual(job["sender"], sellers.account_of(m["id"]))
        self.assertTrue(job["body"].endswith("**Mirah Sen**\nBusiness Development\n**Voxel1 Construction Technologies**\nBIM · XIM · Vitals · Rebar Studio\n+91 98480 12345\nwww.voxel1.com"))
        sent = []
        with patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append(to) or ("M", "C")), \
                patch("playbook.send_rules", return_value={"cap": 0}), patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
        self.assertEqual(sent, ["s@knr.example"])  # the main mailbox's cap (0 here) does not hold back a seller's email

    def test_a_seller_sends_no_more_than_todays_cap(self):
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready", "daily_max": 1})
        self.connect_mailbox(m["id"])
        for n in range(2):
            item, lead = self.approved_r2_email(f"Firm {n}", f"p{n}@firm.example")
            with closing(server.connect()) as db, db:
                server.run(db, "UPDATE plays SET accounts_json=? WHERE code='R2'", (json.dumps([["Firm 0", ""], ["Firm 1", ""]]),))
            outlook.queue(server, {"item_id": item["id"], "revision": item["revision"], "recipient": lead["email"], "timezone": "UTC", "permission_confirmed": True})
        sent = []
        with patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append(to) or ("M", "C")), \
                patch("playbook.send_rules", return_value={"cap": 99}), patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
        self.assertEqual(len(sent), 1)

    def test_todays_numbers_say_planned_sent_to_go_and_why_short(self):
        import email_plan
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready", "daily_max": 10})
        self.connect_mailbox(m["id"])
        now = datetime.now(timezone.utc)
        self.sql("""INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, attempted_at, created_at, sender)
                    VALUES ('j1', NULL, 1, 'rebar', 'a@b.example', 's', 'b', 'UTC', 'accepted', ?, ?, ?)""", (now.isoformat(), now.isoformat(), sellers.account_of(m["id"])))
        today = now.isoformat()
        plans = {1: {"status": "Scheduled", "at": today}, 2: {"status": "Sends once you approve", "at": today}, 3: {"status": "Scheduled", "at": "2000-01-01T00:00:00"}}
        with closing(server.connect()) as db:
            d = email_plan.day(db, server.run, plans, now)
        self.assertEqual((d["planned"], d["sent"], d["to_go"]), (sellers.cap_today(self.mirah()), 1, 1))
        self.assertEqual(d["short"], d["planned"] - 2)
        self.assertIn("to approve", d["why"])
        tomorrow = (now + timedelta(days=1)).replace(hour=4, minute=0).isoformat()
        with closing(server.connect()) as db:
            d = email_plan.day(db, server.run, {1: {"status": "Scheduled", "at": tomorrow}}, now)
        self.assertTrue(d["why"].startswith("1 go from"))  # not "not enough people"

    def test_new_people_a_day_follow_what_the_mailboxes_can_send(self):
        import play_engine
        with closing(server.connect()) as db:
            self.assertEqual(play_engine.per_day(db, server.run), 5)  # no mailbox connected: the setting
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready", "daily_max": 40})
        self.connect_mailbox(m["id"])
        with closing(server.connect()) as db:
            self.assertEqual(play_engine.per_day(db, server.run), 30)  # 10 a day in week 1, two days ahead, times 1.5
            with patch.object(play_engine, "waiting", return_value=8):
                self.assertEqual(play_engine.per_day(db, server.run), 18)  # 8 people already waiting: only the rest, times 1.5
            with patch.object(play_engine, "waiting", return_value=20):
                self.assertEqual(play_engine.per_day(db, server.run), 0)  # two days covered: no search, no credits spent
                codes = play_engine.rotation(db, server.run)["today"]
                for i, code in enumerate(codes[1:]):  # every play but the first already has someone on it
                    server.run(db, "INSERT INTO pb_lead_play (lead_id, play, source, at) VALUES (?, ?, 'search', 'x')", (1000 + i, code))
                r = play_engine.rotation(db, server.run)
                self.assertEqual(r["today"], codes[:1])  # only the play with nobody yet searches, so a new play is not starved
                self.assertEqual(r["each_of"][codes[0]], 5)

    def test_emails_are_shared_between_plays_not_first_come(self):
        import outlook
        jobs = [{"id": i, "play": p} for i, p in enumerate(["B1", "B1", "B1", "B2", "R1", "B1"])]
        order = [j["id"] for j in outlook.fair_order(jobs, lambda j: j["play"])]
        self.assertEqual(order, [0, 3, 4, 1, 2, 5])  # one each from B1, B2, R1, then the rest in their order

    def test_too_few_people_to_email_searches_the_running_plays_again(self):
        import play_engine
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready", "daily_max": 10})
        self.connect_mailbox(m["id"])
        self.sql("DELETE FROM pb_search_now")
        self.assertGreater(play_engine.top_up(server), 0)
        self.assertTrue(self.sql("SELECT code FROM pb_search_now"))
        self.assertEqual(play_engine.top_up(server), 0)  # once every 6 hours

    def test_an_expired_sign_in_is_shown_and_the_emails_go_once_it_works_again(self):
        # Sir, 1 Dec: nothing went out; Mirah's Outlook renewal was refused (a password change) and the app only said
        # "authorization needs attention".
        item, lead = self.approved_r2_email()
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready"})
        tokens = outlook.cipher().encrypt(json.dumps({"access_token": "old", "refresh_token": "r", "expires_at": time.time() - 10}).encode()).decode()
        self.sql("INSERT INTO outlook_account (id, email, tokens, tested) VALUES (?, 'mirah.s@voxel1.ai', ?, 1)", (sellers.account_of(m["id"]), tokens))
        outlook.queue(server, {"item_id": item["id"], "revision": item["revision"], "recipient": lead["email"], "timezone": "UTC", "permission_confirmed": True})

        def refused(*a, **k):
            raise ValueError("Microsoft request failed (HTTP 400: invalid_grant, AADSTS50173). Check account permissions and reconnect if needed.")
        with patch.object(outlook, "http", refused), patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
        with closing(server.connect()) as db:
            card = next(s for s in sellers.overview(db, server.run) if s["id"] == m["id"])
        self.assertIn("AADSTS50173", card["auth_error"])
        self.assertIn("Mirah Sen's Outlook sign-in has expired", self.sql("SELECT result FROM outlook_queue")[0]["result"])
        sent = []
        with patch.object(outlook, "http", lambda *a, **k: (200, {"access_token": "new", "refresh_token": "r2", "expires_in": 3600})), \
                patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append(to) or ("M", "C")), \
                patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
        self.assertEqual(sent, [lead["email"]])
        with closing(server.connect()) as db:
            self.assertEqual(next(s for s in sellers.overview(db, server.run) if s["id"] == m["id"])["auth_error"], "")

    def test_a_reply_gets_an_answer_drafted_and_sent_under_their_message(self):
        # Sir, 1 Dec: when they answer, the agent drafts our answer for approval; it goes in the same thread.
        import ai_draft
        import play_engine
        item, lead = self.approved_r2_email()
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready"})
            server.run(db, "UPDATE growth_items SET state='done', label='First contact' WHERE id=?", (item["id"],))
        now = datetime.now(timezone.utc)
        self.sql("INSERT INTO pb_replies (id, seller_id, lead_id, sender, subject, preview, received_at, kind, created_at) VALUES ('their-msg', ?, ?, ?, 'RE: Steel on your next tower', 'Sounds good, can you share more?', ?, 'positive', ?)",
                 (m["id"], lead["id"], lead["email"], now.isoformat(), now.isoformat()))
        seen = []

        def write(lead_, service, purpose, room, history, guidance, *rest):
            seen.append((purpose, history, guidance))
            return {"title": "anything", "body": "Dear S Reddy,\n\nThank you. Shall we speak on Thursday?\n\nKind regards,", "model": "m"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(ai_draft, "write_draft", write), patch.object(server, "reserve_ai_draft", lambda **k: None):
            n = play_engine.draft_replies(server, fetch=lambda r: "Sounds good, can you share more?\n\nOn Mon, Mirah wrote: old text")
            self.assertEqual(n, 1)
            self.assertEqual(play_engine.draft_replies(server, fetch=lambda r: "x"), 0)  # each reply is answered once
        purpose, history, guidance = seen[0]
        self.assertEqual((purpose, history[-1]["status"]), ("Reply", "their reply"))
        self.assertIn("Write as Mirah Sen", guidance)
        answer = self.sql("SELECT * FROM growth_items WHERE label='Reply'")[0]
        self.assertEqual((answer["state"], answer["title"], answer["lead_id"]), ("pending", "Re: Steel on your next tower", lead["id"]))
        # Approved and sent: a reply to their message, with it quoted underneath.
        self.connect_mailbox(m["id"])
        with closing(server.connect()) as db, db:
            answer = growth.save_item(db, server.run, answer["id"], {"action": "approve", "revision": answer["revision"]})
        outlook.queue(server, {"item_id": answer["id"], "revision": answer["revision"], "recipient": lead["email"], "timezone": "UTC", "permission_confirmed": True})
        sent = []
        with patch.object(outlook, "send_threaded", lambda token, to, subject, body, reply_to="", quote=False: sent.append((to, reply_to, quote)) or ("M", "C")), \
                patch("playbook.can_send_now", return_value=True):
            outlook.tick(server, datetime.now(timezone.utc))
        self.assertEqual(sent, [(lead["email"], "their-msg", True)])

    def test_no_answer_is_drafted_after_stop_or_when_the_seller_already_answered(self):
        import play_engine
        item, lead = self.approved_r2_email()
        m = self.mirah()
        self.sql("UPDATE growth_items SET state='done', label='First contact'")
        now = datetime.now(timezone.utc)
        for rid, kind, at in (("a", "positive", now - timedelta(hours=2)), ("b", "unsubscribe", now - timedelta(hours=1))):
            self.sql("INSERT INTO pb_replies (id, seller_id, lead_id, sender, subject, preview, received_at, kind, created_at) VALUES (?, ?, ?, 'x', 'Re', 'p', ?, ?, '')",
                     (rid, m["id"], lead["id"], at.isoformat(), kind))
        calls = []
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(server, "ai_draft_lead", lambda *a: calls.append(a) or {"id": 1}):
            self.assertEqual(play_engine.draft_replies(server, fetch=lambda r: "t"), 0)  # their newest message says stop
            self.sql("DELETE FROM pb_replies WHERE id='b'")
            self.sql("INSERT INTO pb_answers (id, seller_id, lead_id, sent_at) VALUES ('ans', ?, ?, ?)", (m["id"], lead["id"], now.isoformat()))
            self.assertEqual(play_engine.draft_replies(server, fetch=lambda r: "t"), 0)  # Mirah already answered in Outlook
            self.sql("DELETE FROM pb_answers")
            self.assertEqual(play_engine.draft_replies(server, fetch=lambda r: "t"), 1)
            with closing(server.connect()) as db, db:
                playbook_mod = __import__("playbook")
                playbook_mod.set_rule(db, server.run, {"key": "reply_drafts", "on": False})
            self.sql("DELETE FROM pb_reply_draft")
            self.assertEqual(play_engine.draft_replies(server, fetch=lambda r: "t"), 0)  # switched off in Rules

    def test_replies_are_matched_sorted_and_bounces_pause_the_mailbox(self):
        item, lead = self.approved_r2_email()
        m = self.mirah()
        with closing(server.connect()) as db, db:
            sellers.save(db, server.run, m["id"], {"state": "ready"})
        self.connect_mailbox(m["id"])
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        messages = [{"id": "m1", "from": {"emailAddress": {"address": "S@KNR.example"}}, "subject": "Re: Steel", "bodyPreview": "Please remove me, not relevant.", "receivedDateTime": now},
                    {"id": "m2", "from": {"emailAddress": {"address": "friend@other.example"}}, "subject": "Lunch?", "bodyPreview": "Hi", "receivedDateTime": now}]
        self.assertEqual(sellers.read_inboxes(server, fetch=lambda s, since: messages), 1)
        self.assertEqual(sellers.read_inboxes(server, fetch=lambda s, since: messages), 0)  # read once
        reply = self.sql("SELECT * FROM pb_replies")[0]
        self.assertEqual((reply["lead_id"], reply["kind"]), (lead["id"], "unsubscribe"))
        self.assertEqual(self.sql("SELECT status FROM leads WHERE id=?", (lead["id"],))[0]["status"], "not_interested")
        # 50 sends this week, 2 bounces (4 percent): the mailbox pauses itself
        for n in range(50):
            self.sql("INSERT INTO outlook_queue (id, service, recipient, subject, body, timezone, state, attempted_at, created_at, sender) VALUES (?, 'rebar', 'x', 's', 'b', 'UTC', 'accepted', ?, ?, ?)",
                     (f"q{n}", datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat(), sellers.account_of(m["id"])))
        bounces = [{"id": f"b{n}", "from": {"emailAddress": {"address": "postmaster@knr.example"}}, "subject": "Undeliverable: Steel",
                    "bodyPreview": "Delivery to s@knr.example failed.", "receivedDateTime": now} for n in range(2)]
        sellers.read_inboxes(server, fetch=lambda s, since: bounces)
        with closing(server.connect()) as db:
            me = next(s for s in sellers.overview(db, server.run) if s["id"] == m["id"])
        self.assertEqual(me["bounces_7d"], 2)
        self.assertEqual(me["state"], "paused")
        self.assertIn("bounced", me["note"])

    def test_add_with_contact_details_and_remove_a_person(self):
        with closing(server.connect()) as db, db:
            s = sellers.add(db, server.run, {"name": "Ravi Kumar", "email": "Ravi@voxel1.ai", "title": "Sales", "phone": "+91 98480 12345",
                                             "linkedin": "https://www.linkedin.com/in/ravi"})
            self.assertEqual((s["email"], s["phone"]), ("ravi@voxel1.ai", "+91 98480 12345"))
            with self.assertRaises(ValueError):
                sellers.add(db, server.run, {"name": "Ravi again", "email": "ravi@voxel1.ai"})
        with self.assertRaises(ValueError):
            with closing(server.connect()) as db, db:
                sellers.add(db, server.run, {"name": "Bad Phone", "email": "bad@voxel1.ai", "phone": "call me"})
        with closing(server.connect()) as db:
            self.assertIsNone(sellers.find(db, server.run, "bad@voxel1.ai"))  # nothing half-saved
        m = self.mirah()
        self.connect_mailbox(m["id"])
        self.sql("INSERT INTO outlook_queue (id, service, recipient, subject, body, timezone, state, created_at, sender) VALUES ('q1', 'rebar', 'x', 's', 'b', 'UTC', 'queued', ?, ?)",
                 (datetime.now(timezone.utc).isoformat(), sellers.account_of(m["id"])))
        with closing(server.connect()) as db, db:
            sellers.remove(db, server.run, m["id"])
            self.assertIsNone(sellers.get(db, server.run, m["id"]))
            self.assertNotIn(m["id"], sellers.play_sellers(db, server.run).values())
            with self.assertRaises(LookupError):
                sellers.remove(db, server.run, m["id"])
        self.assertEqual(self.sql("SELECT state FROM outlook_queue WHERE id='q1'")[0]["state"], "cancelled")
        self.assertEqual(self.sql("SELECT COUNT(*) AS n FROM outlook_account WHERE id=?", (sellers.account_of(m["id"]),))[0]["n"], 0)

    def test_the_agent_assigns_plays_and_manages_sellers(self):
        with closing(server.connect()) as db, db:
            codes = {p["code"] for p in playbook.plays(db, server.run)}
            done = playbook._apply(db, server.run, [{"type": "assign_play", "play": "R4", "seller": "Mirah"},
                                                    {"type": "add_seller", "name": "Ravi Kumar", "email": "ravi@voxel1.ai"},
                                                    {"type": "set_seller", "seller": "risha", "state": "ready"}], codes)
            self.assertEqual(done, ["R4 to Mirah Sen", "seller Ravi Kumar", "seller Risha Mehta updated"])
            self.assertEqual(sellers.find(db, server.run, "risha")["state"], "ready")
            self.assertTrue(sellers.find(db, server.run, "risha")["ready_at"])


class StopTest(unittest.TestCase):
    def test_a_stop_reply_stops_every_email(self):
        # Sir, 30 Nov: "Reply STOP to this email". A reply that starts with stop ends all emails, with or without Gemini.
        never = lambda *a, **k: {"kind": "positive", "reason": "should not be asked"}
        for text in ("STOP", "Stop.", "stop please", "Unsubscribe me", "  stop\n\nOn Tue, Mirah wrote: ... Reply STOP and we won't email you again."):
            self.assertEqual(sellers.classify(text, ask=never)[0], "unsubscribe", text)
        # Our own STOP line in the quoted email is not their answer.
        self.assertEqual(sellers.classify("Yes, let's talk on Thursday.\n\n> Reply STOP and we won't email you again.", ask=lambda *a, **k: {"kind": "positive", "reason": "wants a call"})[0], "positive")
        self.assertIn("unsubscribe", sellers.STOP_KINDS)


if __name__ == "__main__":
    unittest.main()

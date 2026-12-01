import json
from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import growth
import playbook
import server
import subject_lab


class SubjectLabTest(unittest.TestCase):
    """Subject-line experiments the agent runs (sir, 1 Dec): fair turns, judged on replies, only with enough sends."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.p = patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db")
        self.p.start()
        server.init_db()
        with closing(server.connect()) as db, db:
            self.code = playbook.add_play(db, server.run, {"name": "Developers · India", "offering": "Rebar Studio", "offer": "Free review of one zone", "channels": "Email"})
            server.run(db, "UPDATE plays SET status='live' WHERE code=?", (self.code,))

    def tearDown(self):
        self.p.stop()
        try:
            self.temp.cleanup()
        except PermissionError:
            pass

    def run_sql(self, sql, args=()):
        with closing(server.connect()) as db, db:
            cur = server.run(db, sql, args)
            return [dict(r) for r in cur] if cur.description else []

    def lead_with_draft(self, n):
        with closing(server.connect()) as db, db:
            lead = growth.add_company(db, server.run, {"service": "rebar", "company": f"Builder {n}", "contact_name": f"Ravi Kumar{n}", "email": f"r{n}@b{n}.example"}, server.log_event)
            import play_engine
            play_engine.link(db, server.run, lead["id"], self.code, "search")
            item = growth.save_item(db, server.run, None, {"service": "rebar", "kind": "outreach", "title": "Saving on structural steel", "body": "Dear X,\n\nText.",
                                                           "channel": "Email", "label": "First contact", "lead_id": lead["id"]})
        return lead["id"], item["id"]

    def test_proposed_lines_are_checked(self):
        self.assertEqual(subject_lab.valid("Steel on {company}'s next tower"), "")
        self.assertEqual(subject_lab.valid("Bar bending schedules before cutting"), "")
        for bad in ("FREE steel review!", "RE: your project", "Steel", "{phone} steel question", "Save Steel On Every Single Tower Now",
                    "bar bending schedules before cutting"):  # sentence case, never all lowercase (sir, 1 Dec)
            self.assertTrue(subject_lab.valid(bad), bad)
        self.assertEqual(subject_lab.render("Steel on {company}'s next tower", {"company": "Vajra"}), "Steel on Vajra's next tower")
        self.assertIsNone(subject_lab.render("A question for {first_name}", {"company": "Vajra"}))
        self.assertEqual(subject_lab.render("steel review for {company}'s new towers", {"company": "Aliens Group Pvt. Ltd."}),
                         "Steel review for Aliens Group's new towers")
        self.assertEqual(subject_lab.render("bar bending schedules from your 3d model", {}), "Bar Bending Schedules from your 3D model")
        for name, short in (("Keerthi Estates Pvt Ltd.", "Keerthi Estates"), ("Rajapushpa Properties Pvt.Ltd.", "Rajapushpa Properties"),
                            ("Modi Builders Private Limited", "Modi Builders"), ("Om Sree Builders and Developers", "Om Sree Builders and Developers")):
            self.assertEqual(subject_lab.short_company(name), short)

    def test_waiting_drafts_get_sentence_case_and_hand_edits_stay(self):
        _, a = self.lead_with_draft("a")
        _, b = self.lead_with_draft("b")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, 'saving 3% steel at {company}', 'a', 'h', 'active', ?)", (self.code, subject_lab.stamp()))
            vid = subject_lab.variants(db, server.run, self.code)[0]["id"]
            for item, title in ((a, "saving 3% steel at Builder a"), (b, "My own subject")):
                server.run(db, "UPDATE growth_items SET title=? WHERE id=?", (title, item))
                server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, 'saving 3% steel at Builder a', '')", (item, vid, self.code))
            self.assertEqual(subject_lab.repair(db, server.run), 1)
        titles = {r["id"]: r["title"] for r in self.run_sql("SELECT id, title FROM growth_items WHERE id IN (?, ?)", (a, b))}
        self.assertEqual(titles, {a: "Saving 3% steel at Builder a", b: "My own subject"})
        self.assertEqual(self.run_sql("SELECT template FROM pb_subject_variants")[0]["template"], "Saving 3% steel at {company}")

    def test_bar_bending_schedules_keeps_its_capitals(self):
        # Sir, 1 Dec: "Bar Bending Schedules ... use this type of caps for subjects and wherever the term is used".
        self.assertEqual(subject_lab.tidy("bar bending schedules for {company}"), "Bar Bending Schedules for {company}")
        self.assertEqual(subject_lab.valid("Bar Bending Schedules for {company}"), "")  # a name, not title case
        self.assertTrue(subject_lab.valid("Steel Review For Every Single Tower"))
        self.assertEqual(subject_lab.terms("accurate bar bending schedules before cutting"), "accurate Bar Bending Schedules before cutting")
        _, item = self.lead_with_draft("t")
        self.run_sql("UPDATE growth_items SET body='We produce accurate bar bending schedules.' WHERE id=?", (item,))
        self.run_sql("DELETE FROM pb_migrations WHERE key='bbs_caps'")
        server.init_db()
        self.assertEqual(self.run_sql("SELECT body FROM growth_items WHERE id=?", (item,))[0]["body"], "We produce accurate Bar Bending Schedules.")

    def test_a_tested_line_that_lost_its_company_gets_it_back_even_when_queued(self):
        # Sir, 1 Dec: "Steel review for Aliens Group's new towers" became "Steel review for Bar Bending Schedules".
        lead_id, item = self.lead_with_draft("u")
        self.run_sql("UPDATE leads SET company='Aliens Group Pvt. Ltd.' WHERE id=?", (lead_id,))
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, 'Steel review for {company}''s new towers', 'a', 'h', 'active', ?)", (self.code, subject_lab.stamp()))
            vid = subject_lab.variants(db, server.run, self.code)[0]["id"]
            server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, 'x', '')", (item, vid, self.code))
            server.run(db, "UPDATE growth_items SET title='Steel review for Bar Bending Schedules', state='approved' WHERE id=?", (item,))
            server.run(db, "INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at) VALUES ('q', ?, 1, 'rebar', 'a@b.in', 'Steel review for Bar Bending Schedules', 'b', 'UTC', 'queued', '')", (item,))
            server.run(db, "DELETE FROM pb_migrations WHERE key='restore_tested_subjects'")
        server.init_db()
        right = "Steel review for Aliens Group's new towers"
        self.assertEqual(self.run_sql("SELECT title FROM growth_items WHERE id=?", (item,))[0]["title"], right)
        self.assertEqual(self.run_sql("SELECT subject, state FROM outlook_queue WHERE id='q'")[0], {"subject": right, "state": "queued"})

    def test_an_agent_edit_never_loses_the_company_in_the_subject(self):
        # Sir, 1 Dec: "If your AI wrote a shit subject line, it's not my problem to fix."
        import ai_draft
        lead_id, item = self.lead_with_draft("e")
        self.run_sql("UPDATE leads SET company='Aliens Group Pvt. Ltd.' WHERE id=?", (lead_id,))
        self.run_sql("UPDATE growth_items SET title='Steel review for Aliens Group''s new towers' WHERE id=?", (item,))
        bad = {"title": "Steel review for Bar Bending Schedules", "body": "Dear X,\n\nText.\n\nKind regards,"}
        with patch.object(ai_draft, "revise_draft", lambda *a, **k: dict(bad)), patch.object(server, "reserve_ai_draft", lambda **k: None):
            server.edit_draft(item, "Write Bar Bending Schedules with capitals")
            self.assertEqual(self.run_sql("SELECT title FROM growth_items WHERE id=?", (item,))[0]["title"], "Steel review for Aliens Group's new towers")
            server.edit_draft(item, "Make the body shorter")  # not about the subject: it stays
            self.assertEqual(self.run_sql("SELECT title FROM growth_items WHERE id=?", (item,))[0]["title"], "Steel review for Aliens Group's new towers")

    def test_a_ruled_out_word_retires_its_line_and_changes_waiting_and_queued_emails(self):
        # Sir, 1 Dec: "I already said don't use handmade, and it went as handmade", and "who writes ... a subsidiary of blah blah".
        self.assertEqual(subject_lab.short_company("AFCONS Infrastructure Limited - A Shapoorji Pallonji Group Company"), "AFCONS Infrastructure")
        self.assertEqual(subject_lab.short_company("Tata Projects, a Tata Enterprise"), "Tata Projects")
        self.assertTrue(subject_lab.valid("Hand made Bar Bending Schedules at {company}", ["hand made"]))
        lead_a, a = self.lead_with_draft("ha")
        lead_b, b = self.lead_with_draft("hb")
        self.run_sql("UPDATE leads SET company='AFCONS Infrastructure Limited - A Shapoorji Pallonji Group Company' WHERE id=?", (lead_b,))
        with closing(server.connect()) as db, db:
            for t in ("Hand made Bar Bending Schedules at {company}", "Steel review for {company}'s new towers"):
                server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, ?, 'a', 'h', 'active', ?)", (self.code, t, subject_lab.stamp()))
            hand = subject_lab.variants(db, server.run, self.code)[0]["id"]
            for item, title in ((a, "Hand made Bar Bending Schedules at Builder ha"), (b, "Hand made Bar Bending Schedules at AFCONS Infrastructure Limited - A Shapoorji Pallonji Group Company")):
                server.run(db, "UPDATE growth_items SET title=?, state='approved' WHERE id=?", (title, item))
                server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, ?, '')", (item, hand, self.code, title))
            server.run(db, "INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at) VALUES ('qb', ?, 1, 'rebar', 'x@afcons.com', 'old', 'b', 'UTC', 'queued', '')", (b,))
            subject_lab.repair(db, server.run)
            self.assertEqual(subject_lab.variants(db, server.run, self.code)[0]["status"], "dropped")
        titles = {r["id"]: r["title"] for r in self.run_sql("SELECT id, title FROM growth_items WHERE id IN (?, ?)", (a, b))}
        self.assertEqual(titles, {a: "Steel review for Builder ha's new towers", b: "Steel review for AFCONS Infrastructure's new towers"})
        self.assertEqual(self.run_sql("SELECT subject FROM outlook_queue WHERE id='qb'")[0]["subject"], "Steel review for AFCONS Infrastructure's new towers")

    def test_the_agent_adds_an_event_in_whatever_form_it_writes_it(self):
        # Sir, 1 Dec: "Add Cityscape Global event" failed with "Enter plays (up to 60 characters)".
        with closing(server.connect()) as db, db:
            said = playbook._apply(db, server.run, [{"type": "add_event", "name": "Cityscape Global", "where": "Riyadh, Malham", "kind": "Trade show",
                                                    "plays": ["X1", "B1", "R1", "V1", "V2", "V3", "R2", "R3", "R4", "B2", "B3", "X2", "A1", "C1", "C2"],
                                                    "starts": "November 2026", "ends": "", "cost": 0, "note": "Big Saudi real estate show. " * 60}], set())
        self.assertEqual(said, ["event Cityscape Global"])
        ev = self.run_sql("SELECT name, plays, starts_on, note FROM pb_events")[0]
        self.assertTrue(ev["plays"].startswith("X1, B1, R1") and len(ev["plays"]) <= 60)
        self.assertEqual(ev["starts_on"], "")  # an unclear date is left out, not a failure
        self.assertLessEqual(len(ev["note"]), 1000)

    def test_subject_lines_come_from_the_email_and_each_email_opens_for_its_reader(self):
        # Sir, 1 Dec: "Unrelated subject and everything is copy pasted email body".
        import ai_draft
        # Sir, 1 Dec (later): no line about the person at all.
        self.assertIn("NO opening line about the person", ai_draft.model_instruction({"subject": "Saving on structural steel", "body": "Dear X"}))
        self.assertIn("NO opening line about the person", ai_draft.APPROVED)
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_email_model (id, item_id, subject, body, at) VALUES (1, 0, 'Saving on structural steel', 'Bar Bending Schedules from a 3D model', '')")
            play = next(p for p in playbook.plays(db, server.run) if p["code"] == self.code)
        seen = []
        subject_lab.top_up(server, play, ask=lambda text: seen.append(text) or {"variants": []})
        self.assertIn("THE EMAIL these subjects go on", seen[0])
        self.assertIn("Bar Bending Schedules from a 3D model", seen[0])
        # The old lines are retired once; waiting first emails go back to the approved subject and are written again.
        _, item = self.lead_with_draft("g")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, 'Tracking progress on {company} sites', 'a', 'h', 'active', ?)", (self.code, subject_lab.stamp()))
            vid = subject_lab.variants(db, server.run, self.code)[-1]["id"]
            server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, 'x', '')", (item, vid, self.code))
            server.run(db, "UPDATE growth_items SET title='Tracking progress on Builder g sites' WHERE id=?", (item,))
            server.run(db, "DELETE FROM pb_migrations WHERE key='grounded_subjects_and_openings'")
        server.init_db()
        self.assertEqual(self.run_sql("SELECT status FROM pb_subject_variants WHERE id=?", (vid,))[0]["status"], "dropped")
        self.assertEqual(self.run_sql("SELECT title FROM growth_items WHERE id=?", (item,))[0]["title"], "Saving on structural steel")
        self.assertEqual(self.run_sql("SELECT state FROM pb_rewrite WHERE item_id=?", (item,))[0]["state"], "queued")

    def test_each_play_writes_about_its_own_offer(self):
        # Sir, 1 Dec: "all the three plays you built are writing about Rebar and Rebar Studio".
        import ai_draft
        seen = []

        class Done(Exception):
            pass

        def capture(req, timeout=None):
            seen.append(json.loads(req.data)["contents"][0]["parts"][0]["text"])
            raise Done()
        lead = {"company": "Smartworld Developers", "contact_name": "Dinesh Singh", "source_id": "manual/1"}
        model = {"subject": "Saving on structural steel", "body": "Dear X,\n\nOn high-rise projects, steel wastage typically runs 3-5%.", "service": "rebar"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g"}), patch.object(ai_draft.urllib.request, "urlopen", capture):
            for service in ("vitals", "rebar"):
                try:
                    ai_draft.write_draft(lead, service, "First contact", example=model)
                except Exception:
                    pass
        vitals, rebar = seen
        self.assertIn(ai_draft.OFFER["vitals"], vitals)
        self.assertIn("Do NOT reuse its subject", vitals)  # the steel email is only the manner for VITALS
        self.assertNotIn("Saving on structural steel", vitals)
        self.assertNotIn("Industry facts you may use: steel wastage", vitals)
        self.assertIn("use its subject line exactly", rebar)  # Rebar Studio keeps the approved wording
        # Waiting and approved first emails on another offering are taken back once and written again.
        lead_id, item = self.lead_with_draft("o")
        self.run_sql("UPDATE leads SET service='vitals' WHERE id=?", (lead_id,))
        self.run_sql("UPDATE growth_items SET state='approved' WHERE id=?", (item,))
        self.run_sql("INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at) VALUES ('qo', ?, 1, 'vitals', 'a@b.in', 's', 'b', 'UTC', 'queued', '')", (item,))
        self.run_sql("DELETE FROM pb_migrations WHERE key='own_offer_emails'")
        server.init_db()
        self.assertEqual(self.run_sql("SELECT state FROM growth_items WHERE id=?", (item,))[0]["state"], "pending")
        self.assertEqual(self.run_sql("SELECT state FROM outlook_queue WHERE id='qo'")[0]["state"], "cancelled")
        self.assertEqual(self.run_sql("SELECT state FROM pb_rewrite WHERE item_id=?", (item,))[0]["state"], "queued")

    def test_a_plays_format_is_written_approved_once_and_each_email_only_gets_its_opening_line(self):
        # Sir, 1 Dec: "build the required formats for each play ... I'm having to read everything carefully".
        import email_format
        good = {"subject": "Saving steel on {company}'s towers",
                "body": "Dear {full_name},\n\n{opening}\n\nOn high-rise projects, steel wastage typically runs 3-5%.\n\nWould a free POC on one zone be of interest?\n\nKind regards,"}
        self.assertIn("exactly one {opening}", email_format.problems("Saving steel", "Dear {full_name},\n\nText.\n\nKind regards,", "rebar"))
        self.assertIn("does not sell Rebar Studio", email_format.problems(good["subject"], good["body"], "vitals"))
        self.assertEqual(email_format.problems(good["subject"], good["body"], "rebar"), "")
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET offering='Rebar Studio' WHERE code=?", (self.code,))
        seen = []
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE plays SET status='draft' WHERE code<>?", (self.code,))  # only this play is running
        self.assertEqual(email_format.tick(server, ask=lambda text: seen.append(text) or good), 1)
        self.assertIn("Study the owner's approved and sent first emails", seen[0])
        with closing(server.connect()) as db:
            self.assertEqual(email_format.get(db, server.run, self.code)["status"], "approved")  # in use at once: no subject QC (sir, 1 Dec)
        lead_id, item = self.lead_with_draft("f")
        with closing(server.connect()) as db, db:
            self.assertEqual(email_format.act(db, server.run, self.code, {"action": "approve"}), "approved")
        self.assertEqual(self.run_sql("SELECT state FROM pb_rewrite WHERE item_id=?", (item,))[0]["state"], "queued")
        # The emails themselves are written by the learning writer (test below), not filled into this format (sir, 1 Dec).

    def test_first_emails_learn_from_your_approved_ones_and_your_edits(self):
        # Sir, 1 Dec: "a system which learns what I have approved ... not something that is dumb following a template";
        # "the introductory statement that you are using also is pretty wrong. I've removed it."
        import email_learn
        mine = "Dear Asha Rao,\n\nOn high-rise projects, steel wastage typically runs 3-5%.\n\nWould a free review of one zone help?\n\nKind regards,"
        _, approved_item = self.lead_with_draft("a")
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE growth_items SET title='Saving on structural steel', body=?, state='approved' WHERE id=?", (mine, approved_item))
            server.run(db, "INSERT INTO pb_format_use (item_id, code, opening, at) VALUES (?, ?, 'As Project Director at Builder a, you lead the towers.', 'x')", (approved_item, self.code))
        lead_id, item = self.lead_with_draft("b")
        seen = []
        with closing(server.connect()) as db:
            lead = dict(server.run(db, "SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
        ask = lambda text: seen.append(text) or {"body": "Dear Ravi Kumarb,\n\nOn high-rise projects, steel wastage typically runs 3-5%.\n\nWould a free review of one zone help?\n\nKind regards,"}
        out = email_learn.write_first(server, lead, "rebar", ask=ask)
        self.assertIn(json.dumps(mine)[1:40], seen[0])  # your approved email is what it learns from
        self.assertEqual(out["title"], "Saving on structural steel")  # the subject you approved
        self.assertTrue(out["body"].startswith("Dear Ravi Kumarb,\n\nOn high-rise"))
        self.assertFalse(out["confident"])  # one approved email so far: it waits for you
        with self.assertRaises(ValueError):  # a draft that breaks the checks is never kept
            email_learn.write_first(server, lead, "rebar", ask=lambda t: {"body": "Hello there, 10% discount."})
        # The opening line you removed becomes a lesson.
        self.assertEqual(email_learn.learn(server, ask=lambda t: {"lessons": ["Keep it under 80 words."]}), 2)
        with closing(server.connect()) as db:
            self.assertIn("No personal opening", email_learn.lessons(db, server.run)[0])

    def test_the_line_about_the_person_is_removed_from_every_unsent_email(self):
        # Sir, 1 Dec: "remove that statement from all approved emails and in progress emails".
        import email_learn
        body = ("Dear Ravi Kumarc,\n\nAs Project Director at Builder c, the steel on your towers runs through your team.\n\n"
                "On high-rise projects, steel wastage typically runs 3-5%.\n\nWould a free review of one zone help?\n\nKind regards,")
        plain = "Dear Ravi Kumard,\n\nOn high-rise projects, steel wastage typically runs 3-5%.\n\nVoxel1 builds a 3D model.\n\nKind regards,"
        _, a = self.lead_with_draft("c")
        _, b = self.lead_with_draft("d")
        self.run_sql("UPDATE growth_items SET body=?, state='approved' WHERE id=?", (body, a))
        self.run_sql("UPDATE growth_items SET body=? WHERE id=?", (plain, b))
        self.run_sql("""INSERT INTO outlook_queue (id, item_id, revision, service, recipient, subject, body, timezone, state, created_at)
                        VALUES ('q1', ?, 1, 'rebar', 'r@b.example', 's', ?, 'UTC', 'queued', 'x')""", (a, body + "\n\nMirah Sen\nVoxel1"))
        self.assertEqual(email_learn.strip_openings(server), 1)
        self.assertEqual(self.run_sql("SELECT body FROM growth_items WHERE id=?", (a,))[0]["body"],
                         "Dear Ravi Kumarc,\n\nOn high-rise projects, steel wastage typically runs 3-5%.\n\nWould a free review of one zone help?\n\nKind regards,")
        self.assertNotIn("As Project Director", self.run_sql("SELECT body FROM outlook_queue WHERE id='q1'")[0]["body"])
        self.assertEqual(self.run_sql("SELECT body FROM growth_items WHERE id=?", (b,))[0]["body"], plain)  # no such line: untouched
        self.assertEqual(email_learn.strip_openings(server), 0)  # once

    def test_the_agent_finds_events_and_says_who_to_meet(self):
        # Sir, 1 Dec: "Yes, build the events ... Manually use it as a note taker?"
        import events_agent
        future = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
        search = lambda q: {"web": {"results": [{"title": "Precast Show India", "description": "Mumbai", "url": "https://precast.example"}]}}
        ask = lambda t: {"events": [{"name": "Precast Show India", "starts": future, "ends": future, "city": "Mumbai", "venue": "Bombay Exhibition Centre",
                                     "why": "Precast plant owners attend", "source": "https://precast.example"},
                                    {"name": "Old Expo", "starts": "2020-01-01", "ends": "2020-01-02", "city": "Delhi"}]}
        self.assertEqual(events_agent.find(server, search=search, ask=ask), 1)  # the past one is dropped
        self.assertEqual(events_agent.find(server, search=search, ask=ask), 0)  # once a week, never twice
        with closing(server.connect()) as db, db:
            st = events_agent.status(db, server.run)
            self.assertIn("India", st["countries"]); self.assertEqual(st["result"], "1 new")
            events_agent.search_now(db, server.run)  # Search now: the next round searches again
        self.assertEqual(events_agent.find(server, search=search, ask=ask), 0)  # it ran; nothing new this time
        with closing(server.connect()) as db:
            self.assertEqual(events_agent.status(db, server.run)["result"], "Nothing new")
        ev = self.run_sql("SELECT * FROM pb_events")[0]
        self.assertEqual((ev["status"], ev["starts_on"], ev["where_text"]), ("suggested", future, "Bombay Exhibition Centre, Mumbai, India"))
        lead_id, _ = self.lead_with_draft("m")
        self.run_sql("UPDATE leads SET city='Mumbai', country='India' WHERE id=?", (lead_id,))
        self.run_sql("UPDATE pb_events SET status='planned', plays=?", (self.code,))
        with closing(server.connect()) as db:
            e = next(x for x in playbook.snapshot(db, server.run)["events"])
        self.assertEqual([m["company"] for m in e["to_meet"]], ["Builder m"])

    def test_events_take_their_dates_from_the_web_and_are_never_doubled(self):
        # Sir, 1 Dec: Cityscape Global showed twice, one in Dubai, both with dates already past.
        search = lambda q: {"web": {"results": [{"title": "Cityscape Global 2027", "description": "17-20 November 2027, Riyadh", "url": "https://cityscape.example"}]}}
        facts = playbook.event_facts("Cityscape Global", search=search,
                                     ask=lambda t: {"starts": "2027-11-17", "ends": "2027-11-20", "city": "Riyadh", "venue": "Riyadh Exhibition Center", "source": "https://cityscape.example"})
        self.assertEqual((facts["starts"], facts["city"]), ("2027-11-17", "Riyadh"))
        past = playbook.event_facts("Cityscape Global", search=search, ask=lambda t: {"starts": "2025-11-17", "ends": "2025-11-20", "city": "Riyadh"})
        self.assertEqual(past["starts"], "")  # a past edition is not the next one
        with closing(server.connect()) as db, db:
            playbook.add_event(db, server.run, {"name": "Cityscape Global", "where": "Dubai Exhibition Centre", "starts": "2026-02-12"})
            playbook.add_event(db, server.run, {"name": "cityscape global", "where": "Riyadh", "starts": "2027-11-17", "ends": "2027-11-20"})
        rows = self.run_sql("SELECT where_text, starts_on FROM pb_events")
        self.assertEqual(rows, [{"where_text": "Riyadh", "starts_on": "2027-11-17"}])  # one event, updated; the past date never stored
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_events (name, when_text, where_text, kind, plays, who, cost, note, status, starts_on, ends_on, created_at, updated_at) "
                           "VALUES ('Cityscape Global', '', 'Dubai', 'Event', '', '', '', '', 'planned', '2026-02-12', '2026-02-12', '', '')")
            server.run(db, "DELETE FROM pb_migrations WHERE key='events_clean'")
        server.init_db()
        rows = self.run_sql("SELECT where_text, starts_on FROM pb_events")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["where_text"], "Riyadh")

    def test_the_agent_writes_the_buyers_questions_for_aeo(self):
        # Sir, 1 Dec: "AEO is not addressed at all" (the page waited for him to type questions).
        ask = lambda text: {"questions": ["Which companies do rebar detailing for precast plants in India?", "Is Voxel1 good?", "short"]}
        self.assertEqual(playbook.seed_questions(server, ask=ask), 1)  # Voxel1 and too-short ones are refused
        rows = self.run_sql("SELECT text, play FROM pb_questions")
        self.assertEqual(rows[0]["text"], "Which companies do rebar detailing for precast plants in India?")

    def test_the_agent_approves_emails_when_told(self):
        # Sir, 1 Dec: "Approve all emails". A draft still being changed as he asked waits.
        _, a = self.lead_with_draft("a1")
        _, b = self.lead_with_draft("b1")
        _, c = self.lead_with_draft("c1")
        self.run_sql("INSERT INTO pb_rewrite (item_id, state, error, at, instruction) VALUES (?, 'queued', '', ?, 'x')", (b, subject_lab.stamp()))
        self.run_sql("INSERT INTO pb_rewrite (item_id, state, error, at, instruction) VALUES (?, 'queued', '', '2026-01-01T00:00:00+00:00', 'stuck')", (c,))
        with closing(server.connect()) as db, db:
            said = playbook._apply(db, server.run, [{"type": "approve_emails"}], set())
        self.assertIn("approved 2 emails", said[0])
        self.assertIn("1 still being changed", said[0])
        states = {r["id"]: r["state"] for r in self.run_sql("SELECT id, state FROM growth_items WHERE id IN (?, ?, ?)", (a, b, c))}
        self.assertEqual(states, {a: "approved", b: "pending", c: "approved"})  # an old stuck edit never blocks

    def test_approve_all_emails_in_the_chat_works_without_the_model(self):
        # Sir, 1 Dec: the model kept answering "I can't approve emails myself". The app does it from his words.
        _, a = self.lead_with_draft("d1")
        with closing(server.connect()) as db, db:
            out = playbook.chat(db, server.run, {"text": "Approve all emails"}, [], ask=lambda *x: self.fail("the model was asked"))
        self.assertEqual(self.run_sql("SELECT state FROM growth_items WHERE id=?", (a,))[0]["state"], "approved")
        self.assertEqual(out["open"]["screen"], "emails_going")
        self.assertTrue(self.run_sql("SELECT text FROM agent_messages WHERE role='agent' ORDER BY id DESC LIMIT 1")[0]["text"].startswith("Approved 1 email"))

    def test_every_waiting_draft_is_corrected_once_at_start(self):
        lead_id, item = self.lead_with_draft("w")
        self.run_sql("UPDATE leads SET company='Keerthi Estates Pvt Ltd.' WHERE id=?", (lead_id,))
        self.run_sql("UPDATE growth_items SET title='bar bending schedules for keerthi estates pvt ltd.' WHERE id=?", (item,))
        self.run_sql("DELETE FROM pb_migrations WHERE key='subjects_sentence_case'")
        server.init_db()
        self.assertEqual(self.run_sql("SELECT title FROM growth_items WHERE id=?", (item,))[0]["title"], "Bar Bending Schedules for Keerthi Estates")

    def test_the_subject_style_rule_reaches_every_writer(self):
        # Rules › Emails › Subject style goes to the subject tests' agent and the email writers, whatever the model.
        with closing(server.connect()) as db, db:
            playbook.set_rule(db, server.run, {"key": "subject", "value": "Sentence case, never lowercase. MARKER-7"})
            self.assertIn("MARKER-7", playbook.writer_rules(db, server.run, "Email writer"))
            self.assertIn("MARKER-7", playbook.writer_rules(db, server.run, "Agent"))
            play = next(p for p in playbook.plays(db, server.run) if p["code"] == self.code)
        seen = []
        subject_lab.top_up(server, play, ask=lambda text: seen.append(text) or {"variants": []})
        self.assertIn("MARKER-7", seen[0])
        # Whatever a model returns, the saved subject is in sentence case with the short company name.
        import ai_draft
        out = ai_draft.revise_draft({"company": "Vajra Builders Pvt. Ltd.", "contact_name": "Ravi Kumar"}, "rebar", "Old", "Dear Ravi Kumar,\n\nText?\n\nKind regards,",
                                    "make the subject company specific", ask=lambda text: {"subject": "steel review for vajra builders pvt. ltd.'s 3d model",
                                                                                          "body": "Dear Ravi Kumar,\n\nText?\n\nKind regards,"})
        self.assertEqual(out["title"], "Steel review for Vajra Builders's 3D model")

    def test_the_agent_writes_lines_and_drafts_take_turns(self):
        seen = []
        def ask(text):
            seen.append(text)
            return {"variants": [{"subject": "Steel on {company}'s next tower", "angle": "their own project", "hypothesis": "Names their project."},
                                 {"subject": "3% of structural steel", "angle": "outcome", "hypothesis": "A number a director cares about."},
                                 {"subject": "FREE review!!", "angle": "spam", "hypothesis": "x"},
                                 {"subject": "how are bar bending schedules made today?", "angle": "process question", "hypothesis": "Invites a reply."}]}
        with closing(server.connect()) as db:
            play = next(p for p in playbook.plays(db, server.run) if p["code"] == self.code)
        self.assertEqual(subject_lab.top_up(server, play, ask=ask), 3)  # the spammy one is refused
        self.assertIn("Established practice", seen[0])
        self.assertIn("History of this play", seen[0])
        items = [self.lead_with_draft(n)[1] for n in range(6)]
        with closing(server.connect()) as db, db:
            self.assertEqual(subject_lab.assign(db, server.run), 6)
            self.assertEqual(subject_lab.assign(db, server.run), 0)  # each draft once
        uses = self.run_sql("SELECT variant_id, COUNT(*) AS n FROM pb_subject_use GROUP BY variant_id")
        self.assertEqual(sorted(u["n"] for u in uses), [2, 2, 2])  # fair turns
        titles = {r["title"] for r in self.run_sql(f"SELECT title FROM growth_items WHERE id IN ({','.join(map(str, items))})")}
        self.assertIn("Steel on Builder 0's next tower", titles)
        log = self.run_sql("SELECT text FROM pb_subject_log")
        self.assertEqual(len(log), 3)

    def test_judged_only_with_enough_sends_and_a_clear_loser_is_dropped(self):
        with closing(server.connect()) as db, db:
            ids = []
            for t in ("Steel on {company}'s next tower", "3% of structural steel"):
                server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, ?, 'a', 'h', 'active', ?)", (self.code, t, subject_lab.stamp()))
            ids = [v["id"] for v in subject_lab.variants(db, server.run, self.code)]
        def send(variant, n, replies):
            for k in range(n):
                lead_id, item_id = self.lead_with_draft(f"{variant}-{k}")
                with closing(server.connect()) as db, db:
                    server.run(db, "UPDATE growth_items SET state='done', title='S', updated_at='2026-12-01T00:00:00+00:00' WHERE id=?", (item_id,))
                    server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, 'S', '')", (item_id, variant, self.code))
                    if k < replies:
                        server.run(db, "INSERT INTO pb_replies (id, seller_id, lead_id, sender, received_at, kind, created_at) VALUES (?, 1, ?, 'x', '2026-12-02', 'positive', '')", (f"r{item_id}", lead_id))
        send(ids[0], 20, 6)
        send(ids[1], 20, 0)
        with closing(server.connect()) as db, db:
            self.assertEqual(subject_lab.judge(db, server.run, self.code), [])  # 20 each is not enough
        send(ids[0], 15, 4)
        send(ids[1], 15, 0)
        with closing(server.connect()) as db, db:
            changed = subject_lab.judge(db, server.run, self.code)
            self.assertIn(("dropped", ids[1]), changed)
            self.assertIn(("leader", ids[0]), changed)
            snap = subject_lab.snapshot(db, server.run)[self.code]
        winner = next(v for v in snap["variants"] if v["id"] == ids[0])
        self.assertEqual((winner["sent"], winner["replies"], winner["status"]), (35, 10, "leader"))
        self.assertTrue(any("Dropped" in x["text"] for x in snap["log"]))

    def test_a_subject_changed_by_hand_is_left_out(self):
        lead_id, item_id = self.lead_with_draft("h")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, 'Line A', 'a', 'h', 'active', ?)", (self.code, subject_lab.stamp()))
            vid = subject_lab.variants(db, server.run, self.code)[0]["id"]
            server.run(db, "INSERT INTO pb_subject_use (item_id, variant_id, play, subject, at) VALUES (?, ?, ?, 'Line A', '')", (item_id, vid, self.code))
            server.run(db, "UPDATE growth_items SET state='done', title='My own subject' WHERE id=?", (item_id,))
            self.assertEqual(subject_lab.stats(db, server.run, self.code)[vid]["sent"], 0)

    def test_the_owner_can_switch_the_tests_off(self):
        self.lead_with_draft("o")
        with closing(server.connect()) as db, db:
            server.run(db, "INSERT INTO pb_subject_variants (play, template, angle, hypothesis, status, created_at) VALUES (?, 'Line A', 'a', 'h', 'active', ?)", (self.code, subject_lab.stamp()))
            playbook.set_rule(db, server.run, {"key": "subject_tests", "on": False})
            self.assertEqual(subject_lab.assign(db, server.run), 0)


if __name__ == "__main__":
    unittest.main()

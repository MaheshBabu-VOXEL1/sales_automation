import gc
import io
import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import automation
import draft_outputs
import growth
import server
from provider_search import ProviderError

GOOD = {"title": "BIM planning considerations", "body": "Proposed scope: review requirements.\nQuestions: project timing is unknown.", "model": "test-model"}


class DraftOutputsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(server, "DB_PATH", Path(self.temp.name) / "test.db"),
                        patch.dict(os.environ, {"GEMINI_API_KEY": "test", "VOXEL1_MONTHLY_GEMINI_REQUESTS": "20"})]
        for p in self.patches:
            p.start()
        server.init_db()
        with closing(server.connect()) as db, db:
            self.lead = growth.add_company(db, server.run, {"service": "bim", "company": "Private Buyer", "email": "private@example.test", "country": "Saudi Arabia"}, server.log_event)
            server.run(db, "UPDATE leads SET ai_screened=1 WHERE id=?", (self.lead["id"],))
            self.config = {"objective": "Explain Scan-to-BIM", "start": "2026-10-01", "end": "", "search_time": "06:00", "draft_time": "09:00", "accept_budget": True,
                           "targeting": {"name": "BIM", "countries": ["Saudi Arabia"], "categories": ["engineering"]}}
            automation.save(server, db, "bim", self.config)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        gc.collect()
        self.temp.cleanup()

    def sql(self, statement, values=()):
        with closing(server.connect()) as db, db:
            cursor = server.run(db, statement, values)
            # PostgreSQL cursors for INSERT/UPDATE have no rows to iterate; SQLite's are empty.
            return [dict(r) for r in cursor] if cursor.description else []

    def room(self):
        with patch.object(draft_outputs, "generate", return_value=GOOD):
            return draft_outputs.create(server, "bim", "room", self.lead["id"])

    def test_generate_from_content_plan_preserves_record_and_checks_revision(self):
        with closing(server.connect()) as db, db:
            plan = growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": "Coordination topic", "brief": "Audience: project managers", "channel": "Instagram", "owner": "You", "label": "Authority", "due": "2026-11-01"})
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            output = draft_outputs.create(server, "bim", "instagram", item_id=plan["id"], revision=plan["revision"])
        self.assertEqual((output["id"], output["owner"], output["due"], output["label"]), (plan["id"], "You", "2026-11-01", "Authority"))
        self.assertEqual((output["title"], output["body"]), ("Coordination topic", GOOD["body"]))  # The planned topic is kept.
        self.assertEqual(output["state"], "pending")
        self.assertEqual(generate.call_args.args[2]["team_brief"], "Audience: project managers")
        with patch.object(draft_outputs, "generate") as generate:
            with self.assertRaises(growth.Conflict):
                draft_outputs.create(server, "bim", "instagram", item_id=plan["id"], revision=plan["revision"])
            generate.assert_not_called()

    def test_generated_card_plan_is_saved_with_the_caption_in_one_request(self):
        with closing(server.connect()) as db, db:
            plan = growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": "Clash detection", "brief": "Contractors", "channel": "LinkedIn"})
        graphic = {"headline": "Find clashes before site work", "points": ["Federated model checks", "Issues closed before pour"]}
        with patch.object(draft_outputs, "generate", return_value={**GOOD, "graphic": graphic}) as generate:
            output = draft_outputs.create(server, "bim", "linkedin", item_id=plan["id"], revision=plan["revision"])
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(len(self.sql("SELECT * FROM provider_usage")), 1)  # One budgeted request covers caption and card.
        meta = self.sql("SELECT graphic, reviewed FROM content_workflow WHERE item_id=?", (output["id"],))[0]
        saved = json.loads(meta["graphic"])  # The planned topic stays the headline; Gemini supplies the points.
        self.assertEqual((saved, meta["reviewed"]), ({**graphic, "headline": "Clash detection"}, 0))
        svg = draft_outputs.graphic_svg(output["title"], output["body"], saved, "bim")
        self.assertIn("<title>Clash detection</title>", svg)
        self.assertIn(">Issues closed before pour</text>", svg)
        self.assertIn(">BIM SERVICES</text>", svg)
        self.assertIn(draft_outputs.BRAND["colors"]["primary"], svg)

    def test_week_posts_get_different_formats_and_see_each_other(self):
        week = [f"2026-11-0{d}" for d in range(2, 7)]  # Monday to Friday.
        self.assertEqual(len({draft_outputs.pick_format(day)[0] for day in week}), 5)
        self.assertNotEqual(draft_outputs.pick_format("2026-11-02", 1), draft_outputs.pick_format("2026-11-02", 2))
        self.assertEqual(draft_outputs.pick_format("not a date"), draft_outputs.POST_FORMATS[0])
        with closing(server.connect()) as db, db:
            plans = [growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": f"Topic {n}", "channel": "Facebook", "due": day})
                     for n, day in enumerate(week[:3])]
            growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": "Next week", "channel": "Facebook", "due": "2026-11-09"})
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            draft_outputs.create(server, "bim", "facebook", item_id=plans[1]["id"], revision=plans[1]["revision"])
        facts, guidance = generate.call_args.args[2], generate.call_args.args[3]
        self.assertEqual(facts["other_posts_this_week"], ["Topic 0", "Topic 2"])  # Not itself, not next week.
        name, rule = draft_outputs.pick_format(week[1])
        self.assertIn(f"Post format ({name}): {rule}", guidance)
        event = self.sql("SELECT detail FROM growth_events WHERE event='ai_output_drafted'")[-1]
        self.assertEqual(json.loads(event["detail"])["post_format"], name)

    def test_post_house_style_hashtags_lists_and_short_name(self):
        tidy = draft_outputs.tidy_post
        # Inline tips (like draft 57) get their own lines; missing hashtags are filled to two.
        out = tidy("Keep schedules on track. 1. Run clash checks early. 2. Resolve MEP routes. 3. Review clearances. Share your tip.", "bim")
        self.assertIn("on track.\n\n1. Run clash checks early.\n2. Resolve MEP routes.\n3. Review clearances. Share your tip.", out)
        self.assertTrue(out.endswith("\n\n#BIM #BIMServices"))
        # The legal name (like draft 60) becomes the short name.
        self.assertIn("Voxel1 provides", tidy("Voxel1 Solutions Private Limited provides BIM support.", "bim"))
        self.assertIn("Voxel1 offers", tidy("Voxel1 Solutions Pvt. Ltd. offers training.", "training"))
        self.assertEqual(draft_outputs.short_name("Voxel1 Solutions-led"), "Voxel1 Solutions-led")  # Only the whole name.
        # Inline trailing hashtags (like draft 61) move to their own line; more than three are cut to three.
        self.assertEqual(tidy("Coordination matters. #BIMCoordination #ScanToBIM", "bim"), "Coordination matters.\n\n#BIMCoordination #ScanToBIM")
        self.assertEqual(tidy("Text\n\n#A #B #C #D #E", "bim"), "Text\n\n#A #B #C")
        self.assertEqual(tidy("Text\n\n#BIM", "bim"), "Text\n\n#BIM #BIMServices")  # No duplicate fallback tag.
        self.assertTrue(tidy("Training text.", "training").endswith("#BIMTraining #Revit"))
        # Decimals and single numbers are not treated as lists.
        self.assertEqual(tidy("A 2.5 m clearance and step 1. matters.\n\n#A #B", "bim"), "A 2.5 m clearance and step 1. matters.\n\n#A #B")

    def test_generated_social_post_is_tidied_before_saving(self):
        answer = {"title": "Voxel1 Solutions Private Limited tips", "body": "Intro. 1. One tip. 2. Two tip.",
                  "graphic": {"headline": "Voxel1 Solutions Pvt Ltd", "points": ["Point"]}}
        reply = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(answer)}]}}]}

        class Reply(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), patch.object(draft_outputs.urllib.request, "urlopen", return_value=Reply(json.dumps(reply).encode())):
            out = draft_outputs.generate("facebook", "bim", {}, "")
        self.assertEqual(out["title"], "Voxel1 tips")
        self.assertEqual(out["body"], "Intro.\n\n1. One tip.\n2. Two tip.\n\n#BIM #BIMServices")
        self.assertEqual(out["graphic"]["headline"], "Voxel1")

    def test_daily_ideas_sent_as_a_bare_list_are_accepted_but_other_drafts_are_not(self):
        posts = [{"title": "Scan to BIM basics", "brief": "Explain the steps.", "channel": "Facebook", "time": "16:00", "format": "carousel"}]
        reply = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(posts)}]}}]}

        class Reply(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), patch.object(draft_outputs.urllib.request, "urlopen", side_effect=lambda *a, **k: Reply(json.dumps(reply).encode())):
            out = draft_outputs.generate("content_rhythm", "bim", {}, "")
            self.assertEqual(json.loads(out["body"]), posts)
            with self.assertRaises(draft_outputs.DraftGenerationError):
                draft_outputs.generate("facebook", "bim", {}, "")

    def test_invalid_model_card_plan_falls_back_to_caption(self):
        self.assertIsNone(draft_outputs.valid_graphic({"headline": "", "points": ["x"]}))
        self.assertIsNone(draft_outputs.valid_graphic({"headline": "H", "points": "not a list"}))
        self.assertIsNone(draft_outputs.valid_graphic("text"))
        self.assertEqual(draft_outputs.valid_graphic({"headline": " H ", "points": ["a", 3, "b", "c", "d"]}), {"headline": "H", "points": ["a", "b", "c"]})
        svg = draft_outputs.graphic_svg("Title", "First sentence. Second one! Third? Fourth.")
        self.assertIn(">First sentence.</text>", svg)
        self.assertNotIn("Fourth", svg)

    def test_room_stays_pending_and_duplicate_reuses_without_extra_request(self):
        item = self.room()
        again = self.room()
        self.assertEqual(item["id"], again["id"])
        self.assertEqual((item["state"], item["kind"], item["channel"]), ("pending", "room", "Internal"))
        self.assertEqual(self.sql("SELECT room_notes FROM growth_leads"), [])
        self.assertEqual(len(self.sql("SELECT * FROM provider_usage")), 1)
        with closing(server.connect()) as db, db:
            with self.assertRaises(ValueError):
                draft_outputs.apply_room(db, server.run, {"item_id": item["id"], "revision": item["revision"]})

    def test_approved_room_apply_preserves_owner_and_stage_and_rejects_stale_notes(self):
        item = self.room()
        with closing(server.connect()) as db, db:
            before = growth.save_lead(db, server.run, self.lead["id"], {"service": "bim", "stage": "meeting", "owner": "Delivery head", "room_notes": "Existing manual notes"})
            item = growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]})
        self.assertEqual(self.sql("SELECT room_notes FROM growth_leads")[0]["room_notes"], "Existing manual notes")
        with self.assertRaises(growth.Conflict):
            with closing(server.connect()) as db, db:
                draft_outputs.apply_room(db, server.run, {"item_id": item["id"], "revision": item["revision"], "room_updated_at": "stale"})
        with closing(server.connect()) as db, db:
            draft_outputs.apply_room(db, server.run, {"item_id": item["id"], "revision": item["revision"], "room_updated_at": before["updated_at"]})
        room = self.sql("SELECT * FROM growth_leads")[0]
        self.assertEqual((room["stage"], room["owner"], room["room_notes"]), ("meeting", "Delivery head", GOOD["body"]))
        self.assertEqual(self.sql("SELECT state FROM growth_items")[0]["state"], "done")

    def test_public_post_never_receives_private_lead_facts(self):
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            item = draft_outputs.create(server, "bim", "linkedin")
        facts = generate.call_args.args[2]
        self.assertNotIn("Private Buyer", json.dumps(facts))
        self.assertNotIn("private@example.test", json.dumps(facts))
        self.assertEqual((item["kind"], item["channel"], item["lead_id"], item["state"]), ("content", "LinkedIn", None, "pending"))

    def test_pause_and_budget_block_before_generation(self):
        self.sql("UPDATE growth_settings SET paused=1 WHERE service='global'")
        with patch.object(draft_outputs, "generate") as generate:
            with self.assertRaises(ValueError):
                draft_outputs.create(server, "bim", "linkedin")
            generate.assert_not_called()
        self.sql("UPDATE growth_settings SET paused=0 WHERE service='global'")
        with patch.dict(os.environ, {"VOXEL1_MONTHLY_GEMINI_REQUESTS": "0"}), patch.object(draft_outputs, "generate") as generate:
            with self.assertRaises(server.BudgetBlocked):
                draft_outputs.create(server, "bim", "linkedin")
            generate.assert_not_called()

    def test_failure_counts_request_without_saving_placeholder(self):
        with patch.object(draft_outputs, "generate", side_effect=ProviderError("Unavailable")):
            with self.assertRaises(ProviderError):
                draft_outputs.create(server, "bim", "linkedin")
        self.assertEqual(len(self.sql("SELECT * FROM provider_usage")), 1)
        self.assertEqual(self.sql("SELECT * FROM growth_items"), [])

    def test_unsafe_generated_copy_is_rejected(self):
        answer = {"title": "Special offer", "body": "Get a free trial for your team."}
        response = {"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
            with self.assertRaises(ProviderError):
                draft_outputs.generate("linkedin", "bim", {}, "")

    def test_scheduled_room_and_post_drafts_run_once_without_new_discovery(self):
        config = {**self.config, "auto_rooms": True, "auto_linkedin": True, "content_targets": {"LinkedIn": 2}, "goal": 4, "quarter": "2026-Q4", "strategy": "Buyer education"}
        with closing(server.connect()) as db, db:
            automation.save(server, db, "bim", config)
        automation.claim(server, "bim", "2026-10-15", "discovery")
        automation.finish(server, "bim", "2026-10-15", "discovery", "done", {"lead_ids": []})
        instant = datetime(2026, 10, 15, 8, tzinfo=timezone.utc)
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate, patch.object(automation, "discovery") as discover:
            automation.tick(server, instant)
            automation.tick(server, instant)
            self.assertEqual(generate.call_count, 3)
            discover.assert_not_called()
        items = self.sql("SELECT kind, channel, state FROM growth_items")
        self.assertEqual(len(items), 3)
        self.assertTrue(all(i["state"] == "pending" for i in items))
        jobs = self.sql("SELECT * FROM agent_jobs WHERE job<>?", ("discovery",))
        self.assertTrue(all(j["state"] == "needs_approval" for j in jobs))

    def test_legacy_campaign_does_not_start_new_paid_outputs(self):
        automation.claim(server, "bim", "2026-10-15", "discovery")
        automation.finish(server, "bim", "2026-10-15", "discovery", "done", {"lead_ids": []})
        with patch.object(draft_outputs, "generate") as generate:
            automation.tick(server, datetime(2026, 10, 15, 8, tzinfo=timezone.utc))
            generate.assert_not_called()

    def test_room_refresh_uses_real_updates_without_looping_after_apply(self):
        day = "2026-10-15"
        item = self.room()
        with closing(server.connect()) as db, db:
            item = growth.save_item(db, server.run, item["id"], {"action": "approve", "revision": item["revision"]})
            draft_outputs.apply_room(db, server.run, {"item_id": item["id"], "revision": item["revision"], "room_updated_at": ""})
        self.assertEqual(draft_outputs.room_candidates(server, "bim", day), [])
        with closing(server.connect()) as db, db:
            growth.save_lead(db, server.run, self.lead["id"], {"service": "bim", "stage": "proposal", "owner": "Team", "room_notes": "A real scope question was recorded."})
        candidates = draft_outputs.room_candidates(server, "bim", day)
        self.assertEqual([c["id"] for c in candidates], [self.lead["id"]])
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            refreshed = draft_outputs.create(server, "bim", "room", self.lead["id"], day=day)
            self.assertEqual(generate.call_args.args[2]["recorded_stage"], "proposal")
        self.assertNotEqual(refreshed["id"], item["id"])
        self.assertEqual(self.sql("SELECT room_notes FROM growth_leads")[0]["room_notes"], "A real scope question was recorded.")


if __name__ == "__main__":
    unittest.main()

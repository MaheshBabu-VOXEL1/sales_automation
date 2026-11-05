import json
from datetime import datetime, timezone
import os
from contextlib import closing
from unittest.mock import patch

import content_rhythm
import draft_outputs
import growth
import server
import content_images
from test_draft_outputs import DraftOutputsTest, GOOD
from test_social_publish import PNG


class ContentRhythmTest(DraftOutputsTest):
    def setUp(self):
        # These tests cover the Gemini-made posts, now off by default. Set before the base setUp, removed after its tearDown.
        os.environ["VOXEL1_AI_POSTS"] = "1"
        super().setUp()

    def tearDown(self):
        super().tearDown()
        os.environ.pop("VOXEL1_AI_POSTS", None)

    def test_gemini_posts_are_off_by_default(self):
        with patch.dict(os.environ, {"VOXEL1_AI_POSTS": "", "VOXEL1_CONTENT_AUTOMATION": "1"}), patch.object(server, "PUBLIC_NO_AUTH", False), \
             patch.object(content_rhythm, "propose_week") as propose_week, patch.object(draft_outputs, "create") as create:
            item = self.propose()
            content_rhythm.prepare_approved(server)
            propose_week.assert_not_called()
            create.assert_not_called()
        self.assertEqual(self.sql("SELECT preparation FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]["preparation"], "")

    def test_uncertain_delivery_locks_edits_until_explicit_page_check(self):
        item=self.propose()
        with patch.object(draft_outputs,"generate",return_value=GOOD):
            content_rhythm.prepare_approved(server)
        item=self.sql("SELECT * FROM growth_items WHERE id=?",(item["id"],))[0]
        with closing(server.connect()) as db,db:
            item=content_rhythm.approve_final(db,server.run,item["id"],item["revision"],PNG)
            server.run(db,"UPDATE content_workflow SET publish_state='uncertain' WHERE item_id=?",(item["id"],))
        with closing(server.connect()) as db,db:
            with self.assertRaises(ValueError):
                growth.save_item(db,server.run,item["id"],{**item,"title":"Do not edit while uncertain"})
            with self.assertRaises(ValueError):
                growth.content_action(db,server.run,item["id"],{"action":"retry-publishing","revision":item["revision"]})
            growth.content_action(db,server.run,item["id"],{"action":"retry-publishing","revision":item["revision"],"confirmed_unposted":True})
        row=self.sql("SELECT publish_state FROM content_workflow WHERE item_id=?",(item["id"],))[0]
        self.assertEqual(row["publish_state"],"")

    def test_stale_image_is_discarded_if_idea_changes_during_generation(self):
        item=self.propose()
        def changed(api,output,brief,config,samples=(),edit=None,cta=""):
            with closing(server.connect()) as db,db:
                growth.save_item(db,server.run,item["id"],{**output,"title":"Revised idea"})
            return "discarded-image"
        with patch.dict(os.environ,{"GEMINI_IMAGE_MODEL":"test-image"}),patch.object(draft_outputs,"generate",return_value=GOOD),patch.object(content_images,"generate",side_effect=changed):
            content_rhythm.prepare_approved(server)
        row=self.sql("SELECT idea_approved,image_data FROM content_rhythm_posts WHERE item_id=?",(item["id"],))[0]
        self.assertEqual(row["image_data"],"")
        self.assertEqual(row["idea_approved"],0)

    def test_custom_graphic_must_finish_before_final_approval(self):
        item = self.propose()
        from test_content_images import image_bytes
        import base64
        image = content_images.normalize(image_bytes())
        def render(api,output,brief,config,samples=(),edit=None,cta=""):
            with self.assertRaises(ValueError):
                self.action(output,"approve-final")
            return image
        with patch.dict(os.environ,{"GEMINI_IMAGE_MODEL":"test-image"}),patch.object(draft_outputs,"generate",return_value=GOOD),patch.object(content_images,"generate",side_effect=render):
            content_rhythm.prepare_approved(server)
        ready = self.sql("SELECT * FROM growth_items WHERE id=?",(item["id"],))[0]
        with closing(server.connect()) as db,db:
            content_rhythm.approve_final(db,server.run,item["id"],ready["revision"],PNG)
        row = self.sql("SELECT * FROM content_rhythm_posts WHERE item_id=?",(item["id"],))[0]
        self.assertEqual(row["preparation"],"ready")
        self.assertEqual(row["approved_png"],image)

    def test_final_png_is_bound_to_revision_and_scheduled_worker(self):
        item = self.propose()
        with patch.object(draft_outputs, "generate", return_value=GOOD):
            content_rhythm.prepare_approved(server)
        item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        with closing(server.connect()) as db, db:
            approved = content_rhythm.approve_final(db, server.run, item["id"], item["revision"], PNG)
            server.run(db, "UPDATE content_workflow SET scheduled_at='2020-01-01T00:00:00+00:00' WHERE item_id=?", (item["id"],))
        self.agent(auto_publish=True)
        import social_publish
        with patch.dict(os.environ, {"VOXEL1_CONTENT_AUTOMATION":"1"}), patch.object(server,"PUBLIC_NO_AUTH",False), patch.object(social_publish,"status",return_value={"configured":True}), patch.object(social_publish,"publish_facebook") as publish:
            content_rhythm.prepare_approved(server)
            publish.assert_called_once_with(server, item["id"], approved["revision"], PNG)
        with closing(server.connect()) as db, db:
            growth.save_item(db,server.run,item["id"],{**approved,"title":"Changed after approval"})
        with patch.dict(os.environ, {"VOXEL1_CONTENT_AUTOMATION":"1"}), patch.object(server,"PUBLIC_NO_AUTH",False), patch.object(social_publish,"status",return_value={"configured":True}), patch.object(social_publish,"publish_facebook") as publish:
            content_rhythm.prepare_approved(server)
            publish.assert_not_called()

    def test_recurring_planning_requires_targets_and_private_server(self):
        with closing(server.connect()) as db,db:
            server.run(db,"UPDATE agent_campaigns SET config=? WHERE service='bim'", (json.dumps({"content_targets":{"Facebook":1}}),))
            server.run(db,"UPDATE content_rhythm_config SET config=? WHERE service='bim'", (json.dumps({**content_rhythm.DEFAULT_RHYTHM,"ideas":"00:00"}),))
        with patch.dict(os.environ,{"VOXEL1_CONTENT_AUTOMATION":"1"}), patch.object(server,"PUBLIC_NO_AUTH",False), patch.object(content_rhythm,"propose_week") as propose_week:
            content_rhythm.prepare_approved(server)
            propose_week.assert_called_once_with(server,"bim")
        with patch.dict(os.environ,{"VOXEL1_CONTENT_AUTOMATION":"1"}), patch.object(server,"PUBLIC_NO_AUTH",True), patch.object(content_rhythm,"propose_week") as propose_week:
            content_rhythm.prepare_approved(server)
            propose_week.assert_not_called()

    def test_week_proposes_each_missing_day_once_and_skips_existing(self):
        days = content_rhythm.week()
        self.assertEqual(len(days), 7)
        with closing(server.connect()) as db,db:
            server.run(db,"INSERT INTO content_rhythm_days(service,day,state) VALUES ('bim',?,'ready')", (days[0],))
            server.run(db,"INSERT INTO content_rhythm_days(service,day,state,error) VALUES ('bim',?,'failed','x')", (days[1],))
        with patch.object(content_rhythm,"proposals", return_value={"created":1}) as proposals:
            self.assertEqual(content_rhythm.propose_week(server,"bim")["created"], 5)
            self.assertEqual([c.args[2] for c in proposals.call_args_list], days[2:])
        with patch.object(content_rhythm,"proposals", return_value={"created":1}) as proposals:
            content_rhythm.propose_week(server,"bim", retry=True)  # a failed day is retried only when asked
            self.assertIn(days[1], [c.args[2] for c in proposals.call_args_list])
        with self.assertRaises(ValueError):
            content_rhythm.proposals(server,"bim","2020-01-01")

    def test_sample_screenshots_are_shrunk_kept_and_sent_to_gemini(self):
        import io
        from PIL import Image
        def shot(colour, size=(1600, 2000)):
            out = io.BytesIO(); Image.new("RGB", size, colour).save(out, format="PNG"); return out.getvalue()
        item = self.propose()
        with closing(server.connect()) as db, db:
            with self.assertRaises(ValueError):
                content_rhythm.save_samples(db, server.run, item["id"], [b"not an image"])
            with self.assertRaises(ValueError):
                content_rhythm.save_samples(db, server.run, item["id"], [shot("red")] * 4)
            content_rhythm.save_samples(db, server.run, item["id"], [shot("red"), shot("blue")], keep=True)
            own = content_rhythm.samples_for(db, server.run, item["id"], "bim")
        self.assertEqual(len(own), 2)
        import base64
        with Image.open(io.BytesIO(base64.b64decode(own[0]))) as image:
            self.assertEqual((image.format, max(image.size)), ("JPEG", 1024))
        with closing(server.connect()) as db:
            self.assertEqual(content_rhythm.snapshot(db, server.run)["style_samples"], {"bim": 2})
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            content_rhythm.prepare_approved(server)
        self.assertEqual(generate.call_args.args[4], own)
        self.assertIn(content_rhythm.SAMPLE_GUIDE, generate.call_args.args[3])
        with closing(server.connect()) as db, db:
            for _ in range(4):  # only the newest six are kept for future posts
                content_rhythm.save_samples(db, server.run, item["id"], [shot("green")], keep=True)
            self.assertEqual(server.run(db, "SELECT COUNT(*) AS n FROM content_style_samples").fetchone()["n"], 6)
            content_rhythm.clear_style_samples(db, server.run, "bim")
            self.assertEqual(server.run(db, "SELECT COUNT(*) AS n FROM content_style_samples").fetchone()["n"], 0)

    def test_samples_attach_to_a_post_made_before_the_rhythm(self):
        import io
        from PIL import Image
        out = io.BytesIO(); Image.new("RGB", (40, 40), "red").save(out, format="PNG")
        with closing(server.connect()) as db, db:
            old = growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": "Older post", "body": "Caption.",
                                                         "channel": "Instagram", "due": "2026-10-24", "due_time": "16:00"})
            self.assertIsNone(server.run(db, "SELECT item_id FROM content_rhythm_posts WHERE item_id=?", (old["id"],)).fetchone())
            self.assertEqual(content_rhythm.save_samples(db, server.run, old["id"], [out.getvalue()])["samples"], 1)

    def test_sample_upload_route_reads_the_length_prefixed_list(self):
        import io
        from PIL import Image
        out = io.BytesIO(); Image.new("RGB", (40, 40), "red").save(out, format="PNG"); png = out.getvalue()
        item = self.propose()
        body = len(png).to_bytes(4, "big") + png
        handler = object.__new__(server.Handler)
        handler.path = f"/api/growth/content/{item['id']}/samples?keep=1"
        handler.headers = {"Content-Length": str(len(body)), "Content-Type": "application/x-image-list"}
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        handler.send_response = lambda code: setattr(handler, "code", code)
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        handler.do_POST()
        self.assertEqual((handler.code, json.loads(handler.wfile.getvalue())), (200, {"samples": 1, "kept": True}))

    def agent(self, **changes):
        with closing(server.connect()) as db, db:
            revision = server.run(db, "SELECT revision FROM content_rhythm_config WHERE service='bim'").fetchone()["revision"]
            return content_rhythm.save_agent(db, server.run, "bim", {"revision": revision, "agent": {**content_rhythm.AGENT_DEFAULTS, **changes}})

    def test_agent_settings_validate_and_save_per_offering(self):
        for bad in ({"days": []}, {"mix": {"educational": 50, "capability": 30, "cta": 30}}, {"formats": []}, {"post_time": "25:00"}, {"weeks_ahead": 6}, {"goal": "Sales"}, {"image_size": "9:16"}):
            with self.assertRaises(ValueError):
                self.agent(**bad)
        saved = self.agent(days=[1, 3], post_time="10:30", weeks_ahead=1, image_size="1:1", instructions="Dark background")
        self.assertEqual(content_rhythm.agent_facts(saved["agent"])["standing_instructions"], "Dark background")
        with closing(server.connect()) as db:
            snap = content_rhythm.snapshot(db, server.run)
        self.assertEqual(snap["agents_saved"], ["bim"])
        self.assertEqual(snap["agents"]["bim"]["days"], [1, 3])
        self.assertEqual(snap["agents"]["bim"]["image_size"], "1:1")
        self.assertEqual(next(c for c in snap["config"] if c["service"] == "bim")["publish"], "10:30")
        self.assertNotIn("vitals", snap["agents_saved"])  # other offerings keep their own (default) settings
        with closing(server.connect()) as db, db, self.assertRaises(growth.Conflict):  # stale revision
            content_rhythm.save_agent(db, server.run, "bim", {"revision": saved["revision"] - 1, "agent": content_rhythm.AGENT_DEFAULTS})

    def test_agent_settings_stop_the_older_daily_posts(self):
        import rhythm_engine
        config = {"content_targets": {"LinkedIn": 1, "Instagram": 1, "Facebook": 1}}
        with patch.object(draft_outputs, "create", return_value={"id": 1}) as create:
            rhythm_engine.social(server, "bim", config, "2026-10-29")
            self.assertEqual(create.call_count, 3)  # without Agent settings the daily drafts still run
            self.agent()
            result = rhythm_engine.social(server, "bim", config, "2026-10-30")
            self.assertEqual(create.call_count, 3)
        self.assertTrue(result["no_action"])

    def test_agent_days_plan_one_post_per_posting_day(self):
        self.agent(days=[0], weeks_ahead=2, post_time="11:00", formats=["single"])
        with closing(server.connect()) as db:
            rhythm = json.loads(server.run(db, "SELECT config FROM content_rhythm_config WHERE service='bim'").fetchone()["config"])
        days = content_rhythm.plan_days(rhythm)
        self.assertEqual(len(days), 2)
        self.assertTrue(all(datetime.fromisoformat(d).weekday() == 0 for d in days))
        post = lambda title: {"title": title, "brief": "Brief", "time": "16:00", "channel": "Facebook", "format": "carousel"}
        response = {"title": "Daily rhythm", "body": json.dumps([post("One"), post("Two")]), "model": "test"}
        with patch.object(draft_outputs, "generate", return_value=response) as generate:
            self.assertEqual(content_rhythm.proposals(server, "bim", days[0])["created"], 1)
        self.assertIn("agent_settings", generate.call_args.args[2])
        row = self.sql("SELECT i.due_time, p.format FROM growth_items i JOIN content_rhythm_posts p ON p.item_id=i.id")[0]
        self.assertEqual((row["due_time"], row["format"]), ("11:00", "single"))

    def test_agent_hashtag_limit_and_inactive_agent(self):
        self.assertEqual(draft_outputs.tidy_post("Text.\n\n#A #B #C", "bim", 1), "Text.\n\n#A")
        self.assertEqual(draft_outputs.tidy_post("Text.\n\n#A #B", "bim", 0), "Text.")
        self.agent(active=False)
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE agent_campaigns SET config=? WHERE service='bim'", (json.dumps({"content_targets": {"Facebook": 1}}),))
            server.run(db, "UPDATE content_rhythm_config SET config=? WHERE service='bim'", (json.dumps({**json.loads(server.run(db, "SELECT config FROM content_rhythm_config WHERE service='bim'").fetchone()["config"]), "ideas": "00:00"}),))
        with patch.dict(os.environ, {"VOXEL1_CONTENT_AUTOMATION": "1"}), patch.object(server, "PUBLIC_NO_AUTH", False), patch.object(content_rhythm, "propose_week") as propose_week:
            content_rhythm.prepare_approved(server)
            propose_week.assert_not_called()

    def test_auto_publish_off_holds_approved_posts(self):
        item = self.propose()
        with patch.object(draft_outputs, "generate", return_value=GOOD):
            content_rhythm.prepare_approved(server)
        item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        with closing(server.connect()) as db, db:
            content_rhythm.approve_final(db, server.run, item["id"], item["revision"], PNG)
            server.run(db, "UPDATE content_workflow SET scheduled_at='2020-01-01T00:00:00+00:00' WHERE item_id=?", (item["id"],))
            config = json.loads(server.run(db, "SELECT config FROM content_rhythm_config WHERE service='bim'").fetchone()["config"])
            config.pop("agent", None)  # never saved Agent settings: held like the default (auto-publish off)
            server.run(db, "UPDATE content_rhythm_config SET config=? WHERE service='bim'", (json.dumps(config),))
        import social_publish
        with patch.dict(os.environ, {"VOXEL1_CONTENT_AUTOMATION": "1"}), patch.object(server, "PUBLIC_NO_AUTH", False), patch.object(social_publish, "status", return_value={"configured": True}), patch.object(social_publish, "publish_facebook") as publish:
            content_rhythm.prepare_approved(server)
            publish.assert_not_called()
            self.agent(auto_publish=False)
            content_rhythm.prepare_approved(server)
            publish.assert_not_called()
            self.agent(auto_publish=True)
            content_rhythm.prepare_approved(server)
            publish.assert_called_once()

    def test_posts_beyond_channel_targets_are_dropped_not_the_whole_day(self):
        with closing(server.connect()) as db,db:
            server.run(db,"UPDATE agent_campaigns SET config=? WHERE service='bim'", (json.dumps({"content_targets":{"Facebook":1}}),))
        post = lambda title, channel: {"title": title, "brief": "Brief", "time": "16:00", "channel": channel}
        response = {"title": "Daily rhythm", "body": json.dumps([post("First", "Facebook"), post("Second", "Facebook"), post("Other", "LinkedIn")]), "model": "test"}
        with patch.object(draft_outputs, "generate", return_value=response):
            self.assertEqual(content_rhythm.proposals(server, "bim")["created"], 1)
        self.assertEqual([r["title"] for r in self.sql("SELECT title FROM growth_items WHERE kind='content'")], ["First"])
        only_other = {**response, "body": json.dumps([post("Other", "LinkedIn")])}
        with patch.object(draft_outputs, "generate", return_value=only_other), self.assertRaises(ValueError):
            content_rhythm.proposals(server, "bim", content_rhythm.week()[1])

    def test_graphic_layouts_are_distinct_and_do_not_change_caption(self):
        graphic = {"headline":"Review the model", "points":["Define requirements","Check coordination"]}
        standard = draft_outputs.graphic_svg("Title","Caption",graphic)
        blueprint = draft_outputs.graphic_svg("Title","Caption",{**graphic,"layout":"Blueprint"})
        editorial = draft_outputs.graphic_svg("Title","Caption",{**graphic,"layout":"Editorial"})
        self.assertIn('id="grid"',blueprint)
        self.assertIn('<circle',editorial)
        self.assertNotEqual(standard,blueprint)
        self.assertNotEqual(standard,editorial)

    def test_uncertain_posts_are_not_republished(self):
        import social_publish
        item = self.propose()
        with patch.object(draft_outputs,"generate",return_value=GOOD):
            content_rhythm.prepare_approved(server)
        item = self.sql("SELECT * FROM growth_items WHERE id=?",(item["id"],))[0]
        with closing(server.connect()) as db,db:
            content_rhythm.approve_final(db,server.run,item["id"],item["revision"],PNG)
            server.run(db,"UPDATE content_workflow SET publish_state='uncertain',scheduled_at='2020-01-01T00:00:00+00:00' WHERE item_id=?",(item["id"],))
        with patch.dict(os.environ,{"VOXEL1_CONTENT_AUTOMATION":"1"}),patch.object(server,"PUBLIC_NO_AUTH",False),patch.object(social_publish,"status",return_value={"configured":True}),patch.object(social_publish,"publish_facebook") as publish:
            content_rhythm.prepare_approved(server)
            publish.assert_not_called()

    def test_edit_rhythm_persists_and_rejects_stale_or_invalid_times(self):
        with closing(server.connect()) as db, db:
            config = content_rhythm.snapshot(db, server.run)["config"]
            current = next(c for c in config if c["service"] == "bim")
            changed = content_rhythm.save_rhythm(db, server.run, "bim", {**current, "publish": "15:30"})
        self.assertEqual(changed["publish"], "15:30")
        with closing(server.connect()) as db, db:
            with self.assertRaises(growth.Conflict):
                content_rhythm.save_rhythm(db, server.run, "bim", current)
            with self.assertRaises(ValueError):
                content_rhythm.save_rhythm(db, server.run, "bim", {**changed, "graphics": "08:00"})
            saved = next(c for c in content_rhythm.snapshot(db, server.run)["config"] if c["service"] == "bim")
        self.assertEqual(saved["publish"], "15:30")
        self.assertEqual(saved["graphics"], "10:00")

    def propose(self):
        response = {"title": "Daily rhythm", "body": json.dumps([
            {"title": "Coordination checklist", "brief": "Explain model coordination to project managers", "time": "16:00", "channel": "Facebook"}
        ]), "model": "test"}
        with patch.object(draft_outputs, "generate", return_value=response):
            content_rhythm.proposals(server, "bim")
        return self.sql("SELECT * FROM growth_items WHERE kind='content'")[0]

    def action(self, item, action):
        with closing(server.connect()) as db, db:
            return growth.content_action(db, server.run, item["id"], {"action": action, "revision": item["revision"]})

    def test_make_new_posts_replaces_a_days_rejected_post(self):
        # Sir rejected every post, then Make new posts made nothing: the days still counted as done.
        self.agent(days=list(range(7)), weeks_ahead=1)
        item = self.propose()
        response = {"title": "Daily rhythm", "body": json.dumps([
            {"title": "Clash detection basics", "brief": "Explain clash detection", "time": "16:00", "channel": "Facebook"}]), "model": "test"}
        with patch.object(draft_outputs, "generate", return_value=response):
            content_rhythm.propose_week(server, "bim", retry=True)
            before = {r["due"] for r in self.sql("SELECT due FROM growth_items WHERE kind='content' AND state='pending'")}
            self.assertIn(item["due"], before)
            count = len(self.sql("SELECT id FROM growth_items WHERE kind='content'"))
            self.assertEqual(content_rhythm.propose_week(server, "bim", retry=True)["created"], 0)  # a day with a live post is left alone
            item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
            with closing(server.connect()) as db, db:
                growth.save_item(db, server.run, item["id"], {"action": "reject", "revision": item["revision"]})
            self.assertEqual(content_rhythm.propose_week(server, "bim", retry=True)["created"], 1)
        fresh = self.sql("SELECT * FROM growth_items WHERE kind='content' AND state='pending' AND due=?", (item["due"],))
        self.assertEqual([r["title"] for r in fresh], ["Clash detection basics"])
        self.assertEqual(len(self.sql("SELECT id FROM growth_items WHERE kind='content'")), count + 1)

    def test_every_offering_can_make_posts(self):
        # VITALS had no settings row, so Make new posts crashed and saved nothing.
        response = {"title": "Daily rhythm", "body": json.dumps([
            {"title": "Clinic data in one place", "brief": "Explain VITALS", "time": "16:00", "channel": "Facebook"}]), "model": "test"}
        for service in growth.SERVICES:
            with patch.object(draft_outputs, "generate", return_value=response):
                self.assertEqual(content_rhythm.proposals(server, service)["created"], 1, service)

    def test_one_approval_after_the_post_is_made(self):
        # Sir: approve once, after the image. A new idea is prepared straight away.
        item = self.propose()
        with self.assertRaises(ValueError):
            self.action(item, "approve-final")
        with self.assertRaises(ValueError):
            self.action(item, "approve-idea")
        with patch.object(draft_outputs, "generate", return_value=GOOD) as generate:
            content_rhythm.prepare_approved(server)
            content_rhythm.prepare_approved(server)
            self.assertEqual(generate.call_count, 1)
        ready = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        result = self.action(ready, "approve-final")
        self.assertEqual(result["state"], "approved")
        workflow = self.sql("SELECT * FROM content_workflow WHERE item_id=?", (item["id"],))[0]
        self.assertTrue(workflow["scheduled_at"])
        self.assertFalse(workflow["published_at"])
        with closing(server.connect()) as db:
            self.assertFalse(content_rhythm.snapshot(db, server.run)["delivery_enabled"])

    def test_change_note_edits_the_made_image(self):
        # Sir: a change note changes only what it asks, so the remake gets the image the post had.
        item = self.propose()
        calls = []
        def render(api, output, brief, config, samples=(), edit=None, cta=""):
            calls.append(edit)
            return f"image-{len(calls)}"
        with patch.dict(os.environ, {"GEMINI_IMAGE_MODEL": "test-image", "GEMINI_API_KEY": "key"}), patch.object(draft_outputs, "generate", return_value=GOOD), patch.object(content_images, "generate", side_effect=render):
            content_rhythm.prepare_approved(server)
            item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
            with closing(server.connect()) as db, db:
                content_rhythm.request_changes(db, server.run, item["id"], {"revision": item["revision"], "note": "Lighter background"})
            content_rhythm.prepare_approved(server)
        self.assertEqual(calls, [None, ("image-1", "Lighter background")])
        row = self.sql("SELECT image_data, edit_image, edit_note FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]
        self.assertEqual((row["image_data"], row["edit_image"], row["edit_note"]), ("image-2", "", ""))

    def test_carousel_slides_are_ai_images_made_from_the_cover(self):
        # Sir: the same background on every slide, so slides 2 onwards are made from the finished cover.
        import base64
        item = self.propose()
        self.sql("UPDATE content_rhythm_posts SET format='carousel' WHERE item_id=?", (item["id"],))
        cover, slide = base64.b64encode(PNG).decode(), base64.b64encode(PNG[:-1] + b"").decode()
        with patch.dict(os.environ, {"GEMINI_IMAGE_MODEL": "test-image", "GEMINI_API_KEY": "key"}), patch.object(draft_outputs, "generate", return_value=GOOD),                 patch.object(content_images, "generate", return_value=cover), patch.object(content_images, "background_plate", return_value="plate") as plate,                 patch.object(content_images, "generate_slide", return_value=slide) as make_slide:
            content_rhythm.prepare_approved(server)
        with closing(server.connect()) as db:
            count = content_rhythm.slide_count(db, server.run, item["id"])
        self.assertEqual(make_slide.call_count, count - 1)
        plate.assert_called_once()  # one text-free background from the cover, shared by every slide
        self.assertEqual(plate.call_args.args[1], cover)
        self.assertEqual((make_slide.call_args_list[0].args[1], make_slide.call_args_list[0].kwargs["background"]), (cover, "plate"))
        row = self.sql("SELECT slide_images FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]
        self.assertEqual(json.loads(row["slide_images"]), [slide] * (count - 1))
        ready = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        with closing(server.connect()) as db, db:  # the browser's copies are replaced by the server-owned AI slides
            content_rhythm.approve_final(db, server.run, item["id"], ready["revision"], [PNG] * count)
        approved = self.sql("SELECT approved_slides FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]
        self.assertEqual(json.loads(approved["approved_slides"]), [slide] * (count - 1))
        with closing(server.connect()) as db, db:
            growth.content_action(db, server.run, item["id"], {"action": "unapprove", "revision": ready["revision"] + 1})
        ready = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        with closing(server.connect()) as db, db:  # a change note clears the slides, so they are made again from the new cover
            content_rhythm.request_changes(db, server.run, item["id"], {"revision": ready["revision"], "note": "Same background on all slides"})
        self.assertEqual(self.sql("SELECT slide_images FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]["slide_images"], "")

    def test_instruction_check_fixes_the_image_or_flags_the_post(self):
        # Sir: the Instructions box must be followed. A missed image rule gets one fix; anything still missed is shown on the post.
        self.agent(instructions="Dark background")
        for checks, warning in (([[{"rule": "Dark background", "applies_to": "image"}], []], ""),
                                ([[{"rule": "Dark background", "applies_to": "image"}], [{"rule": "Dark background", "applies_to": "image"}]], "Not followed: Dark background")):
            self.sql("DELETE FROM content_rhythm_posts"); self.sql("DELETE FROM content_workflow"); self.sql("DELETE FROM growth_items")
            self.sql("DELETE FROM content_rhythm_days")
            item = self.propose()
            with patch.dict(os.environ, {"GEMINI_IMAGE_MODEL": "test-image", "GEMINI_API_KEY": "key"}), patch.object(draft_outputs, "generate", return_value=GOOD),                     patch.object(content_images, "generate", side_effect=["first", "fixed"]) as make, patch.object(content_images, "check_rules", side_effect=checks):
                content_rhythm.prepare_approved(server)
            self.assertEqual(make.call_args_list[1].kwargs["edit"], ("first", "Follow these rules the image missed, even if that means replacing its pictures or background completely: Dark background"))
            row = self.sql("SELECT image_data, rule_warning FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]
            self.assertEqual((row["image_data"], row["rule_warning"]), ("fixed", warning))

    def test_instruction_on_format_turns_the_post_into_a_carousel(self):
        # Sir: "use carousel style to show each step". Only the image is checked, so a format rule switches the post, not the picture.
        self.agent(instructions="Use a carousel to show steps")
        item = self.propose()
        self.sql("UPDATE content_rhythm_posts SET format='single'")
        missed = [{"rule": "Use a carousel to show steps", "applies_to": "format"}]
        with patch.dict(os.environ, {"GEMINI_IMAGE_MODEL": "test-image", "GEMINI_API_KEY": "key"}), patch.object(draft_outputs, "generate", return_value=GOOD), \
                patch.object(content_images, "generate", return_value="cover") as make, patch.object(content_images, "check_rules", return_value=missed) as check, \
                patch.object(content_images, "background_plate", return_value="plate"), patch.object(content_images, "generate_slide", return_value="slide"):
            content_rhythm.prepare_approved(server)
        self.assertEqual(make.call_count, 1)  # no image redo for a format rule
        self.assertEqual(check.call_args.args[4], "single")
        row = self.sql("SELECT format, slide_images, rule_warning FROM content_rhythm_posts WHERE item_id=?", (item["id"],))[0]
        self.assertEqual(row["format"], "carousel")
        self.assertTrue(json.loads(row["slide_images"]))
        self.assertEqual(row["rule_warning"], "")

    def test_single_images_carry_the_cta_when_instructions_ask(self):
        # Sir: "For single card styles use single CTA text like contact to enroll, or try your first challenge".
        agent = {**content_rhythm.AGENT_DEFAULTS, "cta": "Try your first challenge", "instructions": "For single card styles use single CTA text"}
        self.assertEqual(content_rhythm.call_to_action({"agent": agent}, "single"), "Try your first challenge")
        self.assertEqual(content_rhythm.call_to_action({"agent": agent}, "carousel"), "")
        self.assertEqual(content_rhythm.call_to_action({"agent": {**agent, "instructions": "Dark background"}}, "single"), "")
        self.assertEqual(content_rhythm.call_to_action({}, "single"), "")

    def test_edit_invalidates_both_approvals(self):
        item = self.propose()
        with patch.object(draft_outputs, "generate", return_value=GOOD):
            content_rhythm.prepare_approved(server)
        item = self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]
        item = self.action(item, "approve-final")
        with closing(server.connect()) as db, db:
            growth.save_item(db, server.run, item["id"], {**item, "title": "Changed topic"})
        self.assertEqual(self.sql("SELECT idea_approved FROM content_rhythm_posts")[0]["idea_approved"], 0)
        self.assertEqual(self.sql("SELECT scheduled_at FROM content_workflow")[0]["scheduled_at"], "")

    def test_failed_generation_has_no_automatic_paid_retry(self):
        item = self.propose()
        with patch.object(draft_outputs, "generate", side_effect=RuntimeError("fixture error")) as generate:
            content_rhythm.prepare_approved(server)
            content_rhythm.prepare_approved(server)
            self.assertEqual(generate.call_count, 1)
        self.assertEqual(self.sql("SELECT preparation FROM content_rhythm_posts")[0]["preparation"], "failed")

    def test_duplicate_proposals_and_pause_do_not_spend(self):
        self.propose()
        with patch.object(draft_outputs, "generate") as generate:
            with self.assertRaises(ValueError):
                content_rhythm.proposals(server, "bim")
            generate.assert_not_called()
        with closing(server.connect()) as db, db:
            growth.save_settings(db, server.run, "training", {"paused": True})
        with patch.object(draft_outputs, "generate") as generate:
            with self.assertRaises(ValueError):
                content_rhythm.proposals(server, "training")
            generate.assert_not_called()

    def test_invalid_proposal_rolls_back_whole_day(self):
        bad = {"title": "Daily rhythm", "body": json.dumps([
            {"title": "First", "brief": "Good", "time": "16:00", "channel": "Facebook"},
            {"title": "Second", "brief": "Bad", "time": "25:00", "channel": "Facebook"}
        ])}
        with patch.object(draft_outputs, "generate", return_value=bad):
            with self.assertRaises(ValueError):
                content_rhythm.proposals(server, "bim")
        self.assertEqual(self.sql("SELECT * FROM growth_items WHERE kind='content'"), [])
        self.assertEqual(self.sql("SELECT state FROM content_rhythm_days")[0]["state"], "failed")

    def legacy_post(self, due="2026-01-05"):
        """A captioned post saved before the rhythm existed, with no content_rhythm_posts row."""
        with closing(server.connect()) as db, db:
            item = growth.save_item(db, server.run, None, {"service": "bim", "kind": "content", "title": "Older post", "brief": "Older idea",
                "channel": "Facebook", "label": "Education", "due": due, "due_time": "16:00"})
            server.run(db, "UPDATE growth_items SET body='Older caption', revision=revision+1 WHERE id=?", (item["id"],))
        return self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0]

    def test_older_post_is_adopted_and_never_scheduled_in_the_past(self):
        item = self.legacy_post()
        with closing(server.connect()) as db, db:
            approved = content_rhythm.approve_final(db, server.run, item["id"], item["revision"], PNG)
        self.assertEqual(approved["state"], "approved")
        self.assertEqual(self.sql("SELECT idea_approved, preparation FROM content_rhythm_posts")[0], {"idea_approved": 1, "preparation": "ready"})
        scheduled = self.sql("SELECT scheduled_at FROM content_workflow WHERE item_id=?", (item["id"],))[0]["scheduled_at"]
        self.assertGreater(datetime.fromisoformat(scheduled), datetime.now(timezone.utc))

    def test_changes_on_an_older_post_send_it_back_to_the_worker(self):
        item = self.legacy_post()
        with closing(server.connect()) as db, db:
            growth.content_action(db, server.run, item["id"], {"action": "request-changes", "revision": item["revision"], "note": "Shorter"})
        self.assertEqual(self.sql("SELECT body FROM growth_items WHERE id=?", (item["id"],))[0]["body"], "")
        self.assertEqual(self.sql("SELECT idea_approved, preparation FROM content_rhythm_posts")[0], {"idea_approved": 1, "preparation": ""})

    def test_older_approved_post_can_be_taken_back(self):
        item = self.legacy_post()
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE growth_items SET state='approved' WHERE id=?", (item["id"],))
        back = self.action(self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0], "unapprove")
        self.assertEqual(back["state"], "pending")
        self.assertEqual(self.sql("SELECT preparation FROM content_rhythm_posts")[0]["preparation"], "ready")

    def test_unapprove_keeps_the_post_ready_and_clears_the_schedule(self):
        item = self.legacy_post()
        with closing(server.connect()) as db, db:
            approved = content_rhythm.approve_final(db, server.run, item["id"], item["revision"], PNG)
        back = self.action(approved, "unapprove")
        self.assertEqual(back["state"], "pending")
        self.assertEqual(self.sql("SELECT scheduled_at, reviewed FROM content_workflow WHERE item_id=?", (item["id"],))[0], {"scheduled_at": "", "reviewed": 0})
        self.assertEqual(self.sql("SELECT preparation, approved_png FROM content_rhythm_posts")[0], {"preparation": "ready", "approved_png": ""})
        with closing(server.connect()) as db, db:
            server.run(db, "UPDATE growth_items SET state='approved' WHERE id=?", (item["id"],))
            server.run(db, "UPDATE content_workflow SET publish_state='uncertain' WHERE item_id=?", (item["id"],))
        with self.assertRaises(ValueError):
            self.action(self.sql("SELECT * FROM growth_items WHERE id=?", (item["id"],))[0], "unapprove")

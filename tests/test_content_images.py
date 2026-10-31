import base64
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
import content_images


def image_bytes():
    out = io.BytesIO()
    Image.new("RGB", (512, 512), "#0b2545").save(out, format="PNG")
    return out.getvalue()


class ImageGenerationTest(unittest.TestCase):
    def test_budgeted_response_is_normalized_and_contains_only_content(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"private-test-key","GEMINI_IMAGE_MODEL":"test-image-model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            encoded = content_images.generate(api,{"title":"BIM model review","body":"Review requirements."},"A clear diagram.",{"image_quality":"1K"})
        api.reserve_ai_draft.assert_called_once_with(operation="content_image")
        request = network.call_args.args[0]
        payload = json.loads(request.data)
        self.assertIn("BIM model review",payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(payload["generationConfig"]["imageConfig"]["aspectRatio"],"4:5")
        with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
            self.assertEqual(image.size,(1080,1350))

    def test_agent_image_size_sets_the_shape(self):
        api = SimpleNamespace(reserve_ai_draft=Mock())
        for choice, ratio, size in (("1:1", "1:1", (1080, 1080)), ("1.91:1", "16:9", (1200, 628))):
            response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
                "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
            with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
                encoded = content_images.generate(api,{"title":"T","body":"C"},"Brief",{"agent":{"image_size":choice}})
            payload = json.loads(network.call_args.args[0].data)
            self.assertEqual(payload["generationConfig"]["imageConfig"]["aspectRatio"],ratio)
            self.assertIn(content_images.SIZES[choice][2],payload["contents"][0]["parts"][0]["text"])
            with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
                self.assertEqual(image.size,size)
                self.assertEqual(image.getpixel((0,0)),(11,37,69))  # padding takes the graphic's colour, not white

    def test_prompt_uses_saved_graphic_plan_and_style_direction(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        plan = {"headline":"Scan to BIM in 3 steps","points":["Scan the site","Clean the point cloud","Model in Revit"]}
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate(api,{"title":"Idea title","body":"Caption","graphic":plan},"Brief",{"graphic_style":"Editorial illustration"})
        text = json.loads(network.call_args.args[0].data)["contents"][0]["parts"][0]["text"]
        self.assertIn("Scan to BIM in 3 steps",text)
        self.assertIn("Clean the point cloud",text)
        self.assertIn(content_images.STYLE_DIRECTION["Editorial illustration"],text)
        self.assertNotIn(content_images.SAMPLE_GUIDE,text)
        self.assertIn("never a grid",text)  # a carousel brief must not become all slides in one image
        self.assertNotIn("call_to_action",text)  # no CTA line unless sir's Instructions ask for one
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate(api,{"title":"Idea title","body":"Caption","graphic":plan},"Brief",{},cta="Try your first challenge")
        text = json.loads(network.call_args.args[0].data)["contents"][0]["parts"][0]["text"]
        self.assertIn('"Try your first challenge"',text.split("FINAL CHECK")[1])  # the CTA is one of the allowed words

    def test_sample_screenshots_go_with_the_image_request(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate(api,{"title":"T","body":"C"},"Brief",{},["c2FtcGxl"])
        parts = json.loads(network.call_args.args[0].data)["contents"][0]["parts"]
        # The samples come first and lead the design: the house style and palette are left out.
        self.assertEqual(parts[0],{"inline_data":{"mime_type":"image/jpeg","data":"c2FtcGxl"}})
        self.assertIn(content_images.SAMPLE_GUIDE,parts[1]["text"])
        self.assertNotIn(content_images.STYLE_DIRECTION["Architectural diagram"],parts[1]["text"])
        self.assertNotIn("deep navy",parts[1]["text"])

    def test_change_note_sends_the_current_image_to_edit(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate(api,{"title":"T","body":"C"},"Brief",{},["c2FtcGxl"],edit=("Y3VycmVudA==","Lighter background"))
        parts = json.loads(network.call_args.args[0].data)["contents"][0]["parts"]
        self.assertEqual(parts[0],{"inline_data":{"mime_type":"image/png","data":"Y3VycmVudA=="}})  # the graphic being edited comes first
        self.assertEqual(parts[1]["inline_data"]["data"],"c2FtcGxl")
        self.assertIn(content_images.EDIT_GUIDE,parts[2]["text"])
        self.assertIn('"change_request": "Lighter background"',parts[2]["text"])
        self.assertNotIn(content_images.STYLE_DIRECTION["Architectural diagram"],parts[2]["text"])

    def test_real_logo_is_placed_top_right_and_gemini_draws_none(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            encoded = content_images.generate(api,{"title":"T","body":"C"},"Brief",{})
        text = json.loads(network.call_args.args[0].data)["contents"][0]["parts"][0]["text"]
        self.assertIn(content_images.LOGO_SPACE,text)
        self.assertIn("do NOT draw any logo",text)
        with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
            self.assertGreater(min(image.getpixel((image.width-60,60))),230)  # the white logo badge sits on the navy test image
            self.assertEqual(image.getpixel((60,image.height-60)),(11,37,69))

    def test_logo_stays_top_right_unless_a_note_moves_or_resizes_it(self):
        place = content_images.logo_placement
        self.assertEqual(place(""), ("top-right", 1.0, "white"))
        self.assertEqual(place("Brief\n\nChange requested: Lighter background, crane on the right"), ("top-right", 1.0, "white"))  # not about the logo
        self.assertEqual(place("Change requested: put the logo bottom-left"), ("bottom-left", 1.0, "white"))
        self.assertEqual(place("Change requested: logo at the bottom\n\nChange requested: make the logo bigger"), ("bottom-right", 1.3, "white"))
        self.assertEqual(place("Change requested: change the logo of voxel1 with black background"), ("top-right", 1.0, "dark"))
        self.assertEqual(place("Change requested: logo on a blue background"), ("top-right", 1.0, content_images.COLOURS["blue"]))
        self.assertEqual(place("Change requested: logo with black background\n\nChange requested: voxel1 logo background matches the background colour of image"), ("top-right", 1.0, "match"))
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network, patch.object(content_images,"logo_settings",lambda api,brief: content_images.logo_placement(brief)):
            encoded = content_images.generate(api,{"title":"T","body":"C"},"Brief\n\nChange requested: logo bottom left",{})
        self.assertIn(content_images.logo_space("bottom-left"),json.loads(network.call_args.args[0].data)["contents"][0]["parts"][0]["text"])
        with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
            self.assertGreater(min(image.getpixel((60,image.height-60))),230)  # badge bottom left
            self.assertEqual(image.getpixel((image.width-60,60)),(11,37,69))  # top right left alone
        with Image.open(io.BytesIO(image_bytes())) as plain:
            dark = content_images.add_logo(plain.convert("RGB"), "top-right", 1.0, "dark")
        margin, pad = round(dark.width * 0.04), round(dark.width * 0.24 * 0.07)
        self.assertLess(max(dark.getpixel((dark.width - margin - pad // 2, margin + 2 * pad))),40)  # black badge from the note
        with Image.open(io.BytesIO(image_bytes())) as plain:
            matched = content_images.add_logo(plain.convert("RGB"), "top-right", 1.0, "match")
        self.assertEqual(matched.getpixel((matched.width - margin - pad // 2, margin + 2 * pad)),(11,37,69))  # badge in the image's own colour

    def test_any_logo_wording_is_read_by_gemini_once(self):
        # Sir writes logo requests in his own words; Gemini turns them into the place, size and badge the app draws.
        answer = {"corner": "bottom-left", "scale": 1.3, "badge": "match"}
        reply = lambda: io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        brief = "Brief\n\nChange requested: Dark background. The voxel1 logo background should blend with the picture, a bit bigger, lower left"
        content_images._LOGO_READ.clear()
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key"}), patch.object(content_images.urllib.request,"urlopen",side_effect=lambda *a, **k: reply()) as network:
            self.assertEqual(content_images.logo_settings(api, brief), ("bottom-left", 1.3, "match"))
            self.assertEqual(content_images.logo_settings(api, brief), ("bottom-left", 1.3, "match"))  # slides reuse the reading
        self.assertEqual(network.call_count, 1)
        self.assertNotIn("Dark background", network.call_args.args[0].data.decode())  # only the logo sentences are sent
        api.reserve_ai_draft.assert_called_once_with(operation="logo_note")
        self.assertEqual(content_images.logo_settings(api, "Brief"), ("top-right", 1.0, "white"))  # no logo note, no request
        content_images._LOGO_READ.clear()
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key"}), patch.object(content_images.urllib.request,"urlopen",side_effect=OSError("down")):
            self.assertEqual(content_images.logo_settings(api, "Change requested: logo with black background"), ("top-right", 1.0, "dark"))  # keyword fallback
        with Image.open(io.BytesIO(image_bytes())) as plain:
            red = content_images.add_logo(plain.convert("RGB"), "top-right", 1.0, "#cc0000")
        margin, pad = round(red.width * 0.04), round(red.width * 0.24 * 0.07)
        self.assertEqual(red.getpixel((red.width - margin - pad // 2, margin + 2 * pad)), (204, 0, 0))  # any colour sir names

    def test_carousel_slide_is_made_from_the_cover(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate_slide(api,"Y292ZXI=",{"title":"T","body":"C","graphic":{"headline":"Scan to BIM"}},3,
                                          ["1. Scan the site ✓","2. Clean the point cloud ✓","3. Model in Revit"],"Brief",{},"Same background")
        api.reserve_ai_draft.assert_called_once_with(operation="content_image")
        parts = json.loads(network.call_args.args[0].data)["contents"][0]["parts"]
        self.assertEqual(parts[0],{"inline_data":{"mime_type":"image/png","data":"Y292ZXI="}})  # the cover is the template
        self.assertIn("slide 3 of 4",parts[1]["text"])
        self.assertIn('"point": "Clean the point cloud"',parts[1]["text"])  # list number and tick dropped; the slide has "02"
        self.assertIn('"number": "02"',parts[1]["text"])
        self.assertIn('"change_request": "Same background"',parts[1]["text"])
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            content_images.generate_slide(api,"Y292ZXI=",{"title":"T","body":"C"},2,["Scan","Clean"],"Brief",{},background="cGxhdGU=")
        parts = json.loads(network.call_args.args[0].data)["contents"][0]["parts"]
        self.assertEqual([p["inline_data"]["data"] for p in parts[:2]],["cGxhdGU=","Y292ZXI="])  # background first, cover as font reference

    def test_background_plate_removes_all_text_and_gets_no_logo(self):
        response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network:
            plate = content_images.background_plate(api,"Y292ZXI=",{})
        self.assertIn("remove ALL text",json.loads(network.call_args.args[0].data)["contents"][0]["parts"][1]["text"])
        with Image.open(io.BytesIO(base64.b64decode(plate))) as image:
            self.assertEqual(image.getpixel((image.width-60,60)),(11,37,69))  # no logo badge on the background

    def test_standing_instructions_reach_every_image_and_can_place_the_logo(self):
        # Sir: one box in Agent settings for rules like "dark background", followed by every image.
        config = {"agent": {"instructions": "Dark background. Never squeeze the logo. Logo bottom left."}}
        api = SimpleNamespace(reserve_ai_draft=Mock())
        for call in ("cover", "slide"):
            response = io.BytesIO(json.dumps({"candidates":[{"content":{"parts":[{"inlineData":{
                "mimeType":"image/png", "data":base64.b64encode(image_bytes()).decode()}}]}}]}).encode())
            with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}), patch.object(content_images.urllib.request,"urlopen",return_value=response) as network, patch.object(content_images,"logo_settings",lambda api,brief: content_images.logo_placement(brief)):
                if call == "cover":
                    encoded = content_images.generate(api,{"title":"T","body":"C"},"Brief",config)
                else:
                    encoded = content_images.generate_slide(api,"Y292ZXI=",{"title":"T","body":"C"},2,["Scan","Clean"],"Brief",config)
            text = json.loads(network.call_args.args[0].data)["contents"][0]["parts"][-1]["text"]
            self.assertIn("Dark background. Never squeeze the logo.",text)
            self.assertIn(content_images.logo_space("bottom-left"),text)
            with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
                self.assertGreater(min(image.getpixel((60,image.height-60))),230)  # logo badge bottom left, from the instructions
        self.assertEqual(content_images.standing({}), "")

    def test_rule_check_reports_missed_rules_and_never_blocks(self):
        answer = {"rules": [{"rule": "Dark background", "applies_to": "image", "followed": False},
                            {"rule": "Short caption", "applies_to": "caption", "followed": True}]}
        reply = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}).encode())
        api = SimpleNamespace(reserve_ai_draft=Mock())
        config = {"agent": {"instructions": "Dark background. Short caption."}}
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key"}), patch.object(content_images.urllib.request,"urlopen",return_value=reply) as network:
            missed = content_images.check_rules(api,"aW1n","Caption",config)
        self.assertEqual(missed,[{"rule":"Dark background","applies_to":"image"}])
        parts = json.loads(network.call_args.args[0].data)["contents"][0]["parts"]
        self.assertEqual(parts[0]["inline_data"]["data"],"aW1n")  # Gemini looks at the finished image
        self.assertIn("a single image, not a carousel", parts[1]["text"])  # format rules are judged on the post's format
        api.reserve_ai_draft.assert_called_once_with(operation="content_check")
        self.assertIsNone(content_images.check_rules(api,"aW1n","Caption",{}))  # no instructions, no check
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key"}), patch.object(content_images.urllib.request,"urlopen",side_effect=OSError("down")):
            self.assertIsNone(content_images.check_rules(api,"aW1n","Caption",config))  # a failed check never blocks the post

    def test_budget_failure_never_calls_google(self):
        api = SimpleNamespace(reserve_ai_draft=Mock(side_effect=ValueError("Budget exhausted")))
        with patch.dict(os.environ,{"GEMINI_API_KEY":"key","GEMINI_IMAGE_MODEL":"model"}),patch.object(content_images.urllib.request,"urlopen") as network:
            with self.assertRaises(ValueError):
                content_images.generate(api,{"title":"Title","body":"Caption"},"Brief",{})
            network.assert_not_called()

    def test_bad_image_and_provider_errors_do_not_leak_secrets(self):
        with self.assertRaises(Exception):
            content_images.normalize(b"not an image")
        api = SimpleNamespace(reserve_ai_draft=Mock())
        with patch.dict(os.environ,{"GEMINI_API_KEY":"private-test-key","GEMINI_IMAGE_MODEL":"model"}),patch.object(content_images.urllib.request,"urlopen",side_effect=RuntimeError("private-test-key")):
            with self.assertRaises(RuntimeError) as error:
                content_images.generate(api,{"title":"Title","body":"Caption"},"Brief",{})
            self.assertNotIn("private-test-key",str(error.exception))

import os
import io
import json
import unittest
from unittest.mock import patch

import provider_search


class ProviderSearchTest(unittest.TestCase):
    def setUp(self):
        size = patch.object(provider_search, "PAGE_SIZE", provider_search.LIMIT)  # these model 10-company pages
        size.start()
        self.addCleanup(size.stop)

    def test_gemini_screen_skips_rejected_leads_before_contact_enrichment(self):
        seen = []
        def fake(url, _header, _key, _params):
            seen.append(url)
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Revit BIM Services", "website_url": "https://vendor.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://vendor.test/bim", "title": "BIM services"}]}}
            self.fail("Rejected lead must not trigger Apollo contact or enrichment calls")
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret", "GEMINI_API_KEY": "secret", "APOLLO_ENRICH_DETAILS": "1"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake), patch.object(provider_search, "gemini_buyer_candidate", return_value=(False, "Vendor")) as screen:
            result = provider_search.discover({"countries": ["India"]}, "training")
        self.assertEqual(result["companies"], [])
        self.assertEqual(len(seen), 2)
        screen.assert_called_once()

    def test_gemini_failure_skips_candidate_and_reports_warning(self):
        def fake(url, _header, _key, _params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Firm", "website_url": "https://firm.test"}]}
            return {"web": {"results": [{"url": "https://firm.test/bim", "title": "BIM projects"}]}}
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret", "GEMINI_API_KEY": "secret"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake), patch.object(provider_search, "gemini_buyer_candidate", side_effect=provider_search.ProviderError("Gemini failed")):
            result = provider_search.discover({"countries": ["India"]}, "training")
        self.assertEqual(result["companies"], [])
        self.assertEqual(result["warnings"], ["Gemini failed"])

    def test_gemini_classifier_requires_explicit_true(self):
        def opened(request, timeout):
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.headers["X-goog-api-key"], "secret")
            response = {"candidates": [{"content": {"parts": [{"text": '{"qualified": "yes"}'}]}}]}
            return io.BytesIO(json.dumps(response).encode())
        with patch.object(provider_search.urllib.request, "urlopen", side_effect=opened):
            qualified, _reason = provider_search.gemini_buyer_candidate({"name": "Firm", "website_url": "https://firm.test"}, "training", [{"url": "https://firm.test/bim", "title": "BIM projects"}], "secret")
        self.assertFalse(qualified)

    def test_obvious_job_boards_and_publications_skip_paid_followup_calls(self):
        seen = []
        def fake(url, _header, _key, _params):
            seen.append(url)
            if url.endswith("mixed_companies/search"):
                return {"organizations": [
                    {"id": "a", "name": "Construction Jobs", "website_url": "https://jobs.test"},
                    {"id": "b", "name": "Civil Engineering & Construction Review", "website_url": "https://review.test"},
                    {"id": "c", "name": "Ode Consultants", "industry": "construction", "website_url": "https://ode.test"},
                ]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://ode.test/bim", "title": "BIM projects"}]}}
            return {"people": []}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "training")
        self.assertEqual([lead["company"] for lead in result["companies"]], ["Ode Consultants"])
        self.assertEqual(sum(url == provider_search.BRAVE for url in seen), 1)

    def test_organization_enrichment_uses_get_and_people_match_uses_post(self):
        seen = []
        def opened(request, timeout):
            seen.append((request.get_method(), request.full_url))
            return io.BytesIO(json.dumps({"organization": {}}).encode())
        with patch.object(provider_search.urllib.request, "urlopen", side_effect=opened):
            provider_search.request_json(provider_search.APOLLO + "/organizations/enrich", "x-api-key", "secret", {"domain": "example.com"})
            provider_search.request_json(provider_search.APOLLO + "/people/match", "x-api-key", "secret", {"id": "person"})
        self.assertEqual([item[0] for item in seen], ["GET", "POST"])

    def test_missing_keys_prevent_provider_request(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(provider_search, "request_json") as request:
            with self.assertRaisesRegex(ValueError, "APOLLO_API_KEY, BRAVE_SEARCH_API_KEY"):
                provider_search.discover({"countries": ["India"]}, "bim")
            request.assert_not_called()

    def test_one_click_filters_unverified_and_returns_contact(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                self.assertEqual(params["organization_locations[]"], ["India"])
                self.assertEqual(params["organization_num_employees_ranges[]"], "20,200")
                return {"organizations": [
                    {"id": "a", "name": "Verified Architects", "website_url": "https://example.com", "country": "India"},
                    {"id": "b", "name": "Unverified Co", "website_url": "https://other.test", "country": "India"},
                ]}
            if url == provider_search.BRAVE:
                if "example.com" in params["q"]:
                    return {"web": {"results": [{"url": "https://example.com/bim", "description": "BIM projects"}]}}
                return {"web": {"results": []}}
            self.assertEqual(params["organization_ids[]"], ["a"])
            return {"people": [{"first_name": "Alex", "last_name_obfuscated": "Sm***h", "title": "BIM Manager"}]}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake) as request:
            result = provider_search.discover({"countries": ["India"], "employee_min": "20", "employee_max": "200"}, "training")
        self.assertEqual(request.call_count, 4)
        self.assertEqual(result["source"], "Apollo + Brave")
        self.assertEqual(len(result["companies"]), 1)
        self.assertEqual(result["companies"][0]["contact_name"], "Alex Sm***h")
        self.assertEqual(result["companies"][0]["source_url"], "https://example.com")
        self.assertEqual(result["companies"][0]["evidence_url"], "")
        self.assertFalse(result["companies"][0]["ai_screened"])
        self.assertIsNone(result["companies"][0]["email"])

    def test_approved_candidate_records_gemini_screening(self):
        def fake(url, _header, _key, _params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Architects", "website_url": "https://example.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://example.test/bim", "title": "BIM projects"}]}}
            return {"people": []}
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret", "GEMINI_API_KEY": "secret"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake), patch.object(provider_search, "gemini_buyer_candidate", return_value=(True, "Architecture firm delivering client projects")) as screen:
            result = provider_search.discover({"countries": ["India"]}, "training")
        screen.assert_called_once()
        self.assertTrue(result["companies"][0]["ai_screened"])

    def test_single_country_filter_labels_results_when_apollo_omits_country(self):
        def fake(url, _header, _key, _params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Architects", "website_url": "https://example.com"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://example.com/bim", "title": "BIM projects"}]}}
            return {"people": []}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "bim")
        self.assertEqual(result["companies"][0]["country"], "India")
        self.assertEqual(result["coverage"][0]["found"], 1)

    def test_people_without_organization_ids_attach_to_separate_companies(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [
                    {"id": "a", "name": "Alpha", "website_url": "https://alpha.test"},
                    {"id": "b", "name": "Beta", "website_url": "https://beta.test"},
                ]}
            if url == provider_search.BRAVE:
                domain = "alpha.test" if "alpha.test" in params["q"] else "beta.test"
                return {"web": {"results": [{"url": f"https://{domain}/bim", "title": "BIM projects"}]}}
            person = "Alex" if params["organization_ids[]"] == ["a"] else "Blair"
            return {"people": [{"first_name": person, "title": "BIM Manager"}]}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake) as request:
            result = provider_search.discover({"countries": ["India"]}, "bim")
        self.assertEqual([item["contact_name"] for item in result["companies"]], ["Alex", "Blair"])
        self.assertEqual(request.call_count, 5)

    def test_every_company_gets_an_email_match_and_enrichment_is_capped_to_leads_with_email(self):
        calls = []
        def fake(url, _header, _key, params):
            calls.append((url, params))
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": str(i), "name": f"Firm {i}", "website_url": f"https://firm{i}.test"} for i in range(5)]}
            if url == provider_search.BRAVE:
                domain = params["q"].split("site:", 1)[1].split(" ", 1)[0]
                return {"web": {"results": [{"url": f"https://{domain}/bim", "title": "BIM projects"}]}}
            if url.endswith("mixed_people/api_search"):
                return {"people": [{"id": "person-" + params["organization_ids[]"][0], "first_name": "Pat", "title": "BIM Manager"}]}
            if url.endswith("people/match"):
                self.assertEqual(params["reveal_personal_emails"], "false")
                self.assertEqual(params["reveal_phone_number"], "false")
                if params["id"] == "person-1":  # Apollo has no verified email for Firm 1
                    return {"person": {"name": "Pat Example", "email": "guess@firm1.test", "email_status": "unavailable"}}
                return {"person": {"name": "Pat Example", "email": "pat@example.com", "email_status": "verified"}}
            return {"organization": {"city": "Mumbai", "country": "India", "industry": "architecture", "phone": "+91 12345"}}
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret", "APOLLO_ENRICH_DETAILS": "1"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "bim")
        companies = result["companies"]
        self.assertEqual(sum(url.endswith("people/match") for url, _ in calls), 5)  # every approved company, enrichment or not
        enriched = [params["domain"] for url, params in calls if url.endswith("organizations/enrich")]
        self.assertEqual(enriched, ["firm0.test", "firm2.test", "firm3.test"])  # only leads with an email, capped at ENRICH_LIMIT
        self.assertEqual((companies[0]["email"], companies[0]["city"]), ("pat@example.com", "Mumbai"))
        self.assertIsNone(companies[1]["email"])  # an unverified email is not kept
        self.assertTrue(companies[1].get("no_contact"))
        self.assertEqual(companies[1]["city"], "")
        self.assertEqual((companies[4]["email"], companies[4]["city"]), ("pat@example.com", ""))  # over the cap: email, no details
        self.assertFalse(companies[4].get("no_contact"))

    def test_email_match_does_not_need_the_enrich_setting(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Firm", "website_url": "https://firm.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://firm.test/bim", "title": "BIM projects"}]}}
            if url.endswith("mixed_people/api_search"):
                return {"people": [{"id": "p", "first_name": "Pat", "title": "BIM Manager"}]}
            if url.endswith("people/match"):
                return {"person": {"email": "pat@firm.test", "email_status": "verified"}}
            self.fail("Without APOLLO_ENRICH_DETAILS no organization enrich request is made")
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}),                 patch.object(provider_search, "request_json", side_effect=fake) as request:
            lead = provider_search.discover({"countries": ["India"]}, "bim")["companies"][0]
        self.assertEqual(request.call_count, 4)  # company page, Brave, people search, email match
        self.assertEqual(lead["email"], "pat@firm.test")

    def test_social_links_apollo_sends_are_kept_and_checked(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Alpha", "website_url": "https://alpha.test",
                                           "linkedin_url": "http://www.linkedin.com/company/alpha", "facebook_url": "facebook.com/alphaarch",
                                           "twitter_url": "https://evil.test/alpha"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://alpha.test/bim", "title": "BIM projects"}]}}
            if url.endswith("mixed_people/api_search"):
                return {"people": [{"id": "p", "first_name": "Alex", "title": "BIM Manager", "linkedin_url": "http://www.linkedin.com/in/alex-a"}]}
            if url.endswith("people/match"):
                return {"person": {"name": "Alex Alpha", "email": "alex@alpha.test", "email_status": "verified"}}
            return {"organization": {"twitter_url": "https://x.com/alpha_arch"}}
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret", "APOLLO_ENRICH_DETAILS": "1"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake) as request:
            lead = provider_search.discover({"countries": ["India"]}, "bim")["companies"][0]
        self.assertEqual(request.call_count, 5)  # page, Brave, people, match, enrich: the links come with them
        self.assertEqual(lead["contact_linkedin"], "https://www.linkedin.com/in/alex-a")
        self.assertEqual(lead["company_linkedin"], "https://www.linkedin.com/company/alpha")
        self.assertEqual(lead["company_facebook"], "https://facebook.com/alphaarch")
        self.assertEqual(lead["company_twitter"], "https://x.com/alpha_arch")  # the wrong site from search is dropped, enrichment fills it

    def test_saved_companies_are_passed_over_and_the_next_page_is_read(self):
        pages = []
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                pages.append(params["page"])
                base = (params["page"] - 1) * 10
                return {"organizations": [{"id": str(base + i), "name": f"Firm {base + i}", "website_url": f"https://firm{base + i}.test"} for i in range(10)]}
            if url == provider_search.BRAVE:
                domain = params["q"].split("site:", 1)[1].split(" ", 1)[0]
                return {"web": {"results": [{"url": f"https://{domain}/bim", "title": "BIM projects"}]}}
            return {"people": []}
        seen = {str(i) for i in range(10, 25)}  # page 2 all saved, page 3 half saved
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake):
            meter = provider_search.Meter(provider_search.estimate_requests({}))
            result = provider_search.discover({"countries": ["India"]}, "bim", meter, seen, start_page=2)
        self.assertEqual(pages, [2, 3, 4])  # starts where the last search stopped
        # 3 pages read leave room for 8 companies (3 pages + 2 requests per lookup stays within the confirmed estimate).
        self.assertEqual([c["company"] for c in result["companies"]], [f"Firm {i}" for i in range(25, 33)])
        self.assertTrue(all(c["source_id"].split("/")[1] not in seen for c in result["companies"]))
        self.assertEqual(result["skipped_reviewed"], 15)
        self.assertEqual(result["next_page"], 5)
        self.assertLessEqual(meter.used("apollo"), provider_search.estimate_requests({})["apollo"])  # never more than the estimate the person confirmed

    def test_the_end_of_results_starts_the_next_search_from_the_first_page(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "z", "name": "Last Firm", "website_url": "https://last.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://last.test/bim", "title": "BIM projects"}]}}
            return {"people": []}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "bim", None, set(), start_page=7)
        self.assertEqual((len(result["companies"]), result["next_page"]), (1, 1))

    def test_contact_photo_and_company_logo_are_kept_as_https_links(self):
        def fake(url, _header, _key, params):
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "a", "name": "Alpha", "website_url": "https://alpha.test", "logo_url": "https://logos.example/alpha.png"},
                                          {"id": "b", "name": "Beta", "website_url": "https://beta.test", "logo_url": "http://logos.example/beta.png"}]}
            if url == provider_search.BRAVE:
                domain = params["q"].split("site:", 1)[1].split(" ", 1)[0]
                return {"web": {"results": [{"url": f"https://{domain}/bim", "title": "BIM projects"}]}}
            person = "https://photos.example/alex.jpg" if params["organization_ids[]"] == ["a"] else "javascript:alert(1)"
            return {"people": [{"first_name": "Alex", "title": "BIM Manager", "photo_url": person}]}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}), patch.object(provider_search, "request_json", side_effect=fake):
            alpha, beta = provider_search.discover({"countries": ["India"]}, "bim")["companies"]
        self.assertEqual((alpha["contact_photo"], alpha["company_logo"]), ("https://photos.example/alex.jpg", "https://logos.example/alpha.png"))
        self.assertEqual((beta["contact_photo"], beta["company_logo"]), ("", ""))  # only https pictures are kept

    def test_social_url_accepts_only_the_expected_site(self):
        self.assertEqual(provider_search.social_url("linkedin.com/in/pat", "linkedin"), "https://linkedin.com/in/pat")
        self.assertEqual(provider_search.social_url("https://uk.linkedin.com/in/pat", "linkedin"), "https://uk.linkedin.com/in/pat")
        for bad, kind in (("https://notlinkedin.com/in/pat", "linkedin"), ("https://box.com/pat", "twitter"), ("https://linkedin.com/", "linkedin"),
                          ("javascript:alert(1)", "facebook"), ("", "facebook"), (None, "twitter")):
            self.assertEqual(provider_search.social_url(bad, kind), "", bad)


if __name__ == "__main__":
    unittest.main()

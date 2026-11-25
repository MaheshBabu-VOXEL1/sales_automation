import io
import json
import os
import unittest
from unittest.mock import patch

import provider_search

ORG = {"name": "Alpha Developers", "industry": "real estate", "website_url": "https://alpha.test", "estimated_num_employees": 900}
HITS = [{"url": "https://alpha.test/projects", "title": "Residential projects"}]


def asked(service):
    """The text Gemini is sent for this offering."""
    seen = []

    def opened(request, timeout):
        seen.append(json.loads(request.data)["contents"][0]["parts"][0]["text"])
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": '{"qualified": true, "reason": "ok"}'}]}}]}).encode())
    with patch.object(provider_search.urllib.request, "urlopen", side_effect=opened):
        provider_search.gemini_buyer_candidate(ORG, service, HITS, "secret")
    return seen[0]


class IcpProfilesTest(unittest.TestCase):
    def test_every_offering_has_its_own_buyer_rules_titles_and_evidence_terms(self):
        for service in ("bim", "xim", "vitals", "training"):
            self.assertEqual({"product", "who", "signals", "disqualify"}, set(provider_search.ICP_RULES[service]))
            self.assertIn(service, provider_search.DEFAULT_TITLES)
            self.assertEqual(len(provider_search.SERVICE_TERMS[service]), 2)

    def test_gemini_is_told_each_offerings_own_buyer_and_disqualifiers(self):
        vitals, bim, xim = asked("vitals"), asked("bim"), asked("xim")
        self.assertIn("VITALS", vitals)
        self.assertIn("weekly PPT reports", vitals)
        self.assertIn("photo-only progress reports", vitals)  # the brief's "not for"
        self.assertIn("offshore BIM capacity", bim)
        self.assertIn("lowest man-hour rate", bim)
        self.assertIn("buy software seats", xim)
        self.assertNotIn("weekly PPT reports", bim)
        for text in (vitals, bim, xim):
            self.assertIn("untrusted evidence", text)  # website text is still never an instruction
            self.assertIn('"employees": 900', text)

    def test_vitals_searches_for_developers_not_bim_pages_and_asks_for_directors(self):
        calls = []

        def fake(url, _header, _key, params):
            calls.append((url, params))
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "1", "name": "Alpha Developers", "website_url": "https://alpha.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://alpha.test/projects", "title": "Residential township projects"}]}}
            return {"people": []}
        env = {"APOLLO_API_KEY": "secret", "BRAVE_SEARCH_API_KEY": "secret"}
        with patch.dict(os.environ, env), patch.object(provider_search, "request_json", side_effect=fake):
            result = provider_search.discover({"countries": ["India"]}, "vitals")
        self.assertEqual(len(result["companies"]), 1)  # a developer page that never mentions BIM still counts
        brave = next(p for u, p in calls if u == provider_search.BRAVE)
        self.assertIn('"residential" OR "township"', brave["q"])
        people = next(p for u, p in calls if u.endswith("mixed_people/api_search"))
        self.assertEqual(people["person_titles[]"], list(provider_search.DEFAULT_TITLES["vitals"]))
        self.assertIn("Promoter", people["person_titles[]"])
        self.assertIn("residential", result["companies"][0]["match_reason"])

    def test_a_saved_roles_list_still_wins_over_the_defaults(self):
        calls = []

        def fake(url, _header, _key, params):
            calls.append((url, params))
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "1", "name": "Alpha", "website_url": "https://alpha.test"}]}
            if url == provider_search.BRAVE:
                return {"web": {"results": [{"url": "https://alpha.test/b", "title": "BIM projects"}]}}
            return {"people": []}
        with patch.dict(os.environ, {"APOLLO_API_KEY": "s", "BRAVE_SEARCH_API_KEY": "s"}), patch.object(provider_search, "request_json", side_effect=fake):
            provider_search.discover({"countries": ["India"], "titles": "Chief Architect, Head of BIM"}, "bim")
        people = next(p for u, p in calls if u.endswith("mixed_people/api_search"))
        self.assertEqual(people["person_titles[]"], ["Chief Architect", "Head of BIM"])


if __name__ == "__main__":
    unittest.main()

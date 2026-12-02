import os
import unittest
from unittest.mock import patch

import provider_search


class ApolloSavingsTest(unittest.TestCase):
    """Sir, 3 Dec: "make sure optimized search with Apollo"."""

    def test_a_hundred_companies_a_page(self):
        calls = []

        def fake(url, header, key, params):
            calls.append((url.rsplit("/", 1)[-1], params))
            if url.endswith("mixed_companies/search"):
                return {"organizations": [{"id": "o1", "name": "Acme", "website_url": "https://acme.test"}]}
            if url.endswith("mixed_people/api_search"):
                return {"people": [{"id": "p1", "first_name": "Pat", "title": "MD", "has_email": False}]}
            return {"person": {}}

        with patch.dict(os.environ, {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": ""}), \
                patch.object(provider_search, "request_json", side_effect=fake):
            provider_search.discover({"countries": ["India"], "lookup_name": "Acme"}, "rebar")
        with patch.dict(os.environ, {"APOLLO_API_KEY": "a", "BRAVE_SEARCH_API_KEY": "b", "GEMINI_API_KEY": ""}), \
                patch.object(provider_search, "request_json", side_effect=fake):
            calls.clear()
            provider_search.discover({"countries": ["India"], "keywords": "precast"}, "rebar")
        self.assertEqual(calls[0][1]["per_page"], provider_search.PAGE_SIZE)


if __name__ == "__main__":
    unittest.main()

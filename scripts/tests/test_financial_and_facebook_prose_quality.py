"""Regression checks for EODHD financial discovery prose and manual Facebook overlay descriptions."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import compose_openapi  # noqa: E402
import vocab_scan  # noqa: E402

FACEBOOK_OVERLAYS = (
    ("response-aisa-facebook-get-post-comments-v1.json", "/apis/v1/facebook/get-post-comments-v1"),
    ("response-aisa-facebook-get-profile-posts-v1.json", "/apis/v1/facebook/get-profile-posts-v1"),
    ("response-aisa-facebook-search-post-v1.json", "/apis/v1/facebook/search-post-v1"),
)


class FinancialAndFacebookProseQualityTest(unittest.TestCase):
    def test_eodhd_and_facebook_prose_complete_clean_and_bound(self):
        rules = vocab_scan.load_rules(ROOT / "scripts/public_vocab_rules.json")
        receipts = json.loads((ROOT / "docs/schema-inputs/source-receipts.json").read_text())["receipts"]
        merged = json.loads(
            (ROOT / "docs/current-source-review-20261009/merged-source-reviews.json").read_text()
        )["receipts"]

        composio = json.loads((ROOT / "openapi/upstream/composio-connect-public.json").read_text())
        eod_op = composio["paths"]["/apis/v1/eodhd/apis-get-eod-yahoo-style"]["post"]
        eod_desc = (eod_op.get("description") or "").lower()
        for token in ("historical", "daily", "stock prices", "ohlcv", "hong kong", "hkex"):
            self.assertIn(token, eod_desc, f"EODHD yahoo-style description missing retrieval keyword: {token}")

        symbol_desc = (
            composio["components"]["schemas"]["connect_EODHD_APIS_GET_EOD_YAHOO_STYLE"]["properties"]["s"][
                "description"
            ]
        )
        self.assertIn("9868.HK", symbol_desc)
        self.assertIn("AAPL.US", symbol_desc)

        for fname, route in FACEBOOK_OVERLAYS:
            doc = json.loads((ROOT / "openapi/upstream" / fname).read_text())
            src = doc["info"]["x-aisa-source"]

            no_src = copy.deepcopy(doc)
            no_src["info"].pop("x-aisa-source", None)
            self.assertEqual(src["content_hash"], compose_openapi.digest(no_src), f"stale content_hash in {fname}")

            rkey = f"{src['content_hash']}|{src['policy_revision']}"
            self.assertIn(rkey, receipts, f"missing source-receipts entry for {fname}")
            self.assertIn(rkey, merged, f"missing merged-source-reviews entry for {fname}")

            self.assertEqual(vocab_scan.scan_json(doc["paths"], rules, fname), [], f"vocab hits in {fname}")
            desc = (doc["paths"][route]["get"].get("description") or "").strip()
            self.assertGreaterEqual(len(desc), 60, f"missing or too-short description in {fname}")


if __name__ == "__main__":
    unittest.main()

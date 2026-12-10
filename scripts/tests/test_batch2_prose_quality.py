"""Regression checks for AIS-1146 Batch 2 upstream API prose quality."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import compose_openapi  # noqa: E402
import vocab_scan  # noqa: E402

METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DISALLOWED_VOCAB_RULES = {"IN01", "IN05", "IN11"}

TARGETS = (
    "agentmail-official.json",
    "agentmail.json",
    "alexandria-contract-part-01.json",
    "alexandria-contract-part-03.json",
    "alexandria-contract-part-04.json",
    "alexandria-contract-part-05.json",
    "alexandria-contract-part-06.json",
    "alexandria-contract-part-08.json",
    "apollo.json",
    "cnpja.json",
    "dataforseo-official.json",
    "dataforseo.json",
    "duffel-flights-official.json",
    "duffel-stays-official.json",
    "exa.json",
    "foreplay.json",
    "instagram.json",
    "linkfox-native.json",
    "perplexity-openapi.json",
    "pinterest.json",
    "platform-txyz-openapi.json",
    "polymarket-data.json",
    "reddit.json",
    "searchapi-ebay-request-compat.json",
    "tikhub.json",
    "twitter-actions.json",
    "video-generations.json",
    "wrapper-twitter-delete.json",
)


def _resolve_obj(doc, obj):
    if isinstance(obj, dict) and "$ref" in obj and obj["$ref"].startswith("#/"):
        cur = doc
        for part in obj["$ref"][2:].split("/"):
            cur = cur[part.replace("~1", "/").replace("~0", "~")]
        return cur
    return obj


class Batch2ProseQualityTest(unittest.TestCase):
    def test_upstream_prose_hashes_receipts_and_cleanliness(self):
        rules = vocab_scan.load_rules(ROOT / "scripts/public_vocab_rules.json")
        receipts = json.loads((ROOT / "docs/schema-inputs/source-receipts.json").read_text())["receipts"]
        merged = json.loads((ROOT / "docs/current-source-review-20261009/merged-source-reviews.json").read_text())["receipts"]

        for fname in TARGETS:
            doc = json.loads((ROOT / "openapi/upstream" / fname).read_text())
            src = doc["info"]["x-aisa-source"]

            no_src = copy.deepcopy(doc)
            no_src["info"].pop("x-aisa-source", None)
            self.assertEqual(src["content_hash"], compose_openapi.digest(no_src), f"stale content_hash in {fname}")

            rkey = f"{src['content_hash']}|{src['policy_revision']}"
            self.assertIn(rkey, receipts, f"missing source-receipts entry for {fname}")
            self.assertIn(rkey, merged, f"missing merged-source-reviews entry for {fname}")

            for section in ("paths", "components"):
                if section not in doc:
                    continue
                hits = [
                    h for h in vocab_scan.scan_json(doc[section], rules, f"{fname}#{section}")
                    if h["rule"] in DISALLOWED_VOCAB_RULES
                ]
                self.assertEqual(hits, [], f"disallowed pricing/internal vocab hits in {fname} {section}")

            for route, item in doc["paths"].items():
                for method, op in item.items():
                    if method.lower() not in METHODS or not isinstance(op, dict):
                        continue
                    summary = (op.get("summary") or "").strip()
                    description = (op.get("description") or "").strip()
                    self.assertTrue(description, f"empty description: {fname} {method} {route}")
                    self.assertFalse(CJK_RE.search(summary), f"CJK summary: {fname} {method} {route}")
                    self.assertFalse(CJK_RE.search(description), f"CJK description: {fname} {method} {route}")

                    for param in op.get("parameters") or []:
                        pt = _resolve_obj(doc, param)
                        if not isinstance(pt, dict):
                            continue
                        pdesc = (pt.get("description") or "").strip()
                        self.assertTrue(pdesc, f"empty param description: {fname} {method} {route} {pt.get('name')}")
                        self.assertFalse(CJK_RE.search(pdesc), f"CJK param desc: {fname} {method} {route} {pt.get('name')}")

                    rb = _resolve_obj(doc, op.get("requestBody") or {})
                    if not isinstance(rb, dict):
                        continue
                    for media in (rb.get("content") or {}).values():
                        sch = _resolve_obj(doc, (media or {}).get("schema"))
                        if isinstance(sch, dict) and isinstance(sch.get("properties"), dict):
                            for pname, pval in sch["properties"].items():
                                pt = _resolve_obj(doc, pval)
                                if not isinstance(pt, dict):
                                    continue
                                bdesc = (pt.get("description") or "").strip()
                                self.assertTrue(bdesc, f"empty body prop description: {fname} {method} {route}.{pname}")
                                self.assertFalse(CJK_RE.search(bdesc), f"CJK body prop desc: {fname} {method} {route}.{pname}")


if __name__ == "__main__":
    unittest.main()

"""Regression checks for AIS-1145 Batch 1 upstream API prose quality."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import compose_openapi  # noqa: E402
import vocab_scan  # noqa: E402

METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
TARGETS = ("composio-connect-public.json", "treg-public.json")


def _resolve_schema(doc, schema):
    if isinstance(schema, dict) and "$ref" in schema and schema["$ref"].startswith("#/"):
        cur = doc
        for part in schema["$ref"][2:].split("/"):
            cur = cur[part.replace("~1", "/").replace("~0", "~")]
        return cur
    return schema


class Batch1ProseQualityTest(unittest.TestCase):
    def test_upstream_prose_complete_english_and_clean(self):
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

            self.assertEqual(vocab_scan.scan_json(doc["paths"], rules, fname), [], f"vocab hits in {fname} paths")
            if "components" in doc:
                self.assertEqual(
                    vocab_scan.scan_json(doc["components"], rules, fname + "#components"),
                    [],
                    f"vocab hits in {fname} components",
                )

            for route, item in doc["paths"].items():
                for method, op in item.items():
                    if method.lower() not in METHODS or not isinstance(op, dict):
                        continue
                    summary = (op.get("summary") or "").strip()
                    description = (op.get("description") or "").strip()
                    self.assertTrue(summary, f"empty summary: {fname} {method} {route}")
                    self.assertTrue(description, f"empty description: {fname} {method} {route}")
                    self.assertFalse(any(ord(ch) > 0x2E80 for ch in summary + description),
                                     f"non-English prose: {fname} {method} {route}")

                    for param in op.get("parameters") or []:
                        if not isinstance(param, dict):
                            continue
                        pdesc = (param.get("description") or "").strip()
                        self.assertTrue(pdesc, f"empty param description: {fname} {route} {param.get('name')}")
                        self.assertNotEqual(pdesc.lower(), "default", f"placeholder param desc: {fname} {route}")
                        self.assertFalse(any(ord(ch) > 0x2E80 for ch in pdesc),
                                         f"non-English param desc: {fname} {route}")

                    rb = op.get("requestBody") or {}
                    for media in (rb.get("content") or {}).values():
                        sch = _resolve_schema(doc, (media or {}).get("schema"))
                        if isinstance(sch, dict) and isinstance(sch.get("properties"), dict):
                            for pname, pval in sch["properties"].items():
                                if not isinstance(pval, dict):
                                    continue
                                bdesc = (pval.get("description") or "").strip()
                                self.assertTrue(bdesc, f"empty body prop description: {fname} {route}.{pname}")
                                self.assertNotEqual(bdesc.lower(), "default",
                                                    f"placeholder body prop desc: {fname} {route}.{pname}")
                                self.assertFalse(any(ord(ch) > 0x2E80 for ch in bdesc),
                                                 f"non-English body prop desc: {fname} {route}.{pname}")


if __name__ == "__main__":
    unittest.main()

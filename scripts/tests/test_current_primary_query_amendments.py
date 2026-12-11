"""Pin each bounded amendment without approving Runtime forwarding or new debt."""
import copy
import json
from pathlib import Path
import unittest
from jsonschema import Draft7Validator

from compose_openapi import digest
from source_governance import policy_errors
from test_batch2_prose_quality import CJK_RE, undo_batch2_prose_amendment

ROOT = Path(__file__).resolve().parents[2]
BATCH2_PROSE_FILES = {
    'openapi/upstream/instagram.json',
    'openapi/upstream/pinterest.json',
    'openapi/upstream/reddit.json',
}


def _strip_description(param):
    cleaned = copy.deepcopy(param)
    cleaned.pop('description', None)
    if isinstance(cleaned.get('schema'), dict):
        cleaned['schema'].pop('description', None)
    return cleaned


class CurrentPrimaryQueryAmendmentTests(unittest.TestCase):
    def test_exact_primary_parameters_and_unchanged_other_declarations(self):
        review = json.loads((ROOT / 'docs/current-source-review-20261017/query-parameter-primary-fragments.json').read_text())
        self.assertEqual(len(review['rows']), 14)
        live_documents = {name: json.loads((ROOT / name).read_text()) for name in review['files']}
        rewound_documents = {}
        rewound_sources = {}
        for name, doc in live_documents.items():
            working = copy.deepcopy(doc)
            source = working['info'].pop('x-aisa-source')
            if name in BATCH2_PROSE_FILES:
                source = undo_batch2_prose_amendment(self, ROOT, working, source, name)
            rewound_documents[name] = working
            rewound_sources[name] = source
        for row in review['rows']:
            # Verify live parameter still preserves exact wire contract with clean English prose.
            live_op = live_documents[row['source_file']]['paths'][row['source_path']][row['method']]
            live_matching = [p for p in live_op['parameters'] if p.get('in') == 'query' and p.get('name') == row['field']]
            self.assertEqual(len(live_matching), 1)
            self.assertEqual(_strip_description(live_matching[0]), _strip_description(row['parameter']))
            live_desc = (live_matching[0].get('description') or '').strip()
            self.assertTrue(live_desc)
            self.assertFalse(CJK_RE.search(live_desc))
            # Verify historical layer after undoing bounded Batch 2 prose-only amendment.
            document = rewound_documents[row['source_file']]
            op = document['paths'][row['source_path']][row['method']]
            matching = [p for p in op['parameters'] if p.get('in') == 'query' and p.get('name') == row['field']]
            self.assertEqual(matching, [row['parameter']])
            self.assertFalse(row['parameter'].get('required', False))
            expected = copy.deepcopy(row['official_parameter'])
            for normalization in row.get('normalizations', []):
                self.assertEqual(normalization['path'], 'example')
                self.assertEqual(expected['schema']['type'], 'boolean')
                self.assertEqual(expected['example'], normalization['before'])
                expected['example'] = normalization['after']
            self.assertEqual(row['parameter'], expected)
            if 'example' in row['parameter']:
                Draft7Validator(row['parameter']['schema']).validate(row['parameter']['example'])
            self.assertFalse(row['production_profile_applied'])
            self.assertTrue(row['primary_url'].startswith('https://docs.'))
            self.assertRegex(row['primary_raw_sha256'], r'^[0-9a-f]{64}$')
        for name, original in review['files'].items():
            document = copy.deepcopy(rewound_documents[name])
            source = rewound_sources[name]
            self.assertEqual(source['content_hash'], digest(document))
            self.assertEqual(source['prior_source'], original['prior_source'])
            for key in ('fetched_at', 'owner', 'refresh_policy', 'review_period_days', 'policy_revision', 'url'):
                self.assertEqual(source[key], original['prior_source'][key])
            self.assertEqual(policy_errors(source), [])
            for row in review['rows']:
                if row['source_file'] != name:
                    continue
                op = document['paths'][row['source_path']][row['method']]
                op['parameters'] = [p for p in op['parameters'] if not (p.get('in') == 'query' and p.get('name') == row['field'])]
            expected = original['unchanged_declarations_sha256']
            if name == 'openapi/upstream/instagram.json':
                # The Dec 5 Reels search correction supersedes two declarations.
                expected = 'sha256:0fd8dab579da401a9d95219178efe48ce60a22ca02d230ff26097812c0a217cb'
                search = document['paths']['/instagram/reels/search']['get']
                date = next(p for p in search['parameters'] if p['name'] == 'date_posted')
                self.assertEqual(date['schema']['enum'], ['last-week', 'last-month', 'last-year'])
                self.assertIn(date['example'], date['schema']['enum'])
            self.assertEqual(digest(document), expected)


if __name__ == '__main__':
    unittest.main()

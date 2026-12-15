"""Verify the Decisions response binding in both passes of the Composer."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from compose_openapi import compose, digest
from runtime_registry import public_mirror_index

PATH = '/apis/v1/parallel/decisions'


class DecisionsResponseTests(unittest.TestCase):
    def test_bound_success_schema_survives_public_replay(self):
        mirrors = public_mirror_index(ROOT)
        self.assertTrue(mirrors[PATH, 'post']['response_only'])
        operation = {
            'operationId': 'post_parallel_ai_apis_v1_parallel_decisions',
            'x-aisa-validation': 'runtime', 'x-aisa-status': 'enabled',
            'x-aisa-response-passthrough': True,
            'x-aisa-response-upstream-origin-sha256': hashlib.sha256(b'https://api.parallel.ai').hexdigest(),
            'x-aisa-response-upstream-path-sha256': hashlib.sha256(b'/v1/decisions').hexdigest(),
            'responses': {'200': {'description': 'Success'}, 'default': {'description': 'Error'}},
        }
        facts = {'openapi': '3.1.0', 'info': {'x-aisa-document': {'facts_hash': 'fixture'}},
                 'paths': {PATH: {'post': operation}}}

        def compose_operation():
            doc, pending = compose(facts, public_mirrors=mirrors, unreviewed_runtime=True)
            self.assertFalse(pending)
            return doc['paths'][PATH]['post']

        bound = compose_operation()
        self.assertNotIn('x-aisa-review', bound)
        self.assertEqual(bound['responses']['default'], operation['responses']['default'])
        media = bound['responses']['200']['content']['application/json']
        schema = media['schema']
        self.assertCountEqual(schema['required'], ['mode', 'decision_id', 'answers', 'usage', 'citations'])
        variants = schema['properties']['answers']['additionalProperties']['oneOf']
        self.assertCountEqual([v['properties']['type']['const'] for v in variants],
                              ['noul', 'choice', 'score', 'refusal'])
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(media['example'])

        for field in list(operation):
            if field.startswith('x-aisa-response-'):
                del operation[field]
        operation['x-aisa-response-contract-hashes'] = {'POST': bound['x-aisa-response-contract-hash']}
        self.assertEqual(compose_operation()['responses'], bound['responses'])
        operation['x-aisa-response-contract-hashes'] = {'POST': digest({})}
        self.assertEqual(compose_operation()['x-aisa-review']['response'], 'generic')

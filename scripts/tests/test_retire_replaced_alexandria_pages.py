import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retire_replaced_alexandria_pages import remove_replaced_pages, reviewed_routes


class AlexandriaDeletionTests(unittest.TestCase):
    def test_repository_review(self):
        self.assertEqual(len(reviewed_routes(Path(__file__).resolve().parents[2])), 2063)

    def test_requires_matching_enabled_successor_and_absent_old_route(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            slug = 'api-reference/brand/get'
            old = '/apis/v1/brand/get'
            gap = dict(page=slug + '.mdx', provider='brand', operation_id='brand.get', method='POST', path=old)
            approved = {('POST', old): 'brand#get'}
            new = '/apis/v1/firecrawl-alexandria/brand/get'
            op = dict(operationId='brand#get', **{'x-aisa-status': 'enabled'})
            for prefix in ('', 'zh/'):
                f = root / (prefix + gap['page'])
                f.parent.mkdir(parents=True)
                f.write_text(f'---\nopenapi: "openapi/{prefix}brand.json POST {old}"\n'
                             'x-aisa-operation-id: brand.get\nx-aisa-generated-description-sha256: hash\n---\n')
            nav = {'navigation': {'languages': [{'tabs': [{'pages': [prefix + slug, prefix + 'keep']}]} for prefix in ('', 'zh/')]}}
            (root / 'docs.json').write_text(json.dumps(nav))
            for lookup, paths in [({}, {new: {'post': op}}), (approved, {}), (approved, {new: {'get': op}}),
                                  (approved, {old: {'post': {}}, new: {'post': op}}),
                                  (approved, {new: {'post': {**op, 'operationId': 'different'}}}),
                                  (approved, {new: {'post': {**op, 'x-aisa-status': 'disabled'}}})]:
                self.assertEqual(remove_replaced_pages(root, [gap], lookup, paths), ([gap], []))
            self.assertEqual(remove_replaced_pages(root, [gap], approved, {new: {'post': op}}),
                             ([], [gap['page'], 'zh/' + gap['page']]))
            self.assertFalse(any(root.rglob('*.mdx')))
            for language, prefix in zip(json.loads((root / 'docs.json').read_text())['navigation']['languages'], ('', 'zh/')):
                self.assertEqual(language['tabs'][0]['pages'], [prefix + 'keep'])

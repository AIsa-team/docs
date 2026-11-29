import json
from pathlib import Path
import sys
import tempfile
import unittest

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime_page_history import assess


class RuntimePageHistoryTests(unittest.TestCase):
    def test_history_against_complete_native_membership(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            facts = root / 'release'
            native = facts / 'contracts/native'
            native.mkdir(parents=True)
            (facts / 'current-before.json').write_text('{"artifact_revision":"test-revision"}')
            (native / 'old.json').write_text(json.dumps({'info': {'x-aisa-document': {
                'publication_state': 'retained_legacy'}}, 'paths': {}}))
            (native / 'other.json').write_text(json.dumps({'info': {}, 'paths': {'/moved': {'post': {
                'operationId': 'moved', 'x-aisa-identity': {'historical_aliases': [{'operation_id': 'alias'}]}}}}}))
            (root / 'docs').mkdir()
            (root / 'docs/human-api-retirements.json').write_text(json.dumps({
                'scope': 'human_presentation_only', 'formal_publication': False,
                'operations': [{'method': 'POST', 'path': '/retired', 'page': 'api-reference/retired'}]}))
            pages = root / 'api-reference'
            pages.mkdir()
            for identity in ('missing', 'moved', 'alias', 'retired', 'minimal', 'reference'):
                family = 'reference-contracts' if identity == 'reference' else 'openapi-public'
                header = {'openapi': f'{family}/old.json POST /{identity}', 'x-aisa-operation-id': identity}
                if identity != 'minimal':
                    header['x-aisa-generated-description-sha256'] = 'original'
                (pages / (identity + '.mdx')).write_text('---\n' + yaml.safe_dump(header) + '---\n')
            report = assess(root, facts)
            self.assertEqual(report['artifact_revision'], 'test-revision')
            self.assertEqual([r['operation_id'] for r in report['missing_pages']], ['missing'])
            gap = report['missing_pages'][0]
            self.assertTrue(gap['empty_native'])
            self.assertFalse(gap['provider_facts_present'])
            self.assertEqual(gap['publication_state'], 'retained_legacy')
            self.assertEqual(len(list(pages.glob('*.mdx'))), 6)
            (native / 'old.json').write_text(json.dumps({'info': {}, 'paths': {
                '/missing': {'post': {'operationId': 'missing'}}}}))
            self.assertEqual(assess(root, facts)['missing_pages'], [])

    def test_preflight_and_final_validator_order(self):
        workflow = Path(__file__).resolve().parents[2] / '.github/workflows/pull-openapi.yml'
        steps = yaml.safe_load(workflow.read_text())['jobs']['compose']['steps']
        names = [step.get('name', '') for step in steps]
        order = ['Select the verified Runtime publication mode',
                 'Check historical pages against the verified canonical Runtime',
                 'Test composition and preservation rules', 'Stage contracts',
                 'Project customer-facing contracts (openapi-public, Spec #1285 R1)',
                 'Validate page references', 'Check formal artifact readiness before publication']
        self.assertEqual([name for name in names if name in order], order)

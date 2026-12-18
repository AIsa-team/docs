import json
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
import runtime_publication as publication
import check_contract_candidate as candidate
import fetch_runtime_release as fetch
from schema_input_bundle import REVIEWED_BASELINE, sha, canonical
import test_fetch_runtime_release as facts_fixture
import test_runtime_contract_artifact as canonical_fixture


class RuntimePublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def acquired(self, canonical):
        if canonical:
            fixture = canonical_fixture.CanonicalArtifactTests(); fixture.setUp()
            acquisition = fixture.acquire()
        else:
            revision, compiler, reader, *_ = facts_fixture.PublicReleaseTests().fixture()
            acquisition = fetch.acquire(revision, compiler, reader)
        target = self.root / ('canonical' if canonical else 'facts')
        fetch.save(target, acquisition)
        return target

    def test_mode_uses_complete_saved_acquisition_and_retains_fact_only_behavior(self):
        old, new = self.acquired(False), self.acquired(True)
        self.assertEqual(publication.verified_mode(old), 'facts')
        self.assertEqual(publication.verified_mode(new), 'canonical')
        (new / 'contracts/openapi.json').write_text('{}')
        with self.assertRaises(ValueError):
            publication.verified_mode(new)
        with patch('builtins.print'):
            self.assertNotEqual(publication.main(['mode', '--facts-dir', str(new)]), 0)

    def test_invalid_schema_proof_never_falls_back_or_writes(self):
        acquired = self.acquired(True)
        marker = self.root / 'openapi.yaml'; marker.write_bytes(b'last good')
        with patch.object(publication, 'publication_refs', return_value=('a' * 40, 'b' * 40)), \
             patch.object(publication, 'schema_input_view_files', side_effect=ValueError('schema mismatch')), \
             patch('pull_openapi.stage', side_effect=AssertionError('canonical must not compose')):
            with self.assertRaisesRegex(ValueError, 'schema mismatch'):
                publication.stage_canonical(self.root, acquired, baseline=REVIEWED_BASELINE, write=True)
        self.assertEqual(marker.read_bytes(), b'last good')

    def test_candidate_uses_verified_canonical_gate_and_independent_publication_history(self):
        acquired = self.acquired(True)
        marker = self.root / 'openapi.yaml'; marker.write_bytes(b'candidate bytes')
        source_receipts = self.root / 'receipts.json'
        published_ref, previous = 'a' * 40, 'b' * 40
        expected = {'status': 'passed', 'scope': 'candidate_only_not_accepted_by_production_formal_export'}
        with patch.object(candidate.subprocess, 'check_output', return_value=previous + '\n') as history, \
             patch('canonical_import.assess_canonical_candidate', return_value=expected) as assess, \
             patch.object(candidate, 'assess_candidate', side_effect=AssertionError('must not recompose')), \
             patch('runtime_consolidate_openapi.build_unified_spec', side_effect=AssertionError('must not recompose')):
            report = candidate.assess_publication_candidate(self.root, acquired, REVIEWED_BASELINE,
                published_ref, source_receipts)
        history.assert_called_once_with(['git', 'log', '-1', '--format=%H', published_ref,
            '--', 'docs/publication/release-origin.json'], cwd=self.root, text=True)
        assess.assert_called_once_with(self.root, self.root, self.root, acquired,
            previous_ref=previous, source_receipts=source_receipts)
        self.assertEqual(report, expected)
        self.assertEqual(marker.read_bytes(), b'candidate bytes')

    def test_candidate_rejects_tampered_or_incomplete_canonical_acquisition_without_fallback(self):
        acquired = self.acquired(True)
        for name in ('contracts/native/example.json', 'contracts/openapi.json', 'acquisition-receipt.json'):
            target = acquired / name
            original = target.read_bytes()
            target.unlink()
            with self.subTest(name=name), \
                 patch.object(candidate, 'assess_candidate', side_effect=AssertionError('must not fall back')), \
                 patch('canonical_import.assess_canonical_candidate', side_effect=AssertionError('must verify acquisition')):
                with self.assertRaises((ValueError, OSError)):
                    candidate.assess_publication_candidate(self.root, acquired, REVIEWED_BASELINE, 'a' * 40)
            target.write_bytes(original)
        receipt_path = acquired / 'acquisition-receipt.json'
        receipt = json.loads(receipt_path.read_bytes())
        receipt.pop('canonical_validation')
        receipt_path.write_text(json.dumps(receipt))
        with patch.object(candidate, 'assess_candidate', side_effect=AssertionError('must not fall back')):
            with self.assertRaisesRegex(ValueError, 'Canonical acquisition validation differs'):
                candidate.assess_publication_candidate(self.root, acquired, REVIEWED_BASELINE, 'a' * 40)

    def test_canonical_candidate_requires_reviewed_baseline_and_independent_full_reference(self):
        acquired = self.acquired(True)
        for baseline, published_ref, error in ((None, 'a' * 40, 'reviewed baseline'),
                ('f' * 40, 'a' * 40, 'reviewed baseline'),
                (REVIEWED_BASELINE, None, 'published Git SHA'),
                (REVIEWED_BASELINE, 'main', 'published Git SHA')):
            with self.subTest(baseline=baseline, published_ref=published_ref), \
                 patch.object(candidate.subprocess, 'check_output', side_effect=AssertionError('invalid history')):
                with self.assertRaisesRegex(ValueError, error):
                    candidate.assess_publication_candidate(self.root, acquired, baseline, published_ref)
        with patch.object(candidate.subprocess, 'check_output', return_value=''):
            with self.assertRaisesRegex(ValueError, 'No attributed previous formal publication'):
                candidate.assess_publication_candidate(self.root, acquired, REVIEWED_BASELINE, 'a' * 40)

    def test_candidate_cli_preserves_canonical_failures_without_fallback(self):
        acquired = self.acquired(True)
        report_path = self.root / 'candidate-report.json'
        arguments = ['check', '--root', str(self.root), '--facts-dir', str(acquired),
            '--baseline-ref', REVIEWED_BASELINE, '--published-ref', 'a' * 40, '--report', str(report_path)]
        for failure, expected_status in ((ValueError('Projected native bytes differ from Runtime: example'), 3),
                ({'status': 'failed', 'global_errors': [{'code': 'fixture_failure'}]}, 1)):
            with self.subTest(failure=failure), patch.object(sys, 'argv', arguments), patch('builtins.print'), \
                 patch.object(candidate.subprocess, 'check_output', return_value='b' * 40), \
                 patch.object(candidate, 'assess_candidate', side_effect=AssertionError('must not fall back')), \
                 patch('canonical_import.assess_canonical_candidate', side_effect=failure if isinstance(failure, Exception) else None,
                       return_value=failure):
                self.assertEqual(candidate.main(), expected_status)
            report = json.loads(report_path.read_bytes())
            if isinstance(failure, Exception):
                self.assertEqual(report['status'], 'not_assessed')
                self.assertIn('native bytes differ', report['error'])
            else:
                self.assertEqual(report, failure)

    def test_fact_only_acquisition_keeps_existing_candidate_checks(self):
        acquired = self.acquired(False)
        with patch.object(candidate, 'assess_candidate', side_effect=ValueError('fact candidate rejected')) as assess, \
             patch('canonical_import.assess_canonical_candidate', side_effect=AssertionError('must use facts')):
            with self.assertRaisesRegex(ValueError, 'fact candidate rejected'):
                candidate.assess_publication_candidate(self.root, acquired, REVIEWED_BASELINE, 'a' * 40)
        assess.assert_called_once_with(self.root, acquired, REVIEWED_BASELINE, 'a' * 40)

    def test_canonical_requires_exact_reviewed_baseline_and_attributed_history(self):
        with self.assertRaisesRegex(ValueError, 'reviewed baseline'):
            publication.publication_refs(self.root, 'f' * 40)
        with patch.object(publication.subprocess, 'check_output', side_effect=['a' * 40, '']):
            with self.assertRaisesRegex(ValueError, 'attributed previous'):
                publication.publication_refs(self.root, REVIEWED_BASELINE)

    def test_stale_runtime_cannot_overwrite_reviewed_native_and_reports_reason(self):
        acquired = self.acquired(True)
        marker = self.root / 'openapi.yaml'; marker.write_bytes(b'last good')
        receipts = self.root / 'receipts.json'; receipts.write_text('{}')
        members = {path.relative_to(acquired).as_posix(): path.read_bytes()
                   for path in acquired.rglob('*.json')}
        provider = next(Path(name).stem for name in members if publication.NATIVE.fullmatch(name))
        lineage = {'reviewed_native_sha256': {provider: sha(canonical({'new': 'reviewed response'}))}}
        report = self.root / 'stage-report.json'
        with patch.object(publication, 'publication_refs', return_value=('a' * 40, 'b' * 40)), \
             patch.object(publication, 'schema_input_view_files', return_value=({}, lineage)), \
             patch.object(publication, 'assess_canonical_inputs', return_value={}), \
             patch.object(publication, 'acquired_members', return_value=members), \
             patch.object(publication, 'project_surfaces', side_effect=AssertionError('must reject before projection')), \
             patch('sys.stderr', new_callable=io.StringIO) as errors, patch('sys.stdout', new_callable=io.StringIO):
            status = publication.main(['stage', '--root', str(self.root), '--facts-dir', str(acquired),
                '--baseline-ref', REVIEWED_BASELINE, '--source-receipts', str(receipts),
                '--report', str(report), '--write'])
        self.assertEqual(status, 3)
        self.assertIn('Canonical Runtime differs from reviewed native document: ' + provider, errors.getvalue())
        self.assertEqual(json.loads(report.read_bytes())['status'], 'not_assessed')
        self.assertEqual(marker.read_bytes(), b'last good')

    def test_failed_formal_gate_retains_failure_report_and_does_not_emit_pass(self):
        acquired = self.acquired(True)
        report = self.root / 'assessment.json'
        with patch.object(publication, 'publication_refs', return_value=('a' * 40, 'b' * 40)), \
             patch.object(publication, 'assess_formal_canonical', side_effect=ValueError('input drift')), \
             patch('builtins.print'):
            status = publication.main(['assess', '--root', str(self.root), '--facts-dir', str(acquired),
                '--baseline-ref', REVIEWED_BASELINE, '--report', str(report)])
        self.assertNotEqual(status, 0)
        self.assertEqual(json.loads(report.read_bytes())['status'], 'not_assessed')
        with patch('builtins.print'):
            self.assertNotEqual(publication.main(['assess', '--root', str(self.root),
                '--facts-dir', str(self.acquired(False)), '--report', str(report)]), 0)


class PublicationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.safe_load((Path(__file__).resolve().parents[2] /
            '.github/workflows/pull-openapi.yml').read_text())
        self.steps = {step.get('name'): step for step in self.workflow['jobs']['compose']['steps']}

    def test_real_shell_dispatches_only_selected_mode_and_propagates_failure(self):
        stage = self.steps['Stage contracts']['run']
        assess = self.steps['Check formal artifact readiness before publication']['run']
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fake = root / 'python'
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALL_LOG"\nexit "$FAKE_STATUS"\n')
            fake.chmod(0o755)
            for script, action in ((stage, 'stage'), (assess, 'assess')):
                for mode, code in (('canonical', 0), ('canonical', 3), ('facts', 0), ('unknown', 0)):
                    log = root / 'calls'; log.write_text('')
                    result = subprocess.run(['bash', '-e', '-c', script], capture_output=True,
                        env={**os.environ, 'PATH': str(root) + os.pathsep + os.environ['PATH'],
                             'CALL_LOG': str(log), 'FAKE_STATUS': str(code), 'RUNTIME_MODE': mode,
                             'REVIEWED_BASELINE': REVIEWED_BASELINE, 'GITHUB_OUTPUT': str(root / 'output')})
                    calls = log.read_text()
                    with self.subTest(action=action, mode=mode, code=code):
                        if mode == 'canonical':
                            self.assertIn('runtime_publication.py ' + action, calls)
                            self.assertNotIn('pull_openapi.py', calls)
                            self.assertNotIn('check_contract_candidate.py', calls)
                            self.assertEqual(result.returncode, code)
                        elif mode == 'facts':
                            self.assertIn('pull_openapi.py' if action == 'stage' else 'check_contract_candidate.py', calls)
                            self.assertNotIn('runtime_publication.py', calls)
                            self.assertEqual(result.returncode, 0)
                        else:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertEqual(calls, '')

    def test_publication_refreshes_and_checks_navigation_after_rendering(self):
        names = list(self.steps)
        name = 'Refresh and test generated API navigation'
        self.assertLess(names.index('Render Tasks from the same immutable Runtime release'), names.index(name))
        self.assertLess(names.index(name), names.index('Check formal artifact readiness before publication'))
        step = self.steps[name]
        self.assertEqual(step['if'], "steps.pull.outputs.available == 'true'")
        self.assertLess(step['run'].index('python scripts/regroup_api_reference.py'),
                        step['run'].index('python -m unittest discover -s scripts/tests -p test_api_nav_groups.py'))
        prepare = self.steps['Commit contract mirrors and coverage']['run']
        staged = next(line.split() for line in prepare.splitlines() if line.startswith('git add openapi '))
        for path in ('docs.json', 'api-reference', 'zh/api-reference', 'resources/data-apis.mdx',
                     'zh/resources/data-apis.mdx'):
            self.assertIn(path, staged)

    def test_canonical_skips_only_recomposition_and_keeps_publication_gates(self):
        self.assertIn("steps.runtime_mode.outputs.mode == 'facts'", self.steps['Consolidate generated contracts']['if'])
        self.assertIn('runtime_publication.py mode', self.steps['Select the verified Runtime publication mode']['run'])
        self.assertEqual(self.workflow['permissions']['actions'], 'read')
        for name in ('Stage contracts', 'Check formal artifact readiness before publication',
                     'Export the passed same-commit publication pointer'):
            self.assertIn('GH_TOKEN', self.steps[name]['env'])
        for name in ('Generate payment discovery from the same staged contracts', 'Validate page references',
                     'Export the passed same-commit publication pointer'):
            self.assertEqual(self.steps[name]['if'], "steps.pull.outputs.available == 'true'")
        publish = self.steps['Push the assessed commit after schema supply succeeds']['run']
        self.assertIn('origin/main', publish)
        self.assertIn('ASSESSED_BASE', publish)
        self.assertFalse(self.workflow['concurrency']['cancel-in-progress'])
        self.assertIn('Commit contract mirrors and coverage', self.steps)


if __name__ == '__main__':
    unittest.main()

"""Keep bilingual Apollo guidance aligned with the staged Runtime contract."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apollo_reference
import public_projection


def operation(identity, status='enabled'):
    return {'operationId': identity, 'x-aisa-validation': 'runtime', 'x-aisa-status': status,
            'description': 'Legacy description', 'x-aisa-example': {'state': 'pending', 'reason': 'no_evidence'},
            'x-aisa-pricing': {'customer_pricing': 'fixed_success', 'default_request_estimate_usd': 0.012}}


class ApolloReferenceTests(unittest.TestCase):
    def test_public_descriptions_and_pages_follow_the_same_contract(self):
        cases = {
            'post_apollo_mixed_people_api_search': ['q_person_name', 'q_organization_keyword_tags[]', '400', 'organization_ids[]'],
            'post_apollo_mixed_companies_search': ['q_organization_keyword_tags[]', 'organizations', '500', '100'],
            'post_apollo_people_match': ['person', 'webhook_url', 'reveal_phone_number', 'false'],
            'get_apollo_organizations_enrich': ['domain', 'website', 'linkedin_url', 'name'],
            'get_apollo_organizations_id': ['{id}', 'organization'],
            'get_apollo_organizations_organization_id_job_postings': ['{organization_id}', 'organization_job_postings'],
            'post_apollo_news_articles_search': ['organization_ids[]', '400', '25', 'news_articles'],
        }
        page = ('---\ntitle: Test\ndescription: Legacy\n---\n\n'
                '{/* 正文与 openapi spec 的 operation description 同步维护：改一处请同步另一处 */}\n\nLegacy prose\n\n'
                '<McpSetup />\n\nOther editorial content.\n')
        for identity, terms in cases.items():
            for language in ('en', 'zh'):
                with self.subTest(identity=identity, language=language):
                    op = operation(identity)
                    original = copy.deepcopy(op)
                    path = '/apis/v1/apollo/' + identity
                    method = identity.split('_')[0]
                    public = public_projection.project({'paths': {path: {method: op}}}, language)['paths'][path][method]
                    result = apollo_reference.refresh_page(page, op, language)
                    for term in terms:
                        self.assertIn(term, result)
                        self.assertIn(term, public['description'])
                    self.assertIn('Static examples' if language == 'en' else '静态示例', public['description'])
                    self.assertNotIn('Legacy', result + public['description'])
                    self.assertIn('<McpSetup />\n\nOther editorial content.', result)
                    self.assertEqual(apollo_reference.refresh_page(result, op, language), result)
                    self.assertEqual(public['x-aisa-pricing'], original['x-aisa-pricing'])
                    self.assertEqual(original, op)

    def test_archived_bulk_page_and_status_transition(self):
        page = ('---\ntitle: Bulk\ndescription: Ten people\n---\n\nimport McpSetup from "setup";\n\n'
                '<McpSetup />\n\n[Try](https://aisa.one/mcp?from=/api-reference/apollo/bulk)\n'
                '{/* aisa-contract-status:start */}\n')
        for language in ('en', 'zh'):
            op = operation('post_apollo_people_bulk_match', 'disabled')
            result = apollo_reference.refresh_page(page, op, language)
            self.assertIn('404', result)
            self.assertIn('/people/match', result)
            self.assertNotIn('McpSetup', result)
            self.assertNotIn('mcp?from', result)
            self.assertIn('aisa-contract-status:start', result)
            self.assertEqual(apollo_reference.refresh_page(result, op, language), result)
            op['x-aisa-status'] = 'enabled'
            self.assertNotIn('404', apollo_reference.refresh_page(result, op, language))

    def test_direct_contract_is_untouched(self):
        op = operation('post_apollo_people_match')
        op['x-aisa-validation'] = 'mixed'
        self.assertIsNone(apollo_reference.guidance(op, 'en'))
        self.assertEqual(apollo_reference.refresh_page('untouched', op, 'en'), 'untouched')

    def test_first_runtime_example_projects_both_locales_and_download_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            config = root / 'scripts/public_projection.json'
            config.write_bytes(public_projection.CATALOGS.read_bytes())
            (root / 'openapi/zh').mkdir(parents=True)
            (root / '.mintignore').write_text('/openapi.yaml\n')
            for name in ('apollo', 'ahrefs'):
                source = root / f'openapi/{name}.json'
                source.write_text('{"paths": {"/example": {"post": {}}}}')
                self.assertNotIn(name, public_projection.load_catalogs(config))
                document = {'paths': {'/example': {'post': operation('example')}}}
                with patch('public_projection.link_catalogs', return_value=(set(), {name})):
                    for prefix in ('', 'zh/'):
                        spec = f'openapi/{prefix}{name}.json'
                        self.assertEqual(public_projection.definition_path(spec, {'paths': {}}), spec)
                        self.assertEqual(public_projection.definition_path(spec, document),
                                         f'openapi-public/{prefix}{name}.json')
                source.write_text(json.dumps(document))
                self.assertIn(name, public_projection.load_catalogs(config))
                (root / f'openapi/zh/{name}.json').write_bytes(source.read_bytes())
                for prefix in ('', 'zh/'):
                    page = root / f'{prefix}api-reference/{name}.mdx'
                    page.parent.mkdir(parents=True, exist_ok=True)
                    page.write_text(f'---\nopenapi: "openapi/{prefix}{name}.json POST /example"\n---\n')
            public_projection.write(root)
            self.assertEqual(public_projection.check(root), [])
            for name in ('apollo', 'ahrefs'):
                for prefix in ('', 'zh/'):
                    page = root / f'{prefix}api-reference/{name}.mdx'
                    self.assertIn(f'openapi-public/{prefix}{name}.json', page.read_text())
                    self.assertTrue((root / f'openapi-public/{prefix}{name}.json').exists())
                    self.assertIn(f'/openapi/{prefix}{name}.json', (root / '.mintignore').read_text())
                (root / f'openapi/{name}.json').write_text('{"paths": {}}')
                self.assertIn(name, public_projection.load_catalogs(config))

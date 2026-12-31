import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import api_nav_groups
import regroup_api_reference
from api_nav_groups import nav_pages, regroup
from pull_openapi import generate_pages, operations
from regroup_api_reference import (regroup_docs, platform_rows, platform_index, index_pages, INDEX_PAGE,
                                   category_rows, category_cards, card_body, CARDS_START, CARDS_END,
                                   ENDPOINTS_START, ENDPOINTS_END, overview_pages)

ROOT = Path(__file__).resolve().parents[2]

CONFIG = {
    'categories': [
        {'name': 'Overview', 'icon': 'compass', 'groups': []},
        {'name': 'Search & Research', 'icon': 'magnifying-glass', 'groups': ['Tavily', 'Exa']},
        {'name': 'Finance & Crypto', 'icon': 'chart-line', 'groups': ['Financial Data', 'Polymarket']},
    ],
    'groups': {
        'Overview': {'category': 'Overview'},
        'Search API': {'category': 'Search & Research', 'group': 'Tavily'},
        'Exa API': {'category': 'Search & Research', 'group': 'Exa'},
        'Financial API': {'category': 'Finance & Crypto', 'group': 'Financial Data'},
        'Akta': {'category': 'Finance & Crypto', 'group': 'Financial Data', 'subgroup': 'Private Market Data (Akta)'},
        'Polymarket Clob': {'category': 'Finance & Crypto', 'group': 'Polymarket', 'subgroup': 'CLOB'},
        'Fixture': {'category': 'Finance & Crypto', 'group': 'Polymarket', 'subgroup': 'CLOB'},
    },
    'pages': [{'prefix': 'api-reference/search/post_exa-', 'category': 'Search & Research', 'group': 'Exa'}],
}

LABELS = {
    'Overview': '概览', 'Search & Research': '搜索与研究', 'Finance & Crypto': '金融与加密',
    'Tavily': 'Tavily', 'Exa': 'Exa', 'Financial Data': '金融数据', 'Polymarket': 'Polymarket',
    'Private Market Data (Akta)': '私募市场数据（Akta）', 'CLOB': 'CLOB', 'Earnings': '财报收益',
}

LEGACY = [
    {'group': 'Overview', 'pages': ['api-reference']},
    {'group': 'Search API', 'pages': ['api-reference/search/post_tavily-search', 'api-reference/search/post_exa-search']},
    {'group': 'Financial API', 'pages': [{'group': 'Earnings', 'pages': ['api-reference/financial/earnings']}]},
    {'group': 'Exa API', 'pages': ['api-reference/search/post_exa-search', 'api-reference/exa/agent-runs']},
    {'group': 'Polymarket Clob', 'pages': ['api-reference/polymarket-clob/book']},
    {'group': 'Akta', 'pages': ['api-reference/akta/company']},
    {'group': 'Brand New', 'pages': ['api-reference/brand-new/one']},
]


def docs_for(groups):
    zh = json.loads(json.dumps(groups).replace('"api-reference', '"zh/api-reference').replace('"tasks/', '"zh/tasks/'))
    return {'navigation': {'languages': [
        {'language': 'en', 'tabs': [{'tab': 'Docs', 'groups': []}, {'tab': 'API Reference', 'icon': 'code', 'groups': groups}]},
        {'language': 'zh', 'tabs': [{'tab': 'API 参考', 'groups': zh}]},
    ]}}


def api_groups(docs, language):
    block = next(b for b in docs['navigation']['languages'] if b['language'] == language)
    return next(t for t in block['tabs'] if t['tab'] in {'API Reference', 'API 参考'})['groups']


class RegroupTests(unittest.TestCase):

    def test_preserved_dev_navigation_checks_indexes_without_regrouping(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'openapi').mkdir()
            (root / 'translations').mkdir()
            (root / 'openapi/nav-groups.json').write_text(json.dumps(CONFIG))
            (root / 'translations/openapi-nav-zh.json').write_text(json.dumps(LABELS))
            docs = docs_for([{'group': 'Overview', 'pages': [INDEX_PAGE]},
                             {'group': 'New provider', 'pages': ['api-reference/new/lookup']}])
            original = json.dumps(docs, indent=2, ensure_ascii=False) + '\n'
            (root / 'docs.json').write_text(original)
            for name, text in index_pages(docs, CONFIG, LABELS, root).items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
            args = ['regroup_api_reference.py', '--root', str(root), '--check', '--preserve-navigation']
            with patch.object(sys, 'argv', args):
                self.assertEqual(regroup_api_reference.main(), 0)
                self.assertEqual((root / 'docs.json').read_text(), original)
                (root / (INDEX_PAGE + '.mdx')).write_text('stale index')
                self.assertEqual(regroup_api_reference.main(), 1)
            with patch.object(sys, 'argv', args[:-1]):
                with self.assertRaisesRegex(KeyError, 'New provider'):
                    regroup_api_reference.main()


    def test_preserved_navigation_rejects_missing_or_duplicate_language_pages(self):
        docs = docs_for([{'group': 'New provider', 'pages': ['api-reference/new/lookup']}])
        for missing in (False, True):
            changed = copy.deepcopy(docs)
            zh = api_groups(changed, 'zh')[0]['pages']
            zh.clear() if missing else zh.append(zh[0])
            with self.subTest(missing=missing), self.assertRaises(AssertionError):
                regroup_api_reference.validate_preserved_navigation(changed)

    def test_builds_categories_merges_vendors_and_keeps_unmapped_last(self):
        groups, unmapped = regroup(copy.deepcopy(LEGACY), CONFIG)
        self.assertEqual(unmapped, ['Brand New'])
        self.assertEqual([g['group'] for g in groups], ['Overview', 'Search & Research', 'Finance & Crypto', 'Brand New'])
        self.assertEqual(groups[1]['icon'], 'magnifying-glass')
        search = {g['group']: g['pages'] for g in groups[1]['pages']}
        self.assertEqual(search, {
            'Tavily': ['api-reference/search/post_tavily-search'],
            'Exa': ['api-reference/search/post_exa-search', 'api-reference/exa/agent-runs'],
        })
        finance = groups[2]['pages']
        self.assertEqual([g['group'] for g in finance], ['Financial Data', 'Polymarket'])
        self.assertEqual([g['group'] for g in finance[0]['pages']], ['Earnings', 'Private Market Data (Akta)'])
        self.assertEqual(finance[1]['pages'], [{'group': 'CLOB', 'pages': ['api-reference/polymarket-clob/book']}])

    def test_page_set_is_preserved_without_duplicates_and_rerun_is_a_fixed_point(self):
        groups, _ = regroup(copy.deepcopy(LEGACY), CONFIG)
        pages = nav_pages(groups)
        self.assertEqual(set(pages), set(nav_pages(LEGACY)))
        self.assertEqual(len(pages), len(set(pages)))
        again, _ = regroup(copy.deepcopy(groups), CONFIG)
        self.assertEqual(again, groups)

    def test_chinese_tab_mirrors_english_with_labels(self):
        docs, _ = regroup_docs(docs_for(copy.deepcopy(LEGACY[:-1])), CONFIG, LABELS)
        en, zh = api_groups(docs, 'en'), api_groups(docs, 'zh')
        self.assertEqual(nav_pages(zh), ['zh/' + page for page in nav_pages(en)])
        self.assertEqual([g['group'] for g in zh], ['概览', '搜索与研究', '金融与加密'])
        self.assertEqual(zh[2]['pages'][0]['pages'][1]['group'], '私募市场数据（Akta）')

    def test_missing_chinese_label_fails_before_writing(self):
        labels = dict(LABELS)
        del labels['CLOB']
        with self.assertRaisesRegex(KeyError, 'CLOB'):
            regroup_docs(docs_for(copy.deepcopy(LEGACY[:-1])), CONFIG, labels)

    def test_config_rejects_group_outside_its_category(self):
        config = copy.deepcopy(CONFIG)
        config['groups']['Bad'] = {'category': 'Overview', 'group': 'Exa'}
        with self.assertRaisesRegex(ValueError, 'not listed'):
            api_nav_groups.validate(config)

    def test_x_vendor_navigation_migrates_both_languages_and_keeps_other_sources(self):
        nav = api_nav_groups.load(ROOT)
        labels = json.loads((ROOT / 'translations/openapi-nav-zh.json').read_text())
        tweet, search = 'api-reference/twitter/get_twitter-tweets', 'api-reference/twitter/twitter-search'
        redly = 'api-reference/redly-x/redly-x-search-posts'
        tikhub = 'api-reference/tikhub/get_tikhub-twitter-web-fetch_user_live_status'
        legacy = [{'group': 'Tweets', 'pages': [tweet]}, search,
                  {'group': 'TikHub', 'pages': [tikhub]}, {'group': 'Redly X', 'pages': [redly]}]
        groups = []
        api_nav_groups.locate(groups, nav, api_nav_groups.target_for(nav, 'X (Twitter)')).extend(legacy)
        docs, unmapped = regroup_docs(docs_for(groups), nav, labels, ROOT)
        self.assertEqual(unmapped, [])
        self.assertEqual(regroup_docs(docs, nav, labels, ROOT), (docs, []))
        for language, prefix in [('en', ''), ('zh', 'zh/')]:
            groups = api_groups(docs, language)
            for name in ['Browse by category', 'Social', 'Global platforms', 'X (Twitter)']:
                groups = next(g['pages'] for g in groups if g['group'] == (labels[name] if prefix else name))
            self.assertEqual(groups, [
                {'group': 'SocialFetch', 'pages': [prefix + tweet, prefix + search]},
                {'group': 'Redly', 'pages': [prefix + redly]},
                {'group': 'TikHub', 'pages': [prefix + tikhub]},
            ])
        for spec, route in [('twitter', 'tweet/advanced_search'), ('twitter', 'tweets/other'), ('other', 'search')]:
            self.assertIsNone(api_nav_groups.operation_target(nav, (spec, '/apis/v1/twitter/' + route)))

    def test_redly_x_placement_requires_the_dedicated_catalog_and_platform(self):
        nav = api_nav_groups.load(ROOT)
        paths = {'/apis/v1/redly/x/posts/{id}/transcript': {}}
        target = api_nav_groups.catalog_vendor_target
        self.assertIsNone(target(nav, 'redly', 'Redly X', paths))
        self.assertIsNone(target(nav, 'redly-x', 'Redly', paths))
        self.assertIsNone(target(nav, 'redly-x', 'Redly X', {}))
        self.assertIsNone(target(nav, 'redly-x', 'Redly X', {**paths, '/apis/v1/redly/other': {}}))
        self.assertIsNone(target(CONFIG, 'redly-x', 'Redly X', paths))
        vendor = {'group': 'Redly', 'pages': ['api-reference/redly-x/one']}
        groups = [{'group': 'X (Twitter)', 'pages': [vendor, 'api-reference/twitter/one']}]
        api_nav_groups.order_vendors(groups, nav)
        self.assertEqual(groups[0]['pages'], ['api-reference/twitter/one', vendor])

    def test_redly_x_transcript_has_its_own_bilingual_vendor_reference(self):
        path = '/apis/v1/redly/x/posts/{id}/transcript'
        identity = 'redly.x.posts.id.transcript'
        page = 'api-reference/redly-x/redly-x-posts-id-transcript'
        old = 'api-reference/redly/get_redly_apis_v1_redly_x_posts_id_transcript'
        doc = {'openapi': '3.1.0', 'info': {'title': 'Redly X', 'x-aisa-document': {'document_hash': 'fixture'}},
               'paths': {path: {'get': {'operationId': identity, 'summary': 'Get an X video transcript',
                   'description': 'Use the ID of an X post containing a video to retrieve a transcript when one is available.',
                   'responses': {'200': {'description': 'OK'}}}}}}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ['openapi/nav-groups.json', 'translations/openapi-nav-zh.json', 'translations/openapi-zh.json']:
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes((ROOT / name).read_bytes())
            (root / 'docs.json').write_text(json.dumps(docs_for([])))
            for prefix in ['', 'zh/']:
                archive = root / f'{prefix}{old}.mdx'
                archive.parent.mkdir(parents=True)
                archive.write_text(f'---\ntitle: Archive\nx-aisa-archived-openapi: "openapi/{prefix}redly.json GET {path}"\n'
                                   'x-aisa-operation-id: "get_redly_apis_v1_redly_x_posts_id_transcript"\n---\n')
            changes = {}
            generate_pages(root, 'redly-x', doc, changes)
            config = json.loads(changes[root / 'docs.json'])
            labels = json.loads((root / 'translations/openapi-nav-zh.json').read_text())
            nav = api_nav_groups.load(root)
            config, unmapped = regroup_docs(config, nav, labels, root)
            self.assertEqual(unmapped, [])
            self.assertEqual(regroup_docs(config, nav, labels, root), (config, []))
            for language, prefix in [('en', ''), ('zh', 'zh/')]:
                groups = api_groups(config, language)
                for name in ['Browse by category', 'Social', 'Global platforms', 'X (Twitter)', 'Redly']:
                    groups = next(g['pages'] for g in groups if g['group'] == (labels[name] if prefix else name))
                self.assertEqual(groups, [prefix + page])
                text = changes[root / f'{prefix}{page}.mdx']
                self.assertIn(f'x-aisa-operation-id: "{identity}"', text)
                self.assertIn('获取 X 视频的转录文本' if prefix else 'Get an X video transcript', text)
                self.assertNotIn(root / f'{prefix}{old}.mdx', changes)
            op = json.loads(changes[root / 'openapi/zh/redly-x.json'])['paths'][path]['get']
            self.assertEqual(op['operationId'], identity)
            self.assertIn('转录文本', op['description'])

    def test_repository_config_is_valid_and_labelled(self):
        config = api_nav_groups.load(ROOT)
        labels = json.loads((ROOT / 'translations/openapi-nav-zh.json').read_text())
        names = {name for c in config['categories'] for name in [c['name'], *c['groups']]}
        names |= {shelf['name'] for c in config['categories'] for shelf in c.get('shelves', [])}
        targets = (list(config['groups'].values()) + list(config.get('paths', {}).values())
                   + config.get('pages', []) + config.get('operations', []))
        names |= {name for t in targets for name in api_nav_groups.subgroups(t)}
        names |= {name for c in config['categories'] for order in c.get('subgroups', {}).values() for name in order}
        names |= set(config.get('vendors', [])) | set(config.get('first_party', []))
        names |= {config['section']['name']} if config.get('section') else set()
        self.assertEqual(sorted(name for name in names if not labels.get(name)), [])


class AIsaApisGroupTests(unittest.TestCase):
    """AIsa's own APIs, Tasks first, share one top-level group in both languages."""
    SPECS = ('aisa-social', 'aisa-ads', 'aisa-commerce', 'trade', 'aisa-connector', 'aisa-messaging',
             'aisa-cold-email')

    def test_repository_config_places_every_aisa_api_in_the_aisa_apis_group(self):
        config = api_nav_groups.load(ROOT)
        category = next(c for c in config['categories'] if c['name'] == 'AIsa APIs')
        self.assertTrue(category.get('top'))
        for title in ('AIsa Social', 'AIsa Ads', 'AIsa commerce', 'Global Trade & Customs', 'AIsa Connect',
                      'AIsa Messaging', 'Cold Email'):
            self.assertEqual(api_nav_groups.target_for(config, title)['category'], 'AIsa APIs', title)
        rules = [r for r in config['operations'] if r['spec'] in self.SPECS]
        self.assertTrue(rules)
        self.assertEqual({r['category'] for r in rules}, {'AIsa APIs'})

    def test_repository_navigation_lists_aisa_api_pages_only_in_their_group(self):
        docs = json.loads((ROOT / 'docs.json').read_text())
        labels = json.loads((ROOT / 'translations/openapi-nav-zh.json').read_text())
        for language, prefix in (('en', ''), ('zh', 'zh/')):
            label = (lambda name: labels[name]) if prefix else (lambda name: name)
            groups = api_groups(docs, language)
            self.assertEqual([g['group'] for g in groups],
                             [label('Overview'), label('AIsa APIs'), label('Browse by category')])
            home = groups[1]
            # Tasks (written by sync_tasks.py) comes first, then the products.
            self.assertEqual([g['group'] for g in home['pages']],
                             [label('Tasks'), 'AIsa Social', 'AIsa Ads', 'AIsa commerce', 'AIsa Trade', 'AIsa Connect',
                              'AIsa Messaging', 'AIsa Cold Email'])
            def own(pages):
                return {page for page in pages
                        if page.removeprefix(prefix).split('/')[:2] in [['api-reference', spec] for spec in self.SPECS]}
            self.assertTrue(own(nav_pages(groups)))
            self.assertEqual(own(nav_pages(home)), own(nav_pages(groups)), language)
            tasks = {page for page in nav_pages(groups) if page.startswith(prefix + 'tasks/')}
            self.assertEqual(set(nav_pages(home['pages'][0])), tasks, language)


class AIsaApiOverviewTests(unittest.TestCase):
    """Each AIsa API group opens with a written overview that ends in a generated endpoint list."""
    PRODUCTS = {'AIsa Social': 'social', 'AIsa Ads': 'ads', 'AIsa commerce': 'commerce', 'AIsa Trade': 'trade',
                'AIsa Connect': 'connect', 'AIsa Messaging': 'messaging', 'AIsa Cold Email': 'cold-email'}

    def product_groups(self, language):
        docs = json.loads((ROOT / 'docs.json').read_text())
        home = api_groups(docs, language)[1]
        return {g['group']: g for g in home['pages'] if g['group'] in self.PRODUCTS}

    def test_every_product_group_opens_with_its_overview_in_both_languages(self):
        for language, prefix in (('en', ''), ('zh', 'zh/')):
            groups = self.product_groups(language)
            self.assertEqual(set(groups), set(self.PRODUCTS), language)
            for name, node in groups.items():
                page = f'{prefix}api-reference/aisa-apis/{self.PRODUCTS[name]}'
                self.assertEqual(node['pages'][0], page)
                self.assertEqual(nav_pages(node).count(page), 1)
                text = (ROOT / (page + '.mdx')).read_text()
                self.assertIn('sidebarTitle: "Overview"' if language == 'en' else 'sidebarTitle: "概览"', text)
                self.assertEqual(text.count(ENDPOINTS_START), 1, page)

    def test_endpoint_list_links_every_other_page_of_its_group_once(self):
        for language, prefix in (('en', ''), ('zh', 'zh/')):
            for name, node in self.product_groups(language).items():
                text = (ROOT / (node['pages'][0] + '.mdx')).read_text()
                block = text[text.index(ENDPOINTS_START):text.index(ENDPOINTS_END)]
                links = [line.split('](/', 1)[1].split(')', 1)[0] for line in block.splitlines() if line.startswith('| [')]
                self.assertEqual(sorted(links), sorted(nav_pages(node)[1:]), f'{language} {name}')
                self.assertEqual(block.count('<Accordion '), sum(isinstance(item, dict) for item in node['pages']))

    def test_messaging_and_cold_email_have_task_shaped_subgroups(self):
        config = api_nav_groups.load(ROOT)
        order = next(c for c in config['categories'] if c['name'] == 'AIsa APIs')['subgroups']
        for name in ('AIsa Messaging', 'AIsa Cold Email'):
            node = self.product_groups('en')[name]
            self.assertEqual([item['group'] for item in node['pages'] if isinstance(item, dict)], order[name])
            self.assertEqual([item for item in node['pages'] if isinstance(item, str)], [node['pages'][0]])

    def test_overview_pages_rewrite_only_the_block_of_a_group_whose_first_page_has_one(self):
        docs = docs_for([{'group': 'AIsa APIs', 'pages': [
            {'group': 'Product', 'pages': ['product/overview', 'api-reference/p/one',
                                           {'group': 'Sub', 'pages': ['api-reference/p/two']}]},
            {'group': 'Plain', 'pages': ['api-reference/p/three']},
        ]}])
        zh = api_groups(docs, 'zh')[0]['pages'][0]['pages']
        zh[0] = 'zh/product/overview'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for language, base in (('en', root), ('zh', root / 'zh')):
                for slug, title, request in (('one', 'Get one', 'GET /one'), ('two', 'Post | two', 'POST /two/{id}'),
                                             ('three', 'Three', 'GET /three')):
                    page = base / 'api-reference/p' / (slug + '.mdx')
                    page.parent.mkdir(parents=True, exist_ok=True)
                    page.write_text(f'---\ntitle: "{title}"\nopenapi: "openapi/p.json {request}"\n---\n')
                (base / 'product').mkdir(parents=True, exist_ok=True)
                (base / 'product/overview.mdx').write_text(f'Intro.\n\n{ENDPOINTS_START}\nstale\n{ENDPOINTS_END}\n')
            pages = overview_pages(docs, root)
        self.assertEqual(set(pages), {'product/overview.mdx', 'zh/product/overview.mdx'})
        en = pages['product/overview.mdx']
        self.assertNotIn('stale', en)
        self.assertTrue(en.startswith('Intro.\n\n' + ENDPOINTS_START))
        self.assertIn('| [Get one](/api-reference/p/one) | `GET /one` |', en)
        self.assertIn('<Accordion title="Sub (1)">', en)
        self.assertIn('| [Post \\| two](/api-reference/p/two) | `POST /two/{id}` |', en)
        self.assertNotIn('three', en)
        zh_text = pages['zh/product/overview.mdx']
        self.assertIn('| 接口 | 请求 |', zh_text)
        self.assertIn('(/zh/api-reference/p/one)', zh_text)


class DataFindabilityTests(unittest.TestCase):
    """Trade APIs have named places; the Data tab holds only its overview."""

    def setUp(self):
        self.docs = json.loads((ROOT / 'docs.json').read_text())
        self.labels = json.loads((ROOT / 'translations/openapi-nav-zh.json').read_text())
        self.config = api_nav_groups.load(ROOT)

    def categories(self, language):
        label = (lambda name: self.labels.get(name) or name) if language == 'zh' else (lambda name: name)
        browse = next(g for g in api_groups(self.docs, language) if g['group'] == label('Browse by category'))
        return {c['group']: c for c in browse['pages'] if isinstance(c, dict)}, label

    def shelf(self, language, category, shelf):
        categories, label = self.categories(language)
        found = next(s for s in categories[label(category)]['pages'] if s['group'] == label(shelf))
        return [g['group'] for g in found['pages']], label

    def test_every_platform_sits_in_a_category_and_a_shelf(self):
        for language in ('en', 'zh'):
            categories, label = self.categories(language)
            self.assertNotIn(label('Other'), categories, language)
        for category in self.config['categories']:
            if category['name'] not in ('Overview', 'AIsa APIs', 'Models', 'Other'):
                self.assertTrue(category.get('shelves'), category['name'])

    def test_trade_platforms_sit_in_public_data_by_type(self):
        self.assertNotIn('Trade & customs', [c['name'] for c in self.config['categories']])
        for language in ('en', 'zh'):
            names, label = self.shelf(language, 'Public data', 'Statistics and open data')
            self.assertIn(label('UN Comtrade'), names, language)
            names, label = self.shelf(language, 'Public data', 'Sanctions, compliance and licenses')
            self.assertIn(label('OFAC Sanctions List Search'), names, language)
            # AIsa's own trade API sits in the AIsa APIs group, not in a category.
            self.assertNotIn(label('Global Trade & Customs'), names, language)

    def test_chinese_platforms_share_one_shelf(self):
        social = next(c for c in self.config['categories'] if c['name'] == 'Social')
        shelf = next(s for s in social['shelves'] if s['name'] == 'Chinese platforms')
        self.assertIn('Douban', shelf['groups'])

        # The shelf assignment persists even when every Douban operation is disabled.
        douban = json.loads((ROOT / 'openapi/douban.json').read_text())
        visible = any(op.get('x-aisa-status') != 'disabled' for _, _, op in operations(douban))
        for language in ('en', 'zh'):
            names, label = self.shelf(language, 'Social', 'Chinese platforms')
            self.assertEqual(names[:2], [label('Douyin'), label('Xiaohongshu')], language)
            self.assertEqual(label('Douban') in names, visible, language)

    def test_data_tab_holds_its_overview_and_connect_and_old_guides_sit_lower(self):
        for language, prefix, tabs in (('en', '', ('Data', 'Integrations', 'Docs', 'Help')),
                                       ('zh', 'zh/', ('数据', '集成', '文档', '帮助'))):
            lang = next(l for l in self.docs['navigation']['languages'] if l['language'] == language)
            tab = {t['tab']: t for t in lang['tabs']}
            data, integrations, docs = (tab[name] for name in tabs[:3])
            self.assertEqual([g['pages'] for g in data['groups']], [[prefix + 'resources/data-apis']])
            connect = integrations['groups'][-1]
            self.assertEqual((connect['group'], connect['pages'][0]), ('AIsa Connect', prefix + 'resources/aisa-connect'))
            help_pages = next(g for g in docs['groups'] if g['group'] == tabs[3])['pages']
            self.assertEqual(help_pages[-2:], [prefix + 'resources/unified-apis', prefix + 'resources/twitter-migration'])

    def test_data_page_cards_are_fresh_and_list_data_categories_only(self):
        pages = index_pages(self.docs, self.config, self.labels, ROOT)
        for name in ('resources/data-apis.mdx', 'zh/resources/data-apis.mdx'):
            text = (ROOT / name).read_text()
            self.assertEqual(pages[name], text, f'{name} cards are stale; run scripts/regroup_api_reference.py')
        en = (ROOT / 'resources/data-apis.mdx').read_text()
        self.assertIn('title="Public data"', en)
        self.assertNotIn('title="Trade & customs"', en)
        self.assertNotIn('title="Models"', en)
        self.assertNotIn('title="Other"', en)


class GeneratePagesPlacementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'openapi').mkdir()
        (self.root / 'translations').mkdir()
        (self.root / 'openapi/nav-groups.json').write_text(json.dumps(CONFIG))
        (self.root / 'translations/openapi-nav-zh.json').write_text(json.dumps(LABELS, ensure_ascii=False))
        groups, _ = regroup(copy.deepcopy(LEGACY[:1] + LEGACY[2:3]), CONFIG)
        self.write_docs(groups)

    def write_docs(self, groups):
        docs = docs_for(groups)
        docs, _ = regroup_docs(docs, CONFIG, LABELS) if groups else (docs, [])
        (self.root / 'docs.json').write_text(json.dumps(docs, ensure_ascii=False))

    def generate(self, title, provider='fixture'):
        document = {'openapi': '3.1.0', 'info': {'title': title, 'x-aisa-document': {'document_hash': 'h'}},
                    'paths': {'/one': {'get': {'operationId': 'one', 'responses': {'200': {'description': 'OK'}}}}}}
        changes = {}
        generate_pages(self.root, provider, document, changes)
        return json.loads(changes[self.root / 'docs.json'])

    def test_mapped_provider_creates_vendor_subgroup_in_category_order(self):
        docs = self.generate('Fixture')
        en, zh = api_groups(docs, 'en'), api_groups(docs, 'zh')
        self.assertEqual([g['group'] for g in en], ['Overview', 'Finance & Crypto'])
        self.assertEqual([g['group'] for g in en[1]['pages']], ['Financial Data', 'Polymarket'])
        self.assertEqual(en[1]['pages'][1]['pages'], [{'group': 'CLOB', 'pages': ['api-reference/fixture/one']}])
        self.assertEqual([g['group'] for g in zh[1]['pages']], ['金融数据', 'Polymarket'])
        self.assertEqual(zh[1]['pages'][1]['pages'], [{'group': 'CLOB', 'pages': ['zh/api-reference/fixture/one']}])

    def test_mapped_provider_reuses_existing_nested_group(self):
        docs = self.generate('Akta')
        financial = api_groups(docs, 'en')[1]['pages'][0]
        self.assertEqual([g['group'] for g in financial['pages']], ['Earnings', 'Private Market Data (Akta)'])
        self.assertEqual(financial['pages'][1]['pages'], ['api-reference/fixture/one'])
        self.assertEqual(api_groups(docs, 'zh')[1]['pages'][0]['pages'][1]['pages'], ['zh/api-reference/fixture/one'])

    def test_new_category_is_inserted_in_configured_position(self):
        docs = self.generate('Exa API')
        self.assertEqual([g['group'] for g in api_groups(docs, 'en')], ['Overview', 'Search & Research', 'Finance & Crypto'])
        self.assertEqual([g['group'] for g in api_groups(docs, 'zh')], ['概览', '搜索与研究', '金融与加密'])

    def test_unmapped_provider_falls_back_to_top_level_group(self):
        docs = self.generate('Unmapped Provider')
        en = api_groups(docs, 'en')
        self.assertEqual(en[-1], {'group': 'Unmapped Provider', 'pages': ['api-reference/fixture/one']})
        self.assertEqual(api_groups(docs, 'zh')[-1]['pages'], ['zh/api-reference/fixture/one'])

    def test_without_config_titles_append_top_level_groups(self):
        (self.root / 'openapi/nav-groups.json').unlink()
        docs = self.generate('Fixture')
        self.assertEqual(api_groups(docs, 'en')[-1], {'group': 'Fixture', 'pages': ['api-reference/fixture/one']})


# Category -> platform navigation: categories sit in one collapsible section,
# a vendor's per-platform groups move to that platform, unmapped titles go to
# the fallback category, and third-party vendors follow a platform's own pages.
PLATFORM_CONFIG = {
    'section': {'name': 'Browse by category', 'icon': 'layer-group'},
    'fallback': 'Other',
    'vendors': ['TikHub'],
    'categories': [
        {'name': 'Overview', 'icon': 'compass', 'top': True, 'groups': []},
        {'name': 'Commerce', 'icon': 'cart-shopping', 'groups': ['Amazon']},
        {'name': 'Social', 'icon': 'hashtag', 'groups': ['TikTok', 'Douyin', 'Cross-platform']},
        {'name': 'Other', 'icon': 'ellipsis', 'groups': []},
    ],
    'groups': {'TikHub API': {'category': 'Social', 'group': 'Cross-platform'}},
    'paths': {
        'Social & Media': {'category': 'Social'},
        'Social & Media/TikHub': {'category': 'Social'},
        'Social & Media/TikHub/TikTok': {'category': 'Social', 'group': 'TikTok', 'subgroup': 'TikHub'},
        'Social & Media/TikHub/Douyin': {'category': 'Social', 'group': 'Douyin'},
        'Social & Media/TikHub/Douyin/Extended': {'category': 'Social', 'group': 'Douyin'},
    },
    'pages': [{'prefix': 'api-reference/tikhub/get_tikhub-tiktok-', 'category': 'Social', 'group': 'TikTok', 'subgroup': 'TikHub'}],
}

PLATFORM_LABELS = {
    'Overview': '概览', 'Browse by category': '按分类浏览', 'Commerce': '电商', 'Social': '社媒', 'Other': '其他',
    'Amazon': 'Amazon', 'TikTok': 'TikTok', 'Douyin': '抖音', 'Cross-platform': '跨平台', 'TikHub': 'TikHub',
    'Core': '核心', 'Brand New': 'Brand New',
}

PLATFORM_LEGACY = [
    {'group': 'Overview', 'icon': 'compass', 'pages': ['api-reference', INDEX_PAGE]},
    {'group': 'Social & Media', 'pages': [{'group': 'TikHub', 'pages': [
        {'group': 'TikTok', 'pages': [{'group': 'Core', 'pages': ['api-reference/tikhub/get_tikhub-tiktok-one']}]},
        {'group': 'Douyin', 'pages': [{'group': 'Extended', 'pages': ['api-reference/tikhub/get_tikhub-douyin-one']}]},
    ]}]},
    {'group': 'TikTok', 'pages': ['api-reference/tiktok/videos']},
    {'group': 'Amazon', 'pages': ['api-reference/amazon/product']},
    {'group': 'Brand New', 'pages': ['api-reference/brand-new/one']},
]


class PlatformNavigationTests(unittest.TestCase):
    def regrouped(self):
        groups, unmapped = regroup(copy.deepcopy(PLATFORM_LEGACY), PLATFORM_CONFIG)
        self.assertEqual(unmapped, ['Brand New'])
        return groups

    def test_categories_sit_in_one_section_and_only_top_categories_stay_top_level(self):
        groups = self.regrouped()
        self.assertEqual([g['group'] for g in groups], ['Overview', 'Browse by category'])
        self.assertEqual(groups[1]['icon'], 'layer-group')
        self.assertEqual([c['group'] for c in groups[1]['pages']], ['Commerce', 'Social', 'Other'])
        self.assertTrue(all(isinstance(c, dict) for c in groups[1]['pages']))

    def test_vendor_platform_groups_move_to_platforms_and_vendors_follow_own_pages(self):
        social = self.regrouped()[1]['pages'][1]
        tiktok, douyin = social['pages']
        self.assertEqual(tiktok, {'group': 'TikTok', 'pages': ['api-reference/tiktok/videos', {'group': 'TikHub', 'pages': [
            {'group': 'Core', 'pages': ['api-reference/tikhub/get_tikhub-tiktok-one']}]}]})
        # A single structural child is flattened by its path rule.
        self.assertEqual(douyin, {'group': 'Douyin', 'pages': ['api-reference/tikhub/get_tikhub-douyin-one']})

    def test_unmapped_group_goes_to_fallback_category(self):
        other = self.regrouped()[1]['pages'][2]
        self.assertEqual(other, {'group': 'Other', 'icon': 'ellipsis', 'pages': [
            {'group': 'Brand New', 'pages': ['api-reference/brand-new/one']}]})

    def test_platform_regroup_keeps_pages_and_is_a_fixed_point(self):
        groups = self.regrouped()
        self.assertEqual(sorted(nav_pages(groups)), sorted(nav_pages(PLATFORM_LEGACY)))
        again, unmapped = regroup(copy.deepcopy(groups), PLATFORM_CONFIG)
        self.assertEqual((again, unmapped), (groups, []))

    def test_index_lists_platforms_a_to_z_with_category_first_page_and_count(self):
        docs, _ = regroup_docs(docs_for(copy.deepcopy(PLATFORM_LEGACY)), PLATFORM_CONFIG, PLATFORM_LABELS)
        rows = platform_rows(docs, PLATFORM_CONFIG)
        self.assertEqual([(r['name'], r['category'], r['first'], r['count']) for r in rows], [
            ('Amazon', 'Commerce', 'api-reference/amazon/product', 1),
            ('Brand New', 'Other', 'api-reference/brand-new/one', 1),
            ('Douyin', 'Social', 'api-reference/tikhub/get_tikhub-douyin-one', 1),
            ('TikTok', 'Social', 'api-reference/tiktok/videos', 2),
        ])
        en = platform_index(docs, PLATFORM_CONFIG, PLATFORM_LABELS, 'en')
        self.assertIn('| [TikTok](/api-reference/tiktok/videos) | Social | 2 |', en)
        self.assertIn('## D', en)
        zh = platform_index(docs, PLATFORM_CONFIG, PLATFORM_LABELS, 'zh')
        self.assertIn('| [抖音（Douyin）](/zh/api-reference/tikhub/get_tikhub-douyin-one) | 社媒 | 1 |', zh)
        self.assertEqual(sorted(index_pages(docs, PLATFORM_CONFIG, PLATFORM_LABELS)),
                         [INDEX_PAGE + '.mdx', 'zh/' + INDEX_PAGE + '.mdx'])

    def test_category_cards_follow_the_sidebar_with_platforms_and_counts(self):
        docs, _ = regroup_docs(docs_for(copy.deepcopy(PLATFORM_LEGACY)), PLATFORM_CONFIG, PLATFORM_LABELS)
        self.assertEqual([(r['name'], r['icon'], r['first'], r['platforms'], r['count'])
                          for r in category_rows(docs, PLATFORM_CONFIG)], [
            ('Commerce', 'cart-shopping', 'api-reference/amazon/product', ['Amazon'], 1),
            ('Social', 'hashtag', 'api-reference/tiktok/videos', ['TikTok', 'Douyin'], 3),
            ('Other', 'ellipsis', 'api-reference/brand-new/one', ['Brand New'], 1),
        ])
        en = category_cards(docs, PLATFORM_CONFIG, PLATFORM_LABELS, 'en')
        self.assertTrue(en.startswith(CARDS_START + '\n<CardGroup cols={2}>') and en.endswith('</CardGroup>\n' + CARDS_END))
        self.assertIn('  <Card title="Social" icon="hashtag" href="/api-reference/tiktok/videos">\n'
                      '    TikTok and Douyin. 3 endpoints.\n  </Card>', en)
        self.assertIn('    Amazon. 1 endpoint.', en)
        zh = category_cards(docs, PLATFORM_CONFIG, PLATFORM_LABELS, 'zh')
        self.assertIn('  <Card title="社媒" icon="hashtag" href="/zh/api-reference/tiktok/videos">\n'
                      '    TikTok 和抖音，共 3 个端点。', zh)

    def test_card_body_names_six_platforms_then_counts_the_rest(self):
        row = {'platforms': ['Douyin', 'A', 'B', 'C', 'D', 'E', 'F', 'G'], 'count': 1234}
        self.assertEqual(card_body(row, PLATFORM_LABELS, 'en'),
                         'Douyin, A, B, C, D, E, and 2 more platforms. 1,234 endpoints.')
        self.assertEqual(card_body(row, PLATFORM_LABELS, 'zh'), '抖音、A、B、C、D、E 等 8 个平台，共 1,234 个端点。')
        # One name left over is shown rather than counted.
        row['platforms'] = row['platforms'][:7]
        self.assertEqual(card_body(row, PLATFORM_LABELS, 'en'),
                         'Douyin, A, B, C, D, E, and F. 1,234 endpoints.')
        row['platforms'] = ['Amazon', 'Douyin']
        self.assertEqual(card_body(row, PLATFORM_LABELS, 'zh'), 'Amazon 和抖音，共 1,234 个端点。')

    def test_index_pages_refresh_only_the_card_block_of_pages_that_have_one(self):
        docs, _ = regroup_docs(docs_for(copy.deepcopy(PLATFORM_LEGACY)), PLATFORM_CONFIG, PLATFORM_LABELS)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'resources').mkdir()
            (root / 'resources/data-apis.mdx').write_text(f'Intro.\n\n{CARDS_START}\nstale\n{CARDS_END}\n\nOutro.\n')
            (root / 'zh/resources').mkdir(parents=True)
            (root / 'zh/resources/data-apis.mdx').write_text('No card block.\n')
            pages = index_pages(docs, PLATFORM_CONFIG, PLATFORM_LABELS, root)
        self.assertNotIn('zh/resources/data-apis.mdx', pages)
        text = pages['resources/data-apis.mdx']
        self.assertTrue(text.startswith('Intro.\n\n' + CARDS_START + '\n<CardGroup'))
        self.assertTrue(text.endswith(CARDS_END + '\n\nOutro.\n'))
        self.assertNotIn('stale', text)
        self.assertIn('TikTok and Douyin. 3 endpoints.', text)
        # The fallback category holds unsorted platforms; the Data page leaves it out.
        self.assertIn('Brand New', [row['platforms'][0] for row in category_rows(docs, PLATFORM_CONFIG)
                                    if row['name'] == 'Other'])
        self.assertNotIn('title="Other"', text)


# Shelves: a category groups its platforms by type, as aisa-web's catalog does.
SHELF_CONFIG = api_nav_groups.expand_shelves({
    'section': {'name': 'Browse by category', 'icon': 'layer-group'},
    'fallback': 'Other',
    'vendors': ['TikHub'],
    'categories': [
        {'name': 'AIsa APIs', 'icon': 'cubes', 'top': True, 'groups': ['AIsa Social']},
        {'name': 'Social', 'icon': 'hashtag', 'shelves': [
            {'name': 'Chinese platforms', 'groups': ['Douyin']},
            {'name': 'Global platforms', 'groups': ['X (Twitter)', 'TikTok']},
        ]},
        {'name': 'Other', 'icon': 'ellipsis', 'groups': []},
    ],
    'groups': {'TikHub API': {'category': 'Social', 'group': 'Douyin'}},
    'pages': [{'prefix': 'api-reference/tikhub/get_tikhub-tiktok-', 'category': 'Social', 'group': 'TikTok',
               'subgroup': 'TikHub'}],
})

SHELF_LABELS = {
    'Browse by category': '按分类浏览', 'AIsa APIs': 'AIsa 自有 API', 'AIsa Social': 'AIsa Social', 'Social': '社媒',
    'Chinese platforms': '中国平台', 'Global platforms': '海外平台', 'Douyin': '抖音', 'X (Twitter)': 'X (Twitter)',
    'TikTok': 'TikTok', 'TikHub': 'TikHub', 'Other': '其他',
}

SHELF_LEGACY = [
    {'group': 'AIsa APIs', 'icon': 'cubes', 'pages': [
        {'group': 'Tasks', 'pages': [{'group': 'Ads', 'pages': ['tasks/ads-search']}]},
        {'group': 'AIsa Social', 'pages': ['api-reference/aisa-social/post']},
    ]},
    {'group': 'TikHub API', 'pages': ['api-reference/tikhub/get_tikhub-douyin-one',
                                      'api-reference/tikhub/get_tikhub-tiktok-one']},
    {'group': 'TikTok', 'pages': ['api-reference/tiktok/videos']},
    {'group': 'X (Twitter)', 'pages': ['api-reference/twitter/user']},
]


class ShelfTests(unittest.TestCase):
    def regrouped(self):
        groups, unmapped = regroup(copy.deepcopy(SHELF_LEGACY), SHELF_CONFIG)
        self.assertEqual(unmapped, [])
        return groups

    def test_a_category_holds_its_platforms_in_shelves_in_configured_order(self):
        social = self.regrouped()[1]['pages'][0]
        self.assertEqual(social['group'], 'Social')
        self.assertEqual([(s['group'], [p['group'] for p in s['pages']]) for s in social['pages']],
                         [('Chinese platforms', ['Douyin']), ('Global platforms', ['X (Twitter)', 'TikTok'])])
        # Vendors still follow a platform's own pages inside a shelf.
        tiktok = social['pages'][1]['pages'][1]
        self.assertEqual(tiktok['pages'], ['api-reference/tiktok/videos', {'group': 'TikHub', 'pages': [
            'api-reference/tikhub/get_tikhub-tiktok-one']}])

    def test_shelf_regroup_keeps_pages_and_is_a_fixed_point(self):
        groups = self.regrouped()
        self.assertEqual(sorted(nav_pages(groups)), sorted(nav_pages(SHELF_LEGACY)))
        self.assertEqual(regroup(copy.deepcopy(groups), SHELF_CONFIG), (groups, []))

    def test_locate_creates_the_shelf_level_in_both_languages(self):
        groups = []
        for page, group in (('x/one', 'X (Twitter)'), ('douyin/one', 'Douyin')):
            api_nav_groups.locate(groups, SHELF_CONFIG, {'category': 'Social', 'group': group},
                                  lambda name: SHELF_LABELS[name]).append(page)
        self.assertEqual(groups, [{'group': '按分类浏览', 'icon': 'layer-group', 'pages': [
            {'group': '社媒', 'icon': 'hashtag', 'pages': [
                {'group': '中国平台', 'pages': [{'group': '抖音', 'pages': ['douyin/one']}]},
                {'group': '海外平台', 'pages': [{'group': 'X (Twitter)', 'pages': ['x/one']}]},
            ]}]}])

    def test_rows_and_cards_read_platforms_through_shelves(self):
        docs, _ = regroup_docs(docs_for(copy.deepcopy(SHELF_LEGACY)), SHELF_CONFIG, SHELF_LABELS)
        self.assertEqual([(r['name'], r['category']) for r in platform_rows(docs, SHELF_CONFIG)],
                         [('Douyin', 'Social'), ('TikTok', 'Social'), ('X (Twitter)', 'Social')])
        row = next(r for r in category_rows(docs, SHELF_CONFIG) if r['name'] == 'Social')
        self.assertEqual((row['shelves'], row['platforms'], row['count']),
                         (['Chinese platforms', 'Global platforms'], ['Douyin', 'X (Twitter)', 'TikTok'], 4))
        self.assertEqual(card_body(row, SHELF_LABELS, 'en'),
                         'Chinese platforms · Global platforms. 3 platforms, 4 endpoints.')
        self.assertEqual(card_body(row, SHELF_LABELS, 'zh'), '中国平台 · 海外平台。共 3 个平台、4 个端点。')

    def test_groups_the_config_does_not_name_keep_their_chinese_names(self):
        docs = docs_for(copy.deepcopy(SHELF_LEGACY))
        zh = api_groups(docs, 'zh')
        zh[0]['pages'][0]['group'], zh[0]['pages'][0]['pages'][0]['group'] = '任务', '广告投放'
        docs, _ = regroup_docs(docs, SHELF_CONFIG, SHELF_LABELS)
        aisa = api_groups(docs, 'zh')[0]
        self.assertEqual((aisa['group'], aisa['pages'][0]['group'], aisa['pages'][0]['pages'][0]['group']),
                         ('AIsa 自有 API', '任务', '广告投放'))
        self.assertEqual(aisa['pages'][0]['pages'][0]['pages'], ['zh/tasks/ads-search'])

    def test_config_rejects_bad_shelves(self):
        cases = [
            ({'name': 'Social', 'shelves': [{'name': 'A', 'groups': ['Douyin']}, {'name': 'A', 'groups': ['TikTok']}]},
             'distinct names'),
            ({'name': 'Social', 'shelves': [{'name': 'A', 'groups': []}]}, 'at least one group'),
            ({'name': 'Social', 'shelves': [{'name': 'Douyin', 'groups': ['Douyin']}]}, 'clash'),
            ({'name': 'Social', 'groups': ['TikTok'], 'shelves': [{'name': 'A', 'groups': ['Douyin']}]},
             'shelves only'),
        ]
        for category, message in cases:
            config = copy.deepcopy(SHELF_CONFIG)
            config['categories'][1] = {'icon': 'hashtag', **category}
            config['groups'] = {}
            config['pages'] = []
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                api_nav_groups.validate(api_nav_groups.expand_shelves(config))
        config = copy.deepcopy(SHELF_CONFIG)
        config['categories'][2]['shelves'] = [{'name': 'Unsorted', 'groups': ['Brand New']}]
        config['categories'][2]['groups'] = ['Brand New']
        with self.assertRaisesRegex(ValueError, 'fallback'):
            api_nav_groups.validate(config)


# `operations` rules split one provider's endpoints across platforms by path.
OPERATION_CONFIG = copy.deepcopy(PLATFORM_CONFIG)
OPERATION_CONFIG['first_party'] = ['AIsa Social']
OPERATION_CONFIG['categories'][1]['groups'] += ['1688', 'AIsa commerce']
OPERATION_CONFIG['categories'][2]['groups'] += ['AIsa Social']
OPERATION_CONFIG['operations'] = [
    {'spec': 'aisa-commerce', 'pattern': '^/commerce/amazon/', 'category': 'Commerce', 'group': 'Amazon'},
    {'spec': 'aisa-commerce', 'pattern': '^/commerce/1688/', 'category': 'Commerce', 'group': '1688'},
    {'spec': 'aisa-social', 'pattern': '^/social/tiktok/', 'category': 'Social', 'group': 'TikTok', 'subgroup': 'AIsa Social'},
    {'spec': 'aisa-social', 'pattern': '^/social/posts', 'category': 'Social', 'group': 'AIsa Social', 'subgroup': 'Posts'},
    {'spec': 'aisa-social', 'pattern': '^/social/accounts', 'category': 'Social', 'group': 'AIsa Social', 'subgroup': 'Accounts'},
]

OPERATION_LABELS = {**PLATFORM_LABELS, '1688': '1688', 'AIsa commerce': 'AIsa 电商', 'AIsa Social': 'AIsa Social',
                    'Posts': '帖子', 'Accounts': '账户', 'Misc': '其他接口'}

OPERATION_LEGACY = PLATFORM_LEGACY[:4] + [
    {'group': 'AIsa commerce', 'pages': [
        'api-reference/aisa-commerce/get_amazon-search', 'api-reference/aisa-commerce/get_1688-search',
        'api-reference/aisa-commerce/get_status']},
    {'group': 'AIsa Social', 'pages': [
        {'group': 'Misc', 'pages': ['api-reference/aisa-social/get_tiktok-insights']},
        'api-reference/aisa-social/get_accounts', 'api-reference/aisa-social/post_posts']},
]

OPERATIONS = {
    'api-reference/aisa-commerce/get_amazon-search': ('aisa-commerce', '/commerce/amazon/search'),
    'api-reference/aisa-commerce/get_1688-search': ('aisa-commerce', '/commerce/1688/search'),
    'api-reference/aisa-commerce/get_status': ('aisa-commerce', '/status'),
    'api-reference/aisa-social/get_tiktok-insights': ('aisa-social', '/social/tiktok/insights'),
    'api-reference/aisa-social/get_accounts': ('aisa-social', '/social/accounts'),
    'api-reference/aisa-social/post_posts': ('aisa-social', '/social/posts'),
    # The same path in another document does not match a rule for this one.
    'api-reference/amazon/product': ('amazon', '/commerce/1688/product'),
}


class OperationRuleTests(unittest.TestCase):
    def regrouped(self):
        groups, unmapped = regroup(copy.deepcopy(OPERATION_LEGACY), OPERATION_CONFIG, OPERATIONS)
        self.assertEqual(unmapped, [])
        return {c['group']: c for c in groups[1]['pages']}

    def test_operation_rules_move_a_providers_pages_to_their_platforms(self):
        commerce = self.regrouped()['Commerce']
        self.assertEqual(commerce['pages'], [
            {'group': 'Amazon', 'pages': ['api-reference/amazon/product', 'api-reference/aisa-commerce/get_amazon-search']},
            {'group': '1688', 'pages': ['api-reference/aisa-commerce/get_1688-search']},
            {'group': 'AIsa commerce', 'pages': ['api-reference/aisa-commerce/get_status']},
        ])

    def test_a_page_leaves_its_kept_subgroup_and_an_empty_subgroup_is_dropped(self):
        social = self.regrouped()['Social']
        aisa = next(g for g in social['pages'] if g['group'] == 'AIsa Social')
        self.assertEqual([g['group'] for g in aisa['pages']], ['Posts', 'Accounts'])
        self.assertNotIn('Misc', json.dumps(social))

    def test_first_party_subgroups_sit_between_own_pages_and_vendors(self):
        social = self.regrouped()['Social']
        self.assertEqual([g['group'] for g in social['pages']], ['TikTok', 'Douyin', 'AIsa Social'])
        tiktok = social['pages'][0]['pages']
        self.assertEqual(tiktok[0], 'api-reference/tiktok/videos')
        self.assertEqual([g['group'] for g in tiktok[1:]], ['AIsa Social', 'TikHub'])
        self.assertEqual(tiktok[1]['pages'], ['api-reference/aisa-social/get_tiktok-insights'])

    def test_operation_regroup_keeps_pages_and_is_a_fixed_point(self):
        groups, _ = regroup(copy.deepcopy(OPERATION_LEGACY), OPERATION_CONFIG, OPERATIONS)
        self.assertEqual(sorted(nav_pages(groups)), sorted(nav_pages(OPERATION_LEGACY)))
        again, unmapped = regroup(copy.deepcopy(groups), OPERATION_CONFIG, OPERATIONS)
        self.assertEqual((again, unmapped), (groups, []))

    def test_regroup_docs_reads_operations_from_page_frontmatter(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for page, (spec, path) in OPERATIONS.items():
                (root / page).parent.mkdir(parents=True, exist_ok=True)
                (root / (page + '.mdx')).write_text(f'---\nopenapi: "openapi/{spec}.json GET {path}"\n---\n')
            docs, _ = regroup_docs(docs_for(copy.deepcopy(OPERATION_LEGACY)), OPERATION_CONFIG, OPERATION_LABELS, root)
        expected, _ = regroup(copy.deepcopy(OPERATION_LEGACY), OPERATION_CONFIG, OPERATIONS)
        self.assertEqual(api_groups(docs, 'en'), expected)
        zh_social = api_groups(docs, 'zh')[1]['pages'][1]
        self.assertEqual([g['group'] for g in zh_social['pages'][-1]['pages']], ['帖子', '账户'])

    def test_nested_subgroups_follow_the_configured_order_then_rule_order(self):
        config = copy.deepcopy(OPERATION_CONFIG)
        config['categories'][2]['subgroups'] = {'AIsa Social': ['Accounts', 'TikTok']}
        config['operations'][2] = {'spec': 'aisa-social', 'pattern': '^/social/tiktok/', 'category': 'Social',
                                   'group': 'AIsa Social', 'subgroup': 'TikTok'}
        config['operations'] += [
            {'spec': 'aisa-social', 'pattern': '^/social/x/posts', 'category': 'Social',
             'group': 'AIsa Social', 'subgroup': ['X', 'Posts']},
            {'spec': 'aisa-social', 'pattern': '^/social/x/', 'category': 'Social',
             'group': 'AIsa Social', 'subgroup': ['X', 'Accounts']},
        ]
        groups = []
        for path in ('/social/x/users', '/social/x/posts', '/social/tiktok/one', '/social/posts', '/social/accounts'):
            target = api_nav_groups.operation_target(config, ('aisa-social', path))
            api_nav_groups.locate(groups, config, target).append(path)
        api_nav_groups.validate(config)
        social = groups[0]['pages'][0]
        self.assertEqual([g['group'] for g in social['pages']], ['AIsa Social'])
        aisa = social['pages'][0]
        # Listed subgroups first, then the others in rule order; rule order alone
        # would put TikTok before Posts and Accounts.
        self.assertEqual([g['group'] for g in aisa['pages']], ['Accounts', 'TikTok', 'Posts', 'X'])
        self.assertEqual(aisa['pages'][3]['pages'], [
            {'group': 'Posts', 'pages': ['/social/x/posts']},
            {'group': 'Accounts', 'pages': ['/social/x/users']},
        ])

    def test_config_rejects_a_bad_subgroup_or_subgroup_order(self):
        rule = {'spec': 'aisa-social', 'pattern': '^/x', 'category': 'Social', 'group': 'AIsa Social'}
        for broken in ({**rule, 'subgroup': []}, {**rule, 'subgroup': ['X', 1]}, {**rule, 'subgroup': 7}):
            config = copy.deepcopy(OPERATION_CONFIG)
            config['operations'].append(broken)
            with self.assertRaisesRegex(ValueError, 'name or a list of names'):
                api_nav_groups.validate(config)
        config = copy.deepcopy(OPERATION_CONFIG)
        config['categories'][2]['subgroups'] = {'Unlisted': ['Accounts']}
        with self.assertRaisesRegex(ValueError, 'unlisted group'):
            api_nav_groups.validate(config)

    def test_config_rejects_an_operation_rule_without_a_spec_or_pattern(self):
        for broken in ({'pattern': '^/x', 'category': 'Commerce'}, {'spec': 'x', 'category': 'Commerce'}):
            config = copy.deepcopy(OPERATION_CONFIG)
            config['operations'].append(broken)
            with self.assertRaisesRegex(ValueError, 'spec and a pattern'):
                api_nav_groups.validate(config)


class PlatformPlacementTests(GeneratePagesPlacementTests):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'openapi').mkdir()
        (self.root / 'translations').mkdir()
        (self.root / 'openapi/nav-groups.json').write_text(json.dumps(PLATFORM_CONFIG))
        (self.root / 'translations/openapi-nav-zh.json').write_text(json.dumps(PLATFORM_LABELS, ensure_ascii=False))
        groups, _ = regroup(copy.deepcopy(PLATFORM_LEGACY[:4]), PLATFORM_CONFIG)
        docs, _ = regroup_docs(docs_for(groups), PLATFORM_CONFIG, PLATFORM_LABELS)
        (self.root / 'docs.json').write_text(json.dumps(docs, ensure_ascii=False))

    def page_document(self, title, path):
        return {'openapi': '3.1.0', 'info': {'title': title, 'x-aisa-document': {'document_hash': 'h'}},
                'paths': {path: {'get': {'operationId': 'one', 'responses': {'200': {'description': 'OK'}}}}}}

    def test_unmapped_provider_goes_to_fallback_category_in_both_languages(self):
        docs = self.generate('Unmapped Provider')
        en, zh = api_groups(docs, 'en'), api_groups(docs, 'zh')
        self.assertEqual([g['group'] for g in en], ['Overview', 'Browse by category'])
        self.assertEqual(en[1]['pages'][-1]['pages'], [{'group': 'Unmapped Provider', 'pages': ['api-reference/fixture/one']}])
        self.assertEqual(zh[1]['group'], '按分类浏览')
        self.assertEqual(zh[1]['pages'][-1]['group'], '其他')
        self.assertEqual(zh[1]['pages'][-1]['pages'][0]['pages'], ['zh/api-reference/fixture/one'])

    def test_page_rule_places_a_vendor_page_on_its_platform_before_title_mapping(self):
        from pull_openapi import generate_pages
        (self.root / 'api-reference/tikhub').mkdir(parents=True)
        changes = {}
        # The page name comes from the existing operation page, so make one.
        (self.root / 'api-reference/tikhub/get_tikhub-tiktok-two.mdx').write_text(
            '---\ntitle: Two\nopenapi: "openapi/tikhub.json GET /tiktok/two"\nx-aisa-operation-id: "one"\n---\n')
        generate_pages(self.root, 'tikhub', self.page_document('TikHub API', '/tiktok/two'), changes)
        docs = json.loads(changes[self.root / 'docs.json'])
        tiktok = api_groups(docs, 'en')[1]['pages'][1]['pages'][0]
        self.assertEqual(tiktok['pages'][0], 'api-reference/tiktok/videos')
        self.assertEqual(tiktok['pages'][1]['group'], 'TikHub')
        self.assertEqual(tiktok['pages'][1]['pages'][-1], 'api-reference/tikhub/get_tikhub-tiktok-two')

    def test_operation_rule_places_a_new_page_by_its_path(self):
        (self.root / 'openapi/nav-groups.json').write_text(json.dumps(OPERATION_CONFIG))
        (self.root / 'translations/openapi-nav-zh.json').write_text(json.dumps(OPERATION_LABELS, ensure_ascii=False))
        (self.root / 'api-reference/aisa-commerce').mkdir(parents=True)
        (self.root / 'api-reference/aisa-commerce/get_amazon-two.mdx').write_text(
            '---\ntitle: Two\nopenapi: "openapi/aisa-commerce.json GET /commerce/amazon/two"\nx-aisa-operation-id: "one"\n---\n')
        changes = {}
        generate_pages(self.root, 'aisa-commerce', self.page_document('AIsa commerce', '/commerce/amazon/two'), changes)
        docs = json.loads(changes[self.root / 'docs.json'])
        amazon = api_groups(docs, 'en')[1]['pages'][0]['pages'][0]
        self.assertEqual(amazon, {'group': 'Amazon', 'pages': [
            'api-reference/amazon/product', 'api-reference/aisa-commerce/get_amazon-two']})
        zh_amazon = api_groups(docs, 'zh')[1]['pages'][0]['pages'][0]
        self.assertEqual(zh_amazon['pages'][-1], 'zh/api-reference/aisa-commerce/get_amazon-two')
        self.assertNotIn('AIsa commerce', [g['group'] for g in api_groups(docs, 'en')[1]['pages'][0]['pages']])

    # The inherited tests assume the flat fixture configuration.
    test_mapped_provider_creates_vendor_subgroup_in_category_order = None
    test_mapped_provider_reuses_existing_nested_group = None
    test_new_category_is_inserted_in_configured_position = None
    test_unmapped_provider_falls_back_to_top_level_group = None
    test_without_config_titles_append_top_level_groups = None


if __name__ == '__main__':
    unittest.main()

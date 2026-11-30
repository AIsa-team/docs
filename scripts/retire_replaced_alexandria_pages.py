"""Remove reviewed brand pages when the verified release publishes their replacements."""
import hashlib
import json
from pathlib import Path

import yaml

from publication_surface import frontmatter
from pull_openapi import remove_disabled_navigation


REVIEW = 'docs/current-source-review-20261112/provider-contract-review.json'
# The approved 2,063 method/path/selector triples from the November production review.
APPROVED_SHA256 = 'f7f8f2ad024b94dcaad01bafa98ab1b2253c3907e83408abde291693961b2e91'
PROVIDER = 'firecrawl-alexandria'


def reviewed_routes(root):
    rows = json.loads((root / REVIEW).read_bytes())['operations']
    triples = sorted((row['method'], row['path'], row['upstream_selector'])
                     for row in rows if row['provider'] == PROVIDER)
    raw = json.dumps(triples, separators=(',', ':')).encode()
    if hashlib.sha256(raw).hexdigest() != APPROVED_SHA256:
        raise ValueError('Alexandria retirement review has changed')
    return {(method, path): selector for method, path, selector in triples}


def remove_replaced_pages(root, gaps, approved, customer_paths):
    """Leave unproven gaps for the normal failure report. Plan all deletions first."""
    removed = set()
    remaining = []
    for gap in gaps:
        path, method = gap['path'], gap['method']
        selector = approved.get((method, path))
        replacement = '/apis/v1/firecrawl-alexandria/' + selector.replace('#', '/', 1) if selector else ''
        operation = customer_paths.get(replacement, {}).get(method.lower(), {})
        if (not selector or method.lower() in customer_paths.get(path, {})
                or operation.get('operationId') != selector or operation.get('x-aisa-status') != 'enabled'):
            remaining.append(gap)
            continue
        en = Path(gap['page'])
        zh = Path('zh') / en
        for relative, locale in ((en, ''), (zh, 'zh/')):
            page = root / relative
            header = yaml.safe_load(frontmatter(page.read_text()) or '{}')
            refs = {f'{family}/{locale}{gap["provider"]}.json {method} {path}'
                    for family in ('openapi', 'openapi-public')}
            if (header.get('openapi') not in refs or header.get('x-aisa-operation-id') != gap['operation_id']
                    or not header.get('x-aisa-generated-description-sha256')):
                raise ValueError(f'Unexpected historical page binding: {relative}')
        removed.update((en, zh))

    if removed:
        nav_path = root / 'docs.json'
        nav = json.loads(nav_path.read_bytes())
        hidden = {page.with_suffix('').as_posix() for page in removed}
        for language in nav['navigation']['languages']:
            for tab in language.get('tabs', []):
                for key in ('groups', 'pages'):
                    if key in tab:
                        tab[key] = remove_disabled_navigation(tab[key], hidden)
        nav_path.write_text(json.dumps(nav, indent=2, ensure_ascii=False) + '\n')
        for page in removed:
            (root / page).unlink()
    return remaining, sorted(page.as_posix() for page in removed)


def retire(root, facts, report):
    if not report['missing_pages']:
        return
    customer_paths = json.loads((facts / 'contracts/openapi.json').read_bytes())['paths']
    remaining, removed = remove_replaced_pages(root, report['missing_pages'], reviewed_routes(root), customer_paths)
    report['missing_pages'] = remaining
    report['removed_alexandria_pages'] = removed
    print(f'Removed {len(removed)} reviewed EN/ZH pages whose replacements are published.')

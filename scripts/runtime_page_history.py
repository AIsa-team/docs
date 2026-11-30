"""Check published English page bindings against an acquired canonical release."""
import argparse
import json
from pathlib import Path
import re

import yaml

from compose_openapi import METHODS
from publication_surface import frontmatter
from retirement_pages import retirement_rows


def assess(root, facts):
    # Native declarations also include disabled operations that can be absent
    # from the customer aggregate. A moved identity or alias can still be rebound.
    identities = set()
    routes = {}
    states = {}
    for source in sorted((facts / 'contracts/native').glob('*.json')):
        document = json.loads(source.read_bytes())
        paths = document['paths']
        routes[source.stem] = {(method.upper(), path) for path, item in paths.items()
                               for method in item if method in METHODS}
        states[source.stem] = document['info'].get('x-aisa-document', {}).get('publication_state')
        for item in paths.values():
            for method, operation in item.items():
                if method in METHODS:
                    identities.add(operation['operationId'])
                    identities.update(alias['operation_id'] for alias in
                                      operation.get('x-aisa-identity', {}).get('historical_aliases', []))
    if not routes:
        raise ValueError('Expected acquired canonical native documents')

    retirements = retirement_rows(root)
    gaps = []
    for page in sorted((root / 'api-reference').rglob('*.mdx')):
        header = frontmatter(page.read_text())
        # Description-bearing pages survive disappeared_generated_pages.
        if not header or 'x-aisa-generated-description-sha256:' not in header:
            continue
        meta = yaml.safe_load(header)
        operation_id = meta.get('x-aisa-operation-id')
        if not operation_id or operation_id in identities:
            continue
        match = re.fullmatch(r'openapi(?:-public)?/([\w.-]+)\.json ([A-Z]+) (\S+)', meta.get('openapi') or '')
        if not match:
            continue
        provider, method, path = match.groups()
        if provider not in routes or (method, path) in routes[provider] or (method, path) in retirements:
            continue
        gaps.append({'page': page.relative_to(root).as_posix(), 'provider': provider,
                     'contract': meta['openapi'].split()[0], 'method': method, 'path': path,
                     'operation_id': operation_id,
                     'publication_state': states[provider],
                     'empty_native': not routes[provider],
                     'provider_facts_present': (facts / 'providers' / (provider + '.json')).is_file()})
    return {'artifact_revision': json.loads((facts / 'current-before.json').read_bytes())['artifact_revision'],
            'missing_pages': gaps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--facts-dir', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--remove-replaced-alexandria', action='store_true')
    args = parser.parse_args()
    report = assess(args.root, args.facts_dir)
    if args.remove_replaced_alexandria:
        from retire_replaced_alexandria_pages import retire
        retire(args.root, args.facts_dir, report)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    rows = report['missing_pages']
    print(f"{len(rows)} published English page bindings missing across "
          f"{len({row['provider'] for row in rows})} providers in {report['artifact_revision']}.")
    return int(bool(rows))


if __name__ == '__main__':
    raise SystemExit(main())

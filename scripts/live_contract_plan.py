#!/usr/bin/env python3
"""Decide whether the Docs contract mirrors need a rebuild.

The input key combines three hashes, so a tick with nothing new is a no-op:
- the live Services contract content: the sorted "name sha256" pairs listed by
  /public/api-contract/current, excluding generation and other metadata;
- the live category content, excluding cache and provider update timestamps;
- Docs' own generator inputs: every tracked file except the generated mirror
  outputs, with the registry and navigation rules counted as inputs.

Network failures are retried and then reported with exit status 2, so the
workflow can warn and try again on the next tick.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

CURRENT = '/public/api-contract/current'
CATEGORY = '/info/apis/category'
HEX64 = re.compile(r'[0-9a-f]{64}')
# Paths the compose job writes and commits. Everything else that Git tracks is a
# generator input. Keep registry and navigation rules even under openapi/.
OUTPUTS = ('openapi/', 'api-reference/', 'zh/api-reference/', 'docs.json', 'llms.txt',
           'openapi.yaml', 'docs/publication/', 'discovery/payment-evidence.json',
           'discovery/openapi.json', 'tasks/', 'zh/tasks/', 'docs/task-runtime.json',
           'openapi-public/')
INPUT_OVERRIDES = ('openapi/registry.yaml', 'openapi/nav-groups.json')
MAX_BYTES = 16 << 20


class Unavailable(Exception):
    """The live contract could not be read; retry on the next tick."""


def fetch(base_url, path, attempts=3, timeout=30, sleep=time.sleep):
    opener = build_opener(ProxyHandler({}))
    last = None
    for attempt in range(attempts):
        try:
            request = Request(base_url.rstrip('/') + path, headers={'Accept': 'application/json'})
            with opener.open(request, timeout=timeout) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise Unavailable(path + ' exceeds the byte limit')
            return json.loads(raw)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last = exc
            if attempt + 1 < attempts:
                sleep(5 * (attempt + 1))
    raise Unavailable(f'{path}: {type(last).__name__}')


def content_hash(index):
    """sha256 over the sorted "name sha256" lines of every listed file."""
    files = index.get('files') if isinstance(index, dict) else None
    if not isinstance(files, list) or not files:
        raise ValueError('contract index lists no files')
    rows = set()
    for row in files:
        name, digest = (row.get('name'), row.get('sha256')) if isinstance(row, dict) else (None, None)
        if not isinstance(name, str) or not name or not HEX64.fullmatch(str(digest)):
            raise ValueError('invalid contract index entry')
        rows.add((name, digest))
    if len(rows) != len(files) or len({name for name, _ in rows}) != len(rows):
        raise ValueError('duplicate contract index entry')
    digest = hashlib.sha256()
    for name, sha in sorted(rows):
        digest.update(f'{name} {sha}\n'.encode())
    return digest.hexdigest()


def category_hash(category):
    """Hash scheduling inputs without changing the formal acquisition evidence."""
    if not isinstance(category, dict) or not isinstance(category.get('apis'), list):
        raise ValueError('invalid category response')
    if any(not isinstance(provider, dict) for provider in category['apis']):
        raise ValueError('invalid category provider')
    content = {key: value for key, value in category.items() if key != 'cached_at'}
    content['apis'] = [{key: value for key, value in provider.items() if key != 'updated_at'}
                       for provider in category['apis']]
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def is_input(path):
    return path in INPUT_OVERRIDES or not path.startswith(OUTPUTS)


def docs_inputs(root):
    listing = subprocess.check_output(['git', 'ls-tree', '-r', 'HEAD'], cwd=root, text=True, timeout=120)
    kept = [line for line in listing.splitlines() if is_input(line.split('\t', 1)[1])]
    return hashlib.sha256(('\n'.join(kept) + '\n').encode()).hexdigest()


def input_key(contract, category, docs):
    return hashlib.sha256(f'contract {contract}\ncategory {category}\ndocs {docs}\n'.encode()).hexdigest()


def plan(index, category, docs):
    contract, live_category = content_hash(index), category_hash(category)
    return {'input_key': input_key(contract, live_category, docs), 'contract_hash': contract,
            'category_hash': live_category, 'docs_inputs': docs,
            'artifact_revision': index.get('artifact_revision', ''),
            'generation': index.get('generation', 0)}


def publication_release(root):
    """Bind completed-input caches to the publication the site currently serves."""
    path = root / 'docs/publication/current.json'
    if not path.exists():
        return 'unpublished'
    current = json.loads(path.read_text())
    revision = current.get('contract_release', '')
    if current.get('status') != 'passed' or not HEX64.fullmatch(revision):
        raise Unavailable('Docs formal publication is invalid')
    return revision


def published_input_key(root, category_path):
    """Record the inputs actually published, even if Runtime advanced after plan."""
    from fetch_runtime_release import category_content
    receipt = json.loads((root / 'docs/publication/runtime-acquisition.json').read_text())
    category_raw = category_path.read_bytes()
    if hashlib.sha256(category_content(category_raw)).hexdigest() != receipt['category_content_sha256']:
        raise Unavailable('Acquired category differs from the published receipt')
    return input_key(content_hash({'files': receipt['manifest_files']}),
                     category_hash(json.loads(category_raw)), docs_inputs(root))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='https://api.aisa.one')
    parser.add_argument('--root', type=Path, default=Path('.'))
    parser.add_argument('--github-output', type=Path, help='append key=value outputs for GitHub Actions')
    args = parser.parse_args(argv)
    try:
        index = fetch(args.base_url, CURRENT)
        if not isinstance(index, dict) or index.get('fresh') is not True:
            # Runtime is recompiling; wait for the next tick instead of failing.
            raise Unavailable(CURRENT + ' is not fresh')
        result = plan(index, fetch(args.base_url, CATEGORY), docs_inputs(args.root))
        result['publication_release'] = publication_release(args.root)
    except Unavailable as exc:
        print(json.dumps({'available': False, 'reason': str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    if args.github_output:
        with args.github_output.open('a') as output:
            for key in ('input_key', 'contract_hash', 'artifact_revision', 'generation', 'publication_release'):
                output.write(f'{key}={result[key]}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())

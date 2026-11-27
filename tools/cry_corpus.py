"""Fetch the pinned public benchmark subset. Source audio stays in the chosen local directory."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen

ESC = 'karolpiczak/ESC-50/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6'
DONATE = 'gveres/donateacry-corpus/6baf5aca0460964ad072653585837f968a87c2af'
CONTROLS = {'rain', 'dog', 'cat', 'siren', 'vacuum_cleaner', 'laughing', 'washing_machine', 'clock_alarm'}


def fetch(url):
    for attempt in range(4):
        try:
            with urlopen(url, timeout=45) as response:
                return response.read()
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('--esc-cache', type=Path)
    p.add_argument('--replication', action='store_true', help='Next 60 donation IDs and new negative ESC source recordings in folds 4–5')
    args = p.parse_args()
    folder = args.folder
    folder.mkdir(parents=True, exist_ok=True)
    rows = csv.DictReader(fetch(f'https://raw.githubusercontent.com/{ESC}/meta/esc50.csv').decode().splitlines())
    groups = {}
    records = []
    for row in rows:
        name, category, fold = row['filename'], row['category'], int(row['fold'])
        group = groups.setdefault((fold, category), [])
        cry = category == 'crying_baby'
        original = cry or (not group and category in CONTROLS)
        limit = 4 if args.replication else 2
        if not cry and (len(group) >= limit or row['src_file'] in group):
            continue
        group.append(row['src_file'])
        if args.replication and (cry or fold < 4 or len(group) <= 2):
            continue
        records.append(dict(file=name, cohort='esc', fold=fold, label=int(cry), category=category,
                            original=original, url=f'https://raw.githubusercontent.com/{ESC}/audio/{name}'))
    repo, sha = DONATE.rsplit('/', 1)
    tree = json.loads(fetch(f'https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1'))
    paths = sorted(item['path'] for item in tree['tree'] if item['path'].startswith('donateacry_corpus_cleaned_') and item['path'].endswith('.wav'))
    unique = {}
    for path in paths:
        name = Path(path).name
        unique.setdefault(name[:36].lower(), path)
    ordered = sorted(unique, key=lambda uid: hashlib.sha256(uid.encode()).digest())
    for uid in (ordered[60:120] if args.replication else ordered[:60]):
        path = unique[uid]
        records.append(dict(file='donate-' + Path(path).name, cohort='donate', fold=0, label=1,
                            category='cry', original=False, url=f'https://raw.githubusercontent.com/{DONATE}/{path}'))

    def download(row):
        target = folder / row['file']
        cache = args.esc_cache / row['file'] if args.esc_cache else None
        if target.exists():
            data = target.read_bytes()
        else:
            data = cache.read_bytes() if cache and cache.exists() else fetch(row['url'])
            if data[:4] != b'RIFF':
                raise ValueError(row['file'])
            target.write_bytes(data)
        row['sha256'] = hashlib.sha256(data).hexdigest()
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(download, records))
    (folder / 'manifest.json').write_text(json.dumps(records, indent=1), encoding='utf8')
    print('WAVs', len(records), flush=True)


if __name__ == '__main__':
    main()

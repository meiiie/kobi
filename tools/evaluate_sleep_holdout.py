"""Test fixed RGB pooling and thresholds on fresh clips from seven held-out SmallSleeps subjects."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from audit_infant_vision import SLEEP
from cry_corpus import fetch
from sleep_features import pool_stacks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('previous_scores', type=Path)
    parser.add_argument('--include-flow', action='store_true', help='Score matched flow-only and RGB+flow means on the same holdout')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    prior = {r['clip'] for r in json.loads(args.previous_scores.read_text(encoding='utf-8'))}
    repo, sha = SLEEP.rsplit('/', 1)
    tree = json.loads(fetch(f'https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1'))
    if tree['truncated']:
        raise ValueError('Incomplete input manifest')
    blobs = [b for b in tree['tree'] if b['path'].startswith('extracted_features/') and b['path'].endswith('_rgb.npy')]
    def subject(b):
        return int(Path(b['path']).stem.split('_')[0])
    test_subjects = {subject(b) for b in blobs if b['path'].startswith('extracted_features/test/')}
    seen = {b['sha'] for b in blobs if Path(b['path']).stem in prior}
    train = {}
    groups = defaultdict(list)
    for b in blobs:
        stem = Path(b['path']).stem
        if subject(b) not in test_subjects and stem in prior:
            train.setdefault(b['sha'], b)
        if b['path'].startswith('extracted_features/test/') and b['sha'] not in seen:
            _, label, purity, *_ = stem.split('_')
            groups[(subject(b), label, purity)].append(b)
            seen.add(b['sha'])
    test = [b for key in sorted(groups) for b in sorted(groups[key],
            key=lambda entry: hashlib.sha256(entry['path'].encode()).digest())[:4]]
    if (len(train), len(test_subjects), len(test)) != (240, 7, 168):
        raise ValueError('Unexpected cohort sizes')
    samples = [*train.values(), *test]
    def load(b):
        url = 'https://raw.githubusercontent.com/' + SLEEP + '/' + b['path']
        path = args.cache / hashlib.sha256(url.encode()).hexdigest()
        data = path.read_bytes() if path.exists() else fetch(url)
        if hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() != b['sha']:
            raise ValueError('Feature checksum mismatch')
        if not path.exists():
            path.write_bytes(data)
        return np.load(BytesIO(data), allow_pickle=False)
    with ThreadPoolExecutor(max_workers=8) as pool:
        matrices = list(pool.map(load, samples))
    n = len(train)
    y = np.array([Path(b['path']).stem.split('_')[1] == 'wake' for b in samples])
    rows = [dict(clip=Path(b['path']).stem, subject=subject(b), state='wake' if truth else 'sleep',
                 purity=int(Path(b['path']).stem.split('_')[2])) for b, truth in zip(test, y[n:])]
    rgb = np.stack([pool_stacks(matrix, 'mean') for matrix in matrices])
    designs = {'mean':rgb, 'temporal':np.stack([pool_stacks(matrix, 'temporal') for matrix in matrices])}
    if args.include_flow:
        by_path = {b['path']: b for b in tree['tree']}
        partners = [by_path[b['path'].removesuffix('_rgb.npy')+'_flow.npy'] for b in samples]
        if {b['sha'] for b in partners[:n]} & {b['sha'] for b in partners[n:]}:
            raise ValueError('Duplicate flow features across training and holdout subjects')
        with ThreadPoolExecutor(max_workers=8) as pool:
            flow = np.stack([pool_stacks(matrix, 'mean') for matrix in pool.map(load, partners)])
        designs.update(flow=flow, rgb_flow=np.column_stack((rgb,flow)))
    for method, x in designs.items():
        head = LogisticRegression(C=1, class_weight='balanced', solver='liblinear', max_iter=500).fit(x[:n], y[:n])
        for row, score in zip(rows, head.predict_proba(x[n:])[:,1]):
            row[method] = float(score)
        counts = Counter((r['purity'],r['state'],'wake' if r[method]>=.9 else 'sleep' if r[method]<=.1 else 'unknown') for r in rows)
        print(method, sorted(counts.items()), flush=True)
    args.out.write_text(json.dumps(rows, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()

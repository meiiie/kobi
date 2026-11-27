"""Evaluate a subject-held-out sleep/wake probe on published SmallSleeps RGB features."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix

from cry_corpus import fetch
from sleep_features import pool_stacks

SLEEP = 'ostadabbas/Infant-Sleep-vs-Awake-Detection/64547ec26651582e391771befe7e53a2e677c6b9'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cache', type=Path)
    p.add_argument('--flow', action='store_true', help='Compare RGB with paired optical flow on the same clips')
    p.add_argument('--out', type=Path, help='Save per-clip held-out scores without media')
    p.add_argument('--fit-rgb', type=Path, help='Fit a separate RGB head on all selected clips for local video review')
    p.add_argument('--pool', choices=['mean','temporal'], default='mean')
    args = p.parse_args()
    cache = args.cache
    cache.mkdir(parents=True, exist_ok=True)

    def load(repo, path):
        url = 'https://raw.githubusercontent.com/' + repo + '/' + path
        target = cache / hashlib.sha256(url.encode()).hexdigest()
        if not target.exists():
            data = fetch(url)
        else:
            data = target.read_bytes()
        if hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() != blobs[path]:
            raise ValueError('Feature checksum mismatch: ' + path)
        if not target.exists():
            target.write_bytes(data)
        return np.load(io.BytesIO(data), allow_pickle=False)

    repo, sha = SLEEP.rsplit('/', 1)
    tree = json.loads(fetch(f'https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1'))
    if tree['truncated']:
        raise ValueError('Incomplete feature index')
    blobs = {item['path']: item['sha'] for item in tree['tree'] if item['type'] == 'blob'}
    groups, seen = defaultdict(list), set()
    for item in tree['tree']:
        path = item['path']
        if not path.startswith('extracted_features/') or not path.endswith('_rgb.npy') or item['sha'] in seen:
            continue
        seen.add(item['sha'])
        name = Path(path).stem.split('_')
        subject, state, bin_low = int(name[0]), name[1], int(name[2])
        groups[subject, state, bin_low].append(path)
    selected = []
    for (subject, state, bin_low), paths in sorted(groups.items()):
        for path in sorted(paths, key=lambda s: hashlib.sha256(Path(s).name.encode()).digest())[:4]:
            selected.append((subject, state, bin_low, path))

    y = np.array([int(r[1] == 'wake') for r in selected])
    subjects = np.array([r[0] for r in selected])
    bins = np.array([r[2] for r in selected])
    output = []
    inputs = []
    for stream in (['rgb', 'flow'] if args.flow else ['rgb']):
        def feature(row):
            path = row[-1].removesuffix('_rgb.npy') + '_' + stream + '.npy'
            return pool_stacks(load(SLEEP, path), args.pool)
        with ThreadPoolExecutor(max_workers=12) as executor:
            inputs.append(np.stack(list(executor.map(feature, selected))))
        x = np.concatenate(inputs, axis=1)
        scores = np.zeros(len(selected))
        for subject in np.unique(subjects):
            test = subjects == subject
            clf = LogisticRegression(C=1, class_weight='balanced', max_iter=500, solver='liblinear')
            clf.fit(x[~test], y[~test])
            scores[test] = clf.predict_proba(x[test])[:, 1]
        mode = 'rgb' if stream == 'rgb' else 'rgb+flow'
        if mode == 'rgb' and args.fit_rgb:
            head = LogisticRegression(C=1, class_weight='balanced', max_iter=500, solver='liblinear').fit(x, y)
            np.savez(args.fit_rgb, weights=head.coef_[0], bias=head.intercept_[0], pooling=args.pool)
        for low in sorted(set(bins)):
            mask = bins == low
            for cutoff in [.5, .9]:
                # 2 is an explicit abstention and stays in the denominator.
                pred = np.where(scores >= cutoff, 1, np.where(scores <= 1-cutoff, 0, 2))
                table = confusion_matrix(y[mask], pred[mask], labels=[0,1,2])[:2].tolist()
                print(mode, int(low), cutoff, table, flush=True)
        output.extend(dict(streams=mode, pooling=args.pool, subject=r[0], state=r[1], purity=r[2],
                           clip=Path(r[3]).stem, wake_score=float(s)) for r, s in zip(selected, scores))
    if args.out:
        args.out.write_text(json.dumps(output, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()

"""Fit a face-crop probe on the official InfAnFace train partition and score its test partition."""
import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix

from visual_state_probe import VisualProbe, face_crop


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('weights', type=Path)
    p.add_argument('infanface', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    model = VisualProbe(args.weights)
    np.save(args.weights / 'scene-vectors.npy', model.vectors['scene'], allow_pickle=False)
    embeddings, targets, train = [], [], []
    with (args.infanface / 'labels.csv').open(encoding='utf-8') as handle:
        for row in csv.DictReader(handle):
            if row['partition'] not in ('infanface-train', 'infanface-test'):
                continue
            pts = np.array([[float(row[f'gt-x{i}']), float(row[f'gt-y{i}'])] for i in range(68)])
            with Image.open(args.infanface / 'images' / row['image-set'] / row['filename']) as im:
                embeddings.append(model.embedding(face_crop(im, [*pts.min(0), *pts.max(0)])))
            targets.append(int(float(row['occluded'])))
            train.append(row['partition'] == 'infanface-train')
    x, y, train = np.stack(embeddings), np.array(targets), np.array(train)
    if (train.sum(), (~train).sum()) != (210, 200):
        raise ValueError('Incomplete official partitions')
    clf = LogisticRegression(C=10, class_weight='balanced', max_iter=500).fit(x[train], y[train])
    probability = clf.predict_proba(x[~train])[:, 1]
    for cutoff in [.5, .8]:
        pred = np.where(probability >= cutoff, 1, np.where(probability <= 1-cutoff, 0, 2))
        print(cutoff, confusion_matrix(y[~train], pred, labels=[0,1,2])[:2].tolist(), flush=True)
    np.savez(args.out, weights=clf.coef_[0], bias=clf.intercept_[0])


if __name__ == '__main__':
    main()

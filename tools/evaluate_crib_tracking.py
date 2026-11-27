"""Score the actual head/face pipeline on CribHD-C and prone proposals on SMaL controls."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from track_crib_video import CribView, FACES, ROOT, RESEARCH


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('benchmark', type=Path, help='Saved visual_state_probe scores and fixed references')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    samples = json.loads(args.benchmark.read_text(encoding='utf-8'))
    model = CribView()
    rows = []
    for row in samples:
        if row['source'] != 'CribHD-C':
            continue
        with Image.open(FACES / 'crib' / f"cribhdc{row['id']:02}.jpg") as photo:
            present, face, prone = model.observe(ImageOps.exif_transpose(photo).convert('RGB'))
        rows.append(dict(source='CribHD-C', id=row['id'], ref=row['reference'], present=present,
                         face=face, posture=prone))
    for name in ['2-months_Holds-head-up-when-on-tummy.png',
                 '4-months_-pushes-up-onto-elbows-forearms-when-on-tummy.png',
                 '6-Months_Reaches-to-grab-a-toy-she-wants.png',
                 '6-Months_Pushes-up-with-straight-arms-when-on-tummy.png']:
        with Image.open(RESEARCH / 'cdc' / name) as im:
            # Exclude the CDC caption naming the posture and the footer logo.
            im = im.crop((0,round(.18*im.height),im.width,round(.82*im.height)))
            present, face, posture = model.observe(im.convert('RGB'))
        rows.append(dict(source='CDC', id=name, ref={'posture':'prone'}, present=present, posture=posture))
    smal = ROOT / '.local/infant-research'
    labels = np.load(smal / 'mannequin-labels.npy', allow_pickle=False)
    with np.load(smal / 'mannequin-color.npz', allow_pickle=False) as archive:
        for cover in archive.files:
            for i, frame in enumerate(archive[cover]):
                score = model.posture.score(Image.fromarray(frame))
                rows.append(dict(source='SMaL/'+cover, id=i, ref={'posture':str(labels[i])},
                                 score=score, posture='prone' if score is not None and score >= .90 else 'unknown'))
    args.out.write_text(json.dumps(rows), encoding='utf-8')
    counts = Counter((r['source'], axis, ref, r[axis]) for r in rows for axis, ref in r['ref'].items())
    print(sorted(counts.items()))


if __name__ == '__main__':
    main()

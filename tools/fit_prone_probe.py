"""Test a small image classifier with each source of prone examples held out in turn."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from sklearn.linear_model import LogisticRegression

from cry_corpus import fetch
from visual_state_probe import VisualProbe

CDC = {
    '2-months_Holds-head-up-when-on-tummy.png': 1,
    '4-months_-pushes-up-onto-elbows-forearms-when-on-tummy.png': 1,
    '6-Months_Reaches-to-grab-a-toy-she-wants.png': 1,
    '6-Months_Pushes-up-with-straight-arms-when-on-tummy.png': 1,
    '6-Months_Likes-to-look-at-self-in-a-mirror.png': 0,
    '6-months_Leans-on-hands-to-support-herself-when-sitting.png': 0,
    '9-Months_Sits-without-support.png': 0,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('research', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    root = args.research
    vision = VisualProbe(root/'siglip2', root/'siglip2/scene-vectors.npy')
    data = []

    def add(source, ident, target, photo):
        data.append((source, ident, target, vision.embedding(photo)))

    for name, cls in CDC.items():
        path = root/'cdc'/name
        if not path.exists():
            path.write_bytes(fetch('https://www.cdc.gov/act-early/media/images/' + name))
        with Image.open(path) as im:
            add('CDC', name, cls, im.crop((0,round(.18*im.height),im.width,round(.82*im.height))))
    for row in json.loads((root/'visual-scores.json').read_text(encoding='utf-8')):
        cls = row['reference'].get('posture')
        if row['source'] == 'CribHD-C' and cls:
            with Image.open(root.parent/'face-check/crib'/f"cribhdc{row['id']:02}.jpg") as im:
                add('CribHD-C',row['id'],int(cls=='prone'),ImageOps.exif_transpose(im))
    with np.load(root.parent/'infant-research/mannequin-color.npz', allow_pickle=False) as smal:
        for cover in smal.files:
            frames = smal[cover]
            # One tenth of the original poses. Keep all three views of each pose together.
            for i in range(0,len(frames),10):
                add('SMaL',i,0,Image.fromarray(frames[i]))
    x = np.stack([r[3] for r in data])
    y = np.array([r[2] for r in data])
    source = np.array([r[0] for r in data])
    # Weight each source/label equally within a class; four neighbouring prone
    # photos of one doll should not outweigh the other collection.
    def fit(mask):
        yy, ss = y[mask], source[mask]
        w = np.array([1 / (len(set(ss[yy==target])) * np.sum((ss==origin)&(yy==target)))
                      for target, origin in zip(yy,ss)])
        return LogisticRegression(C=10, max_iter=500).fit(x[mask],yy,sample_weight=w/w.mean())
    hold_smal = np.array([r[0]=='SMaL' and r[1]%20==0 for r in data])
    output = []
    for withheld in ['CDC', 'CribHD-C']:
        test = (source==withheld) | hold_smal
        model = fit(~test)
        for idx, score in zip(np.flatnonzero(test),model.predict_proba(x[test])[:,1]):
            output.append(dict(withheld=withheld, source=data[idx][0], id=data[idx][1],
                               target=int(y[idx]), prone_score=float(score)))
    args.out.write_text(json.dumps(output), encoding='utf-8')
    for withheld in ['CDC','CribHD-C']:
        for subset in [withheld,'SMaL']:
            rows = [r for r in output if r['source']==subset and r['withheld']==withheld]
            for threshold in [.5,.8]:
                print(withheld,subset,threshold,[(sum(r['prone_score']>=threshold for r in rows if r['target']==t),
                                                   sum(r['target']==t for r in rows)) for t in [0,1]])


if __name__=='__main__':
    main()

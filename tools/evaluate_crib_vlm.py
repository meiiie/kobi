"""Evaluate the same local image reader on original crib photos, CDC photos and paired controls."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageOps

from crib_vlm import local_reviewer


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('research',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--device',default='Vulkan1')
    p.add_argument('--roll', action='store_true', help='Score one-second instants on a separate CDC rolling video and two empty/adult controls')
    args = p.parse_args()
    root = args.research.resolve()
    refs = json.loads((root/'crib-tracking-final.json').read_text(encoding='utf-8'))
    rows = []
    with local_reviewer(root/'qwen',args.device) as predict:
        def record(source, ident, im, ref):
            start = time.monotonic()
            pred = predict(im)
            rows.append(dict(source=source,id=ident,reference=ref,pred=pred,ms=round((time.monotonic()-start)*1000)))
        if args.roll:
            import av
            movie = root/'cdc-roll.webm'
            if hashlib.sha256(movie.read_bytes()).hexdigest() != 'bd8e3e1711d8193799f5e050ede48a7a6189a9a431c2e29ae9f42f18a8e078c4':
                raise ValueError('Unexpected roll recording')
            # Pre-labelled from the original video. 3 and 8 s are near transitions.
            labels = {1:'supine',2:'supine',4:'side',5:'side',6:'side',7:'side',9:'prone'}
            with av.open(str(movie)) as video:
                seconds = iter(labels)
                next_t = next(seconds)
                start = None
                for frame in video.decode(video=0):
                    t = float(frame.pts*frame.time_base)
                    if start is None:
                        start = t
                    if t-start >= next_t:
                        record('CDC-roll',next_t,frame.to_image(),{'posture':labels[next_t]})
                        next_t = next(seconds,None)
                        if next_t is None:
                            break
            for name in ['akiyo-sideways.mp4','flower-silent.mp4']:
                with av.open(str(root.parent/'camera-visual-check/clips'/name)) as video:
                    for frame in video.decode(video=0):
                        if frame.time >= 2:
                            record('control',name,frame.to_image(),{'posture':'unknown','face':'unknown'})
                            break
            args.out.write_text(json.dumps(rows,indent=1),encoding='utf-8')
            print([(r['id'],r['reference'],r['pred']) for r in rows])
            return
        for row in refs:
            if row['source']=='CribHD-C' and row['ref']:
                with Image.open(root.parent/'face-check/crib'/f"cribhdc{row['id']:02}.jpg") as im:
                    record('CribHD-C',row['id'],ImageOps.exif_transpose(im),row['ref'])
        for path in sorted((root/'cdc').glob('*.png')):
            ref = 'prone' if any(r['id']==path.name and r['source']=='CDC' for r in refs) else 'upright'
            with Image.open(path) as im:
                record('CDC',path.name,im.crop((0,round(.18*im.height),im.width,round(.82*im.height))),{'posture':ref})
        labels = np.load(root.parent/'infant-research/mannequin-labels.npy',allow_pickle=False)
        with np.load(root.parent/'infant-research/mannequin-color.npz',allow_pickle=False) as smal:
            for cover in smal.files:
                frames = smal[cover]
                for category in ('back','lside','rside'):
                    for i in np.flatnonzero(labels==category)[::34]:
                        record('SMaL/'+cover,int(i),Image.fromarray(frames[i]),{'posture':'supine' if category=='back' else 'side'})
    args.out.write_text(json.dumps(rows,indent=1),encoding='utf-8')
    print(sorted(Counter((r['source'],a,v,r['pred'][a]) for r in rows for a,v in r['reference'].items()).items()))
    print('inference ms p50/p95',np.percentile([r['ms'] for r in rows],[50,95]).tolist())


if __name__=='__main__':
    main()

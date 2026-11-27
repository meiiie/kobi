"""Run the BabyWatcher SSD on the paired RGB mannequin poses from SMaL."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
import onnxruntime as ort
from PIL import Image

from cry_corpus import fetch

URL = 'https://raw.githubusercontent.com/Sho-N/BabyWatcher/269f4793b18bbf0d82c96b8167e46bda59539b99/models/BabyWatcher/ssd-mobilenet.onnx'


def ssd_scores(net, im):
    rgb = np.asarray(im.convert('RGB').resize((300, 300), Image.Resampling.BILINEAR), np.float32)
    tensor = ((rgb - 127.0) / 128.0).transpose(2, 0, 1)[None]
    scores, = net.run(['scores'], {'input_0': tensor})
    return scores[0, :, 2:4].max(axis=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cache', type=Path)
    p.add_argument('--pose-worker', type=Path, help='Frozen KoBi worker')
    p.add_argument('--movenet', type=Path)
    p.add_argument('--compare-tracking', type=Path, help='Score the same CribHD-C, CDC and SMaL references at 0.90')
    args = p.parse_args()
    folder = args.cache
    if bool(args.pose_worker) != bool(args.movenet):
        p.error('Provide --pose-worker with --movenet')
    folder.mkdir(parents=True, exist_ok=True)
    for name, url in [('posture.onnx', URL), ('mannequin-labels.npy', 'https://borealisdata.ca/api/access/datafile/483334'),
                      ('mannequin-color.npz', 'https://borealisdata.ca/api/access/datafile/483333')]:
        if not (folder / name).exists():
            (folder / name).write_bytes(fetch(url))
    model = folder / 'posture.onnx'
    if hashlib.sha256(model.read_bytes()).hexdigest() != '6eab0397158c6bd498dc53b592e7d04bdd97ae30b4bf82869e1551d27bd513c4':
        raise ValueError('Unexpected BabyWatcher weights')
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 2
    net = ort.InferenceSession(str(model), sess_options=opt, providers=['CPUExecutionProvider'])
    labels = np.load(folder / 'mannequin-labels.npy', allow_pickle=False)
    if args.compare_tracking:
        from PIL import ImageOps
        rows = json.loads(args.compare_tracking.read_text(encoding='utf-8'))
        root = Path(__file__).resolve().parents[1] / '.local'
        def compare(row, im):
            prone, supine = ssd_scores(net, im)
            row['babywatcher_prone'] = bool(prone >= .90 and prone > supine)
        for row in rows:
            if row['source'] == 'CribHD-C':
                with Image.open(root/'face-check/crib'/f"cribhdc{row['id']:02}.jpg") as im:
                    compare(row, ImageOps.exif_transpose(im))
            elif row['source'] == 'CDC':
                with Image.open(root/'observation-research/cdc'/row['id']) as im:
                    compare(row, im.crop((0,round(.18*im.height),im.width,round(.82*im.height))))
        with np.load(folder / 'mannequin-color.npz', allow_pickle=False) as views:
            for cover in views.files:
                frames = views[cover]
                for row in rows:
                    if row['source'] == 'SMaL/'+cover:
                        compare(row, Image.fromarray(frames[row['id']]))
        print(sorted(Counter((r['source'],r['ref']['posture'],r['babywatcher_prone'])
                             for r in rows if 'posture' in r['ref']).items()))
        return
    with np.load(folder / 'mannequin-color.npz', allow_pickle=False) as views:
        for cover in views.files:
            counts = Counter()
            frames = views[cover]
            if args.pose_worker:
                # SMaL frames are square, so no letterbox padding is needed.
                rgb192 = b''.join(Image.fromarray(f).resize((192,192), Image.Resampling.BILINEAR).tobytes() for f in frames)
                out = subprocess.run([args.pose_worker, args.movenet, '--pose-worker'], input=rgb192,
                                     capture_output=True, check=True, timeout=120)
                seen = Counter()
                lines = out.stdout.splitlines()
                if len(lines) != len(frames):
                    raise ValueError('Incomplete frame scores')
                for line in lines:
                    points = np.array(json.loads(line))
                    ok = (points[:,2] >= .35) & ((points[:,:2] >= 0) & (points[:,:2] <= 1)).all(axis=1)
                    torso = ok.sum() >= 5 and ok[[5,6,11,12]].sum() >= 3
                    seen['torso'] += int(torso)
                    seen['nose_eye_on_torso'] += int(torso and ok[0] and (ok[1] or ok[2]))
                print(cover, 'landmark availability', dict(seen), '/', len(frames), flush=True)
            for frame, reference in zip(frames, labels, strict=True):
                peaks = ssd_scores(net, Image.fromarray(frame))
                label = ['prone', 'supine'][peaks.argmax()] if peaks.max() >= 0.5 else 'unknown'
                counts[str(reference), label] += 1
            print(cover, dict(sorted(counts.items())), flush=True)


if __name__ == '__main__':
    main()

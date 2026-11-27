"""Verify single-buffer 640px -> 320px-first -> 640px-fallback YuNet against 320px baseline on:
1. All 24 hand-marked AVE real video frames (docs/real-video-results.csv)
2. InfAnFace 200 test + COCO128 33 dev / 32 test + CribHD-C 24 full-frame
"""
import csv
import hashlib
import json
from pathlib import Path
import time

import av
import numpy as np
from PIL import Image, ImageOps

from evaluate_crib_faces import AWAY, COVER, VISIBLE
from evaluate_face_upgrades import YuNetSized, letterbox_sz
from evaluate_faces import overlap
from face_yunet import suppress

ROOT = Path(__file__).resolve().parents[1]


def downsample_640_to_320(rgb640):
    # Exact 2x2 box average in uint16 -> uint8 (~0.8 ms in numpy)
    return rgb640.reshape(320, 2, 320, 2, 3).astype(np.uint16).mean(axis=(1, 3)).astype(np.uint8)


def run_multiscale_from_640(y320, y640, im, thr=0.90):
    frame640, offset640, shape640 = letterbox_sz(im, 640)
    t0 = time.perf_counter()
    frame320 = downsample_640_to_320(frame640)
    raw320 = np.concatenate([y320.view(frame320, k, thr) for k in range(4)])
    valid320 = raw320[(raw320[:, 2] > raw320[:, 0]) & (raw320[:, 3] > raw320[:, 1])]
    kept = suppress(valid320)
    used_fb = False
    if not kept:
        used_fb = True
        raw640 = np.concatenate([y640.view(frame640, k, thr) for k in range(4)])
        valid640 = raw640[(raw640[:, 2] > raw640[:, 0]) & (raw640[:, 3] > raw640[:, 1])]
        kept = suppress(valid640)
    dt = (time.perf_counter() - t0) * 1000.0
    boxes = [np.r_[np.clip((np.array(b[:4]) * 640 - offset640) / shape640, 0, 1), b[4]] for b in kept]
    return boxes, dt, used_fb


def extract_frame_at(video_path, target_s):
    with av.open(str(video_path)) as c:
        origin = None
        last = None
        for f in c.decode(video=0):
            if origin is None:
                origin = f.time or 0.0
            t = (f.time or 0.0) - origin
            last = f.to_image().convert('RGB')
            if t >= target_s:
                return last
        return last


def main():
    root = ROOT / '.local/face-check'
    y320 = YuNetSized(root / 'yunet.onnx', 320)
    y640 = YuNetSized(root / 'yunet.onnx', 640)

    # 1. All 24 AVE real video reference frames from docs/real-video-results.csv
    ave_dir = ROOT / '.local/ave-replay/clips'
    sha_map = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in ave_dir.iterdir() if p.is_file()}
    ave_stats = {'base': {'hit': 0, 'miss': 0, 'wrong': 0, 'multi_ok': 0}, 'ms': {'hit': 0, 'miss': 0, 'wrong': 0, 'multi_ok': 0}}
    ave_rows = []
    with (ROOT / 'docs/real-video-results.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row['corpus'] != 'ave':
                continue
            path = sha_map.get(row['media_sha256'])
            if not path:
                continue
            for slot in ('2s', '7s'):
                ref = row[f'face_{slot}_reference_xy']
                if '|' not in ref:
                    continue
                rx, ry = [float(x) for x in ref.split('|')]
                t_s = float(row[f'face_{slot}_time_s'])
                im = extract_frame_at(path, t_s)
                b_base = y320.detect_image(im, 0.90)
                b_ms, dt_ms, fb = run_multiscale_from_640(y320, y640, im, 0.90)
                for key, boxes in (('base', b_base), ('ms', b_ms)):
                    if not boxes:
                        ave_stats[key]['miss'] += 1
                    elif any(b[0] <= rx <= b[2] and b[1] <= ry <= b[3] for b in boxes):
                        ave_stats[key]['hit'] += 1
                        if len(boxes) > 1:
                            ave_stats[key]['multi_ok'] += 1
                    else:
                        ave_stats[key]['wrong'] += 1
                ave_rows.append((row['video_id'], slot, len(b_base), len(b_ms), fb))
    print(f'AVE 24 real video frames (exact docs/real-video-results.csv points):')
    print(f'  320px baseline : {ave_stats["base"]} (n={len(ave_rows)})')
    print(f'  640->320/640 ms: {ave_stats["ms"]} (n={len(ave_rows)})')

    # 2. Verify single-buffer 640->320/640 matches InfAnFace + COCO128 + CribHD-C
    controls = []
    for image in sorted((root / 'coco128/images/train2017').glob('*.jpg')):
        label = root / 'coco128/labels/train2017' / (image.stem + '.txt')
        if label.exists():
            cls = {line.split()[0] for line in label.read_text().splitlines() if line.strip()}
            if cls and '0' not in cls:
                controls.append(image)
    dev_fp = sum(1 for p in controls[::2] if run_multiscale_from_640(y320, y640, Image.open(p).convert('RGB'))[0])
    test_fp = sum(1 for p in controls[1::2] if run_multiscale_from_640(y320, y640, Image.open(p).convert('RGB'))[0])

    with (root / 'labels.csv').open(encoding='utf-8-sig') as f:
        inf_test = [r for r in csv.DictReader(f) if r['partition'] == 'infanface-test']
    hits, times, fbs = 0, [], 0
    for row in inf_test:
        im = Image.open(root / 'images' / row['image-set'] / row['filename']).convert('RGB')
        joints = np.array([[float(row[f'gt-x{i}']), float(row[f'gt-y{i}'])] for i in range(68)]) / np.array(im.size)
        truth = np.clip(np.r_[joints.min(0), joints.max(0)], 0, 1)
        boxes, dt, fb = run_multiscale_from_640(y320, y640, im)
        times.append(dt)
        fbs += int(fb)
        hits += int(any(overlap(b[:4], truth) >= 0.50 for b in boxes))

    crib_vis, crib_cov, crib_away = 0, 0, 0
    for i in range(0, 120, 5):
        im = ImageOps.exif_transpose(Image.open(root / 'crib' / f'cribhdc{i:02}.jpg')).convert('RGB')
        boxes, _, _ = run_multiscale_from_640(y320, y640, im)
        if i in VISIBLE:
            pt = np.array(VISIBLE[i])
            crib_vis += int(any(np.all(b[:2] <= pt) and np.all(pt <= b[2:4]) for b in boxes))
        elif i in COVER:
            crib_cov += int(bool(boxes))
        elif i in AWAY:
            crib_away += int(bool(boxes))

    p50, p95 = np.percentile(times, [50, 95])
    print(f'Single-buffer 640->320/640:')
    print(f'  InfAnFace: {hits}/200 (fb triggered on {fbs}/200), lat p50={p50:.1f}ms p95={p95:.1f}ms')
    print(f'  COCO128 FP: dev={dev_fp}/33, test={test_fp}/32')
    print(f'  CribHD-C: visible={crib_vis}/15, cover_box={crib_cov}/5, away_box={crib_away}/2')


if __name__ == '__main__':
    main()

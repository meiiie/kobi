"""Benchmark lightweight face/head localization upgrades on InfAnFace (200 test),
COCO128 (33 dev + 32 held-out non-person controls), and CribHD-C (24 full-frame crib photos).

Compares:
1. yunet_320: Current KoBi production (YuNet 320px 4-rot, thr=0.90)
2. yunet_480: Same MIT yunet.onnx reshaped to 480px 4-rot
3. yunet_640: Same MIT yunet.onnx reshaped to 640px 4-rot
4. yunet_320_fb640: Adaptive fallback (320px first; only run 640px when 320px finds 0 faces)
5. yunet_320_pinto_crop: Fallback using PINTO YOLOv9-t head box -> 1.8x square crop -> YuNet 320px 4-rot
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import time

import numpy as np
import openvino as ov
from PIL import Image, ImageOps

from evaluate_crib_faces import AWAY, COVER, VISIBLE
from evaluate_faces import YOLO, boxes_for_class, overlap
from face_yunet import SHA256, suppress


def letterbox_sz(im, size):
    w, h = im.size
    scale = size / max(w, h)
    fit = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.BILINEAR)
    dx, dy = (size - fit.width) // 2, (size - fit.height) // 2
    canvas = Image.new('RGB', (size, size))
    canvas.paste(fit, (dx, dy))
    return np.asarray(canvas), np.array([dx, dy, dx, dy]), np.array([fit.width, fit.height] * 2)


class YuNetSized:
    def __init__(self, path, size=320):
        import hashlib
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != SHA256:
            raise ValueError('Unexpected YuNet weights')
        self.size = size
        core = ov.Core()
        model = core.read_model(str(path))
        model.reshape([1, 3, size, size])
        self.model = core.compile_model(model, 'CPU', {'INFERENCE_NUM_THREADS': 2, 'INFERENCE_PRECISION_HINT': 'f32'})
        self.outputs = {name: port for port in self.model.outputs for name in port.names}

    def view(self, rgb, turns, threshold=0.90):
        image = np.rot90(rgb, turns)[:, :, ::-1]
        out = self.model(image.transpose(2, 0, 1)[None].astype(np.float32))
        boxes = []
        sz = self.size
        for stride in (8, 16, 32):
            def layer(name):
                return out[self.outputs[f'{name}_{stride}']][0]
            scores = np.sqrt(np.clip(layer('cls')[:, 0], 0, 1) * np.clip(layer('obj')[:, 0], 0, 1))
            idx = np.flatnonzero(scores >= threshold)
            if not idx.size:
                continue
            grid = sz // stride
            reg = layer('bbox')[idx]
            center = (np.column_stack((idx % grid, idx // grid)) + reg[:, :2]) * stride / sz
            half = np.exp(reg[:, 2:4]) * float(stride / sz / 2)
            x, y = (center - half).T
            u, v = (center + half).T
            coords = [(x, y, u, v), (1 - v, x, 1 - y, u), (1 - u, 1 - v, 1 - x, 1 - y), (y, 1 - u, v, 1 - x)][turns]
            boxes.append(np.column_stack((*[np.clip(z, 0, 1) for z in coords], scores[idx])))
        return np.concatenate(boxes) if boxes else np.empty((0, 5))

    def detect_image(self, im, threshold=0.90):
        frame, offset, shape = letterbox_sz(im, self.size)
        raw = np.concatenate([self.view(frame, k, threshold) for k in range(4)])
        valid = raw[(raw[:, 2] > raw[:, 0]) & (raw[:, 3] > raw[:, 1])]
        kept = suppress(valid)
        return [np.r_[np.clip((np.array(b[:4]) * self.size - offset) / shape, 0, 1), b[4]] for b in kept]


def detect_pinto_head_then_yunet(im, yolo, y320, threshold=0.90):
    raw = yolo(np.asarray(im.resize((640, 640), Image.Resampling.BILINEAR), np.float32).transpose(2, 0, 1)[None] / 255)[0][0].T
    heads = boxes_for_class(raw, 7)
    if not heads:
        return []
    wh = np.array(im.size, dtype=np.float64)
    all_boxes = []
    for hb in heads[:3]:
        px = np.array(hb[:4]) * np.r_[wh, wh]
        cx, cy = (px[:2] + px[2:]) * 0.5
        side = max(16.0, float(max(px[2:] - px[:2])) * 1.8)
        side = min(side, float(min(wh)))
        x0 = int(np.clip(round(cx - side / 2), 0, im.width - round(side)))
        y0 = int(np.clip(round(cy - side / 2), 0, im.height - round(side)))
        x1 = min(im.width, x0 + int(round(side)))
        y1 = min(im.height, y0 + int(round(side)))
        crop = im.crop((x0, y0, x1, y1))
        cw, ch = crop.size
        for b in y320.detect_image(crop, threshold=threshold):
            gx0 = (x0 + b[0] * cw) / im.width
            gy0 = (y0 + b[1] * ch) / im.height
            gx1 = (x0 + b[2] * cw) / im.width
            gy1 = (y0 + b[3] * ch) / im.height
            all_boxes.append([gx0, gy0, gx1, gy1, float(b[4])])
    if not all_boxes:
        return []
    return [np.array(b) for b in suppress(np.array(all_boxes))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder', type=Path, default=Path('.local/face-check'), nargs='?')
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    root = args.folder

    y320 = YuNetSized(root / 'yunet.onnx', 320)
    y480 = YuNetSized(root / 'yunet.onnx', 480)
    y640 = YuNetSized(root / 'yunet.onnx', 640)
    yolo = ov.Core().compile_model(str(root / YOLO), 'CPU', {'INFERENCE_NUM_THREADS': 2, 'INFERENCE_PRECISION_HINT': 'f32'})

    def run_method(name, im):
        t0 = time.perf_counter()
        if name == 'yunet_320':
            boxes = y320.detect_image(im, 0.90)
        elif name == 'yunet_480':
            boxes = y480.detect_image(im, 0.90)
        elif name == 'yunet_640':
            boxes = y640.detect_image(im, 0.90)
        elif name == 'yunet_320_fb640_t90':
            boxes = y320.detect_image(im, 0.90)
            if not boxes:
                boxes = y640.detect_image(im, 0.90)
        elif name == 'yunet_320_fb640_t92':
            boxes = y320.detect_image(im, 0.90)
            if not boxes:
                boxes = y640.detect_image(im, 0.92)
        elif name == 'yunet_320_fb_pinto':
            boxes = y320.detect_image(im, 0.90)
            if not boxes:
                boxes = detect_pinto_head_then_yunet(im, yolo, y320, 0.90)
        else:
            raise ValueError(name)
        return boxes, (time.perf_counter() - t0) * 1000.0

    methods = [
        'yunet_320',
        'yunet_480',
        'yunet_640',
        'yunet_320_fb640_t90',
        'yunet_320_fb640_t92',
        'yunet_320_fb_pinto',
    ]

    # Load COCO128 controls (identical split to calibrate_face.py)
    controls = []
    for image in sorted((root / 'coco128/images/train2017').glob('*.jpg')):
        label = root / 'coco128/labels/train2017' / (image.stem + '.txt')
        if not label.exists():
            continue
        classes = {line.split()[0] for line in label.read_text().splitlines() if line.strip()}
        if classes and '0' not in classes:
            controls.append(image)
    dev_ctrl = controls[::2]
    test_ctrl = controls[1::2]

    # Load InfAnFace test (200)
    with (root / 'labels.csv').open(encoding='utf-8-sig') as f:
        inf_test = [r for r in csv.DictReader(f) if r['partition'] == 'infanface-test']
    assert len(inf_test) == 200

    report = {}
    for m in methods:
        # 1. COCO128 dev + test FP
        dev_fp = sum(1 for p in dev_ctrl if run_method(m, Image.open(p).convert('RGB'))[0])
        test_fp = sum(1 for p in test_ctrl if run_method(m, Image.open(p).convert('RGB'))[0])

        # 2. InfAnFace 200 test
        inf_counts = defaultdict(Counter)
        inf_times = []
        for row in inf_test:
            im = Image.open(root / 'images' / row['image-set'] / row['filename']).convert('RGB')
            joints = np.array([[float(row[f'gt-x{i}']), float(row[f'gt-y{i}'])] for i in range(68)])
            norm = joints / np.array(im.size)
            truth = np.clip(np.r_[norm.min(0), norm.max(0)], 0, 1)
            boxes, dt = run_method(m, im)
            inf_times.append(dt)
            matched = any(overlap(b[:4], truth) >= 0.50 for b in boxes)
            groups = ['all'] + [s for s in ('turned', 'tilted', 'occluded') if float(row[s])]
            for g in groups:
                inf_counts[g]['n'] += 1
                inf_counts[g]['hit'] += int(matched)
                inf_counts[g]['unique'] += int(matched and len(boxes) == 1)

        # 3. CribHD-C 24 full-frame photos
        crib_counts = Counter()
        crib_times = []
        for i in range(0, 120, 5):
            im = ImageOps.exif_transpose(Image.open(root / 'crib' / f'cribhdc{i:02}.jpg')).convert('RGB')
            boxes, dt = run_method(m, im)
            crib_times.append(dt)
            cat = 'visible' if i in VISIBLE else 'cover' if i in COVER else 'away' if i in AWAY else 'uncertain'
            crib_counts[cat] += 1
            crib_counts[cat + '_box'] += int(bool(boxes))
            if i in VISIBLE:
                pt = np.array(VISIBLE[i])
                crib_counts['visible_matched'] += int(any(np.all(b[:2] <= pt) and np.all(pt <= b[2:4]) for b in boxes))

        res = {
            'coco_dev_fp': f'{dev_fp}/{len(dev_ctrl)}',
            'coco_test_fp': f'{test_fp}/{len(test_ctrl)}',
            'infanface': {k: dict(v) for k, v in inf_counts.items()},
            'inf_p50_p95_ms': [round(float(x), 1) for x in np.percentile(inf_times, [50, 95])],
            'cribhdc': dict(crib_counts),
            'crib_p50_p95_ms': [round(float(x), 1) for x in np.percentile(crib_times, [50, 95])],
        }
        report[m] = res
        print(
            f"{m:<22} | InfAnFace={inf_counts['all']['hit']:>3}/200 (tilt={inf_counts['tilted']['hit']:>2}/73, "
            f"turn={inf_counts['turned']['hit']:>2}/25, occ={inf_counts['occluded']['hit']:>2}/28) | "
            f"COCO_FP=dev:{dev_fp}/33 test:{test_fp}/32 | "
            f"CribHD-C_vis={crib_counts['visible_matched']:>2}/15 (cov_box={crib_counts['cover_box']}/5, away_box={crib_counts['away_box']}/2) | "
            f"lat_inf={res['inf_p50_p95_ms']}ms lat_crib={res['crib_p50_p95_ms']}ms",
            flush=True,
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'\nSaved -> {args.out}')


if __name__ == '__main__':
    main()

"""Choose YuNet's four-view cutoff on InfAnFace train and alternating COCO128 controls."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image

from evaluate_faces import letterbox, overlap
from face_yunet import SIZE, YuNet, suppress


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    root = args.folder
    net = YuNet(root/'yunet.onnx')
    levels = (.60, .70, .80, .90)
    metrics = {p: Counter() for p in levels}

    def candidates(image):
        frame, offset, shape = letterbox(image)
        all_boxes = np.concatenate([net.view(frame, k, min(levels)) for k in range(4)])
        valid = all_boxes[(all_boxes[:, 2] > all_boxes[:, 0]) & (all_boxes[:, 3] > all_boxes[:, 1])]
        for p in levels:
            boxes = suppress(valid[valid[:, 4] >= p])
            yield p, [np.clip((np.array(b[:4])*SIZE-offset)/shape, 0, 1) for b in boxes]

    with (root/'labels.csv').open(encoding='utf-8-sig') as file:
        training = [r for r in csv.DictReader(file) if r['partition'] == 'infanface-train']
    for row in training:
        im = Image.open(root/'images'/row['image-set']/row['filename']).convert('RGB')
        xy = np.array([[float(row[f'gt-x{i}']), float(row[f'gt-y{i}'])] for i in range(68)]) / im.size
        truth = np.clip(np.r_[xy.min(0), xy.max(0)], 0, 1)
        for p, boxes in candidates(im):
            metrics[p]['unique_match'] += int(len(boxes) == 1 and overlap(boxes[0], truth) >= .50)
    controls = []
    for image in sorted((root/'coco128/images/train2017').glob('*.jpg')):
        label = root/'coco128/labels/train2017'/(image.stem+'.txt')
        if not label.exists():
            continue
        classes = {line.split()[0] for line in label.read_text().splitlines() if line.strip()}
        if classes and '0' not in classes:
            controls.append(image)
    if len(training) != 210 or len(controls) < 20:
        raise ValueError('Incomplete development data')
    for image in controls[::2]:
        for p, boxes in candidates(Image.open(image).convert('RGB')):
            metrics[p]['control_with_box'] += bool(boxes)
    eligible = [p for p in levels if metrics[p]['control_with_box'] == 0]
    if not eligible:
        raise ValueError('Every candidate cutoff triggered on the development controls')
    best = max(eligible, key=lambda p: (metrics[p]['unique_match'], p))
    heldout = sum(any(boxes for p, boxes in candidates(Image.open(im).convert('RGB')) if p == best)
                  for im in controls[1::2])
    result = dict(train=len(training), development_controls=len(controls[::2]), development=metrics,
                  cutoff=best, test_controls=len(controls[1::2]), test_controls_with_box=heldout)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

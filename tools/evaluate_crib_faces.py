"""Spot-check YuNet on every fifth CribHD-C mannequin photo, oriented as displayed."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from evaluate_faces import letterbox
from face_yunet import SIZE, YuNet

# Hand-marked mid-face points on the displayed photos where both nose and mouth
# are visible. The remaining categories describe the photo, not medical events.
VISIBLE = {0:(.62,.23), 5:(.47,.25), 10:(.39,.34), 15:(.40,.30), 20:(.68,.43),
           35:(.53,.26), 40:(.18,.30), 45:(.56,.335), 50:(.73,.59), 55:(.55,.30),
           65:(.44,.26), 90:(.64,.46), 95:(.70,.48), 105:(.75,.45), 110:(.47,.35)}
COVER = {60, 70, 80, 85, 100}
AWAY = {30, 115}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    root = args.folder
    detector = YuNet(root/'yunet.onnx')
    counts = Counter()
    rows = []
    for i in range(0,120,5):
        im = ImageOps.exif_transpose(Image.open(root/'crib'/f'cribhdc{i:02}.jpg')).convert('RGB')
        frame, offset, shape = letterbox(im)
        boxes = [np.clip((np.array(box[:4])*SIZE-offset)/shape, 0, 1) for box in detector.boxes(frame)]
        category = 'visible' if i in VISIBLE else 'cover' if i in COVER else 'away' if i in AWAY else 'uncertain'
        counts[category] += 1
        counts[category+'_with_box'] += bool(boxes)
        if i in VISIBLE:
            point = np.array(VISIBLE[i])
            counts['visible_matched'] += any(np.all(b[:2] <= point) and np.all(point <= b[2:]) for b in boxes)
            # Ideal operator selection, with a square covering 40% of the shorter side.
            wh = np.array(im.size)
            side = max(1, round(min(wh)*.40))
            origin = np.clip(np.rint(point*wh - side/2).astype(int), 0, wh-side)
            detail, _, _ = letterbox(im.crop((*origin, *(origin+side))))
            target = (point*wh-origin)/side
            counts['operator_crop_matched'] += any(
                np.all(target >= b[:2]) and np.all(target <= b[2:4]) for b in detector.boxes(detail))
        rows.append([i,category,len(boxes)])
    print(json.dumps(dict(counts=counts, photos=rows),indent=1))


if __name__ == '__main__':
    main()

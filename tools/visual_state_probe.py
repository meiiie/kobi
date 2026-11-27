"""Evaluate a fixed SigLIP 2 candidate on annotated crib and mannequin photographs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import openvino as ov
from PIL import Image, ImageOps
from tokenizers import Tokenizer

from evaluate_crib_faces import VISIBLE, COVER, AWAY

REVISION = 'ba1f3b0843f24bc5417d38e19c37b287d719b2f4'
HASHES = {
    'tokenizer.json': 'cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322',
    'vision_model_int8.onnx': '0dd31785a2713f1113ef2272472165c69d580473dae38d7b47568ac587795e70',
    'text_model_int8.onnx': '3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400',
}
# Keep alternatives explicit so a blank crib or turned head can win.
PROMPTS = {
    'scene': {
        'infant': 'a photo of a baby or baby doll lying in bed.',
        'other': 'a photo of a room, objects, animals or adults, with no infant in bed.',
    },
    'face': {
        'visible': 'a photo of a baby in bed with its nose and mouth visible.',
        'cover': 'a photo of a baby in bed with a blanket or object covering its nose and mouth.',
        'away': 'a photo of the back of a baby head turned away from the camera.',
    },
    'posture': {
        'supine': 'a photo of a baby lying on its back, belly facing upward.',
        'prone': 'a photo of a baby lying on its stomach, back facing upward.',
        'side': 'a photo of a baby lying on its side.',
        'upright': 'a photo of a baby sitting up, standing or being held.',
    },
}


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def face_crop(im, box):
    x, y, u, v = box
    side = 1.5 * max(u-x, v-y)
    cx, cy = (x+u)/2, (y+v)/2
    return im.crop((round(cx-side/2), round(cy-side/2), round(cx+side/2), round(cy+side/2)))


class VisualProbe:
    def __init__(self, folder, scene_vectors=None):
        for name, expected in HASHES.items():
            if scene_vectors is not None and name != 'vision_model_int8.onnx':
                continue
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
                raise ValueError('Unexpected weights: ' + name)
        core = ov.Core()
        options = {'INFERENCE_NUM_THREADS': 4, 'PERFORMANCE_HINT': 'LATENCY'}
        model = core.read_model(folder / 'vision_model_int8.onnx')
        model.reshape([1, 3, 224, 224])
        self.vision = core.compile_model(model, 'CPU', options)
        if scene_vectors is not None:
            vectors = np.load(scene_vectors, allow_pickle=False)
            if vectors.shape != (2, 768) or not np.isfinite(vectors).all():
                raise ValueError('Invalid scene vectors')
            self.vectors = {'scene': vectors}
            return
        tokenizer = Tokenizer.from_file(str(folder / 'tokenizer.json'))
        tokenizer.enable_truncation(max_length=64)
        tokenizer.enable_padding(length=64, pad_id=tokenizer.token_to_id('<pad>'), pad_token='<pad>')
        model = core.read_model(folder / 'text_model_int8.onnx')
        model.reshape([1, 64])
        text = core.compile_model(model, 'CPU', options)
        self.vectors = {}
        for axis, classes in PROMPTS.items():
            rows = []
            for sentence in classes.values():
                ids = tokenizer.encode(sentence).ids
                rows.append(text([np.asarray([ids], np.int64)])['pooler_output'][0].copy())
            self.vectors[axis] = unit(np.stack(rows))

    def embedding(self, im):
        pixels = np.asarray(im.convert('RGB').resize((224, 224), Image.Resampling.BILINEAR), np.float32)
        tensor = ((pixels / 127.5) - 1).transpose(2, 0, 1)[None]
        return unit(self.vision([tensor])['pooler_output'][0])

    def score(self, im):
        image = self.embedding(im)
        return {axis: dict(zip(PROMPTS[axis], map(float, vectors @ image))) for axis, vectors in self.vectors.items()}


def choose(scores, axis, margin):
    def winner(key):
        items = sorted(scores[key].items(), key=lambda p: -p[1])
        return items[0][0] if items[0][1] - items[1][1] >= margin else 'unknown'
    return winner(axis) if winner('scene') == 'infant' else 'unknown'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('weights', type=Path)
    p.add_argument('crib', type=Path)
    p.add_argument('smal', type=Path)
    p.add_argument('--out', required=True, type=Path)
    args = p.parse_args()
    model = VisualProbe(args.weights)
    rows = []

    def record(source, ident, image, **reference):
        start = time.perf_counter()
        scores = model.score(image)
        rows.append(dict(source=source, id=ident, reference=reference, scores=scores,
                         ms=round((time.perf_counter() - start) * 1000, 2)))

    # Four consecutive prone frames show one uncovered staged arrangement.
    # Use only clearly visible trunks for the CribHD posture reference.
    back = {14, 15, 16, 17, 18, 19, 20, 34, 35, 36, 37, 38, 39, 40, 44, 45, 46,
            47, 48, 49, 50, 52, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98}
    prone = {116, 117, 118, 119}
    for i in sorted(set(range(0, 120, 5)) | back | prone):
        ref = {}
        if i in VISIBLE or i in COVER or i in AWAY:
            ref['face'] = 'visible' if i in VISIBLE else 'cover' if i in COVER else 'away'
        if i in back or i in prone:
            ref['posture'] = 'supine' if i in back else 'prone'
        with Image.open(args.crib / f'cribhdc{i:02}.jpg') as im:
            record('CribHD-C', i, ImageOps.exif_transpose(im), **ref)
    labels = np.load(args.smal / 'mannequin-labels.npy', allow_pickle=False)
    with np.load(args.smal / 'mannequin-color.npz', allow_pickle=False) as archive:
        for cover in archive.files:
            frames = archive[cover]
            for i, (frame, ref) in enumerate(zip(frames, labels, strict=True)):
                record('SMaL/' + cover, i, Image.fromarray(frame), posture={'back':'supine','lside':'side','rside':'side'}[ref])
            print(cover, len(frames), flush=True)
    args.out.write_text(json.dumps(rows), encoding='utf-8')
    # Both operating points are specified before reading any scores on this cohort.
    for margin in [0, .02]:
        counts = Counter((r['source'], axis, ref, choose(r['scores'], axis, margin))
                         for r in rows for axis, ref in r['reference'].items())
        print(margin, sorted(counts.items()), flush=True)


if __name__ == '__main__':
    main()

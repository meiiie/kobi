"""YuNet bounding boxes from a square RGB frame, including sideways faces."""
import hashlib
from pathlib import Path

import numpy as np
import openvino as ov

SIZE = 320
FACE_SIZE = 640
SHA256 = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'


def suppress(boxes):
    if not len(boxes):
        return []
    order = np.argsort(-boxes[:, 4], kind='stable')
    areas = np.prod(boxes[:, 2:4] - boxes[:, :2], axis=1)
    kept = []
    while len(order) and len(kept) < 32:
        first, rest = order[0], order[1:]
        kept.append(boxes[first].tolist())
        intersection = np.prod(np.maximum(0, np.minimum(boxes[first, 2:4], boxes[rest, 2:4])
                                          - np.maximum(boxes[first, :2], boxes[rest, :2])), axis=1)
        order = rest[intersection <= .3 * (areas[first] + areas[rest] - intersection)]
    return kept


class YuNet:
    def __init__(self, path):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != SHA256:
            raise ValueError('Unexpected YuNet weights')
        self._path = str(path)
        self._core = ov.Core()
        self.model, self.outputs = self._compile(SIZE)
        self._hi = None

    def _compile(self, size):
        model = self._core.read_model(self._path)
        model.reshape([1, 3, size, size])
        compiled = self._core.compile_model(model, 'CPU', {'INFERENCE_NUM_THREADS': 2, 'INFERENCE_PRECISION_HINT': 'f32'})
        outputs = {name: port for port in compiled.outputs for name in port.names}
        return compiled, outputs

    def _view_sized(self, compiled, outputs, size, rgb, turns, threshold=.90):
        image = np.rot90(rgb, turns)[:, :, ::-1]  # OpenCV YuNet expects BGR in [0,255].
        out = compiled(image.transpose(2, 0, 1)[None].astype(np.float32))
        boxes = []
        for stride in [8, 16, 32]:
            def layer(name):
                return out[outputs[f'{name}_{stride}']][0]
            scores = np.sqrt(np.clip(layer('cls')[:, 0], 0, 1) * np.clip(layer('obj')[:, 0], 0, 1))
            idx = np.flatnonzero(scores >= threshold)
            if not idx.size:
                continue
            grid = size // stride
            reg = layer('bbox')[idx]
            center = (np.column_stack((idx % grid, idx // grid)) + reg[:, :2]) * stride / size
            half = np.exp(reg[:, 2:4]) * float(stride / size / 2)
            x, y = (center - half).T
            u, v = (center + half).T
            coords = [(x, y, u, v), (1-v, x, 1-y, u), (1-u, 1-v, 1-x, 1-y), (y, 1-u, v, 1-x)][turns]
            boxes.append(np.column_stack((*[np.clip(z, 0, 1) for z in coords], scores[idx])))
        return np.concatenate(boxes) if boxes else np.empty((0, 5))

    def view(self, rgb, turns, threshold=.90):
        return self._view_sized(self.model, self.outputs, SIZE, rgb, turns, threshold)

    def boxes(self, rgb, turns=(0, 1, 2, 3)):
        if rgb.shape[0] == FACE_SIZE and rgb.shape[1] == FACE_SIZE:
            low = rgb.reshape(SIZE, 2, SIZE, 2, 3).astype(np.uint16).mean(axis=(1, 3)).astype(np.uint8)
            boxes = np.concatenate([self.view(low, k) for k in turns])
            valid = np.all(boxes[:, 2:4] > boxes[:, :2], axis=1)
            kept = suppress(boxes[valid])
            if kept:
                return kept
            if self._hi is None:
                self._hi = self._compile(FACE_SIZE)
            hi_model, hi_out = self._hi
            boxes = np.concatenate([self._view_sized(hi_model, hi_out, FACE_SIZE, rgb, k) for k in turns])
            valid = np.all(boxes[:, 2:4] > boxes[:, :2], axis=1)
            return suppress(boxes[valid])
        boxes = np.concatenate([self.view(rgb, k) for k in turns])
        valid = np.all(boxes[:, 2:4] > boxes[:, :2], axis=1)
        return suppress(boxes[valid])

"""Read 640×640 RGB frames from stdin and emit WholeBody34 boxes and HFHPE angles."""
import argparse
import json
import math
import sys
from time import perf_counter

import numpy as np

FRAME_SIZE = 640
FRAME_BYTES = FRAME_SIZE * FRAME_SIZE * 3


def decode_cos_sin(values):
    pairs = np.asarray(values).reshape(3, 2)
    return np.degrees(np.arctan2(pairs[:, 1], pairs[:, 0]))


def unrotate_box(box, k):
    x1, y1, x2, y2, score = box
    if k == 1:
        return [1.0 - y2, x1, 1.0 - y1, x2, score]
    if k == 2:
        return [1.0 - x2, 1.0 - y2, 1.0 - x1, 1.0 - y1, score]
    if k == 3:
        return [y1, 1.0 - x2, y2, 1.0 - x1, score]
    return [x1, y1, x2, y2, score]


def nms_boxes(boxes, limit, iou_threshold=.45):
    if not boxes:
        return []
    arr = np.asarray(boxes, dtype=np.float32)
    coords = arr[:, :4]
    scores = arr[:, 4]
    areas = np.prod(np.maximum(0.0, coords[:, 2:] - coords[:, :2]), axis=1)
    order = np.argsort(-scores, kind='stable')
    selected = []
    while order.size and len(selected) < limit:
        first, rest = order[0], order[1:]
        x1, y1, x2, y2, score = arr[first].tolist()
        # Keep decimal confidence cutoffs inclusive across the float32/JSON boundary.
        selected.append([x1, y1, x2, y2, round(score, 7)])
        overlap = np.minimum(coords[first, 2:], coords[rest, 2:]) - np.maximum(coords[first, :2], coords[rest, :2])
        intersection = np.prod(np.maximum(0.0, overlap), axis=1)
        order = rest[intersection <= iou_threshold * (areas[first] + areas[rest] - intersection)]
    return selected


def extract_wholebody_detections(raw, body_min=.20, head_min=.22, face_min=.35):
    def boxes_for_scores(scores, limit, threshold, *, cap_body_size=False):
        keep = scores >= threshold
        centers = raw[keep, :2] / FRAME_SIZE
        half = raw[keep, 2:4] / (2 * FRAME_SIZE)
        boxes = np.clip(np.column_stack((centers - half, centers + half)), 0, 1)
        width, height = (boxes[:, 2:] - boxes[:, :2]).T
        valid = (width > 0) & (height > 0)
        if cap_body_size:
            valid &= (width * height <= .72) & ~((width > .90) & (height > .80))
        boxes, scores = boxes[valid], scores[keep][valid]
        return nms_boxes([[*b.tolist(), float(s)] for b, s in zip(boxes, scores)], limit)

    return (
        boxes_for_scores(raw[:, 4:7].max(axis=1), 8, body_min, cap_body_size=True),
        boxes_for_scores(raw[:, 11], 6, head_min),
        boxes_for_scores(raw[:, 20], 8, face_min),
    )


def crop_head_64(rgb, box):
    height, width = rgb.shape[:2]
    left, top, right, bottom = np.asarray(box[:4]) * [width, height, width, height]
    step = (np.arange(64) + .5 - 32) * (max(right - left, bottom - top) * 1.10 / 64)
    x = np.clip((left + right) * .5 + step - .5, 0, width - 1)
    y = np.clip((top + bottom) * .5 + step - .5, 0, height - 1)
    x0, y0 = x.astype(int), y.astype(int)
    x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
    dx, dy = (x - x0)[None, :, None], (y - y0)[:, None, None]
    upper = (1 - dx) * rgb[y0[:, None], x0] + dx * rgb[y0[:, None], x1]
    lower = (1 - dx) * rgb[y1[:, None], x0] + dx * rgb[y1[:, None], x1]
    return (((1 - dy) * upper + dy * lower).astype(np.float32) / 127.5 - 1)[None]


def derotated_head_face(net, rgb, head_box, roll_deg, score_min=0.90):
    from PIL import Image

    height, width = rgb.shape[:2]
    left, top, right, bottom = np.asarray(head_box[:4]) * [width, height, width, height]
    cx, cy = (left + right) / 2, (top + bottom) / 2
    side = max(right - left, bottom - top) * 1.9
    rad = math.radians(roll_deg)
    cos_r, sin_r, scale = math.cos(rad), math.sin(rad), side / 320.0
    # Pillow maps patch coordinates back into the RGB frame using the positive HFHPE roll.
    a, b = cos_r * scale, sin_r * scale
    d, e = -sin_r * scale, cos_r * scale
    c, f = cx - (a * 160.0 + b * 160.0), cy - (d * 160.0 + e * 160.0)
    patch = Image.fromarray(rgb).transform((320, 320), Image.Transform.AFFINE, (a, b, c, d, e, f),
                                           resample=Image.Resampling.BILINEAR)
    boxes = net.view(np.asarray(patch), 0, threshold=score_min)
    if not len(boxes):
        return None
    x1, y1, x2, y2, score = max(boxes, key=lambda box: box[4])
    u = np.array([x1, x1, x2, x2]) * 320.0
    v = np.array([y1, y2, y1, y2]) * 320.0
    xs = (a * u + b * v + c) / width
    ys = (d * u + e * v + f) / height
    box = np.clip([xs.min(), ys.min(), xs.max(), ys.max()], 0, 1).tolist()
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    return [*box, float(score)]


class HeadPoseModel:
    def __init__(self, yolo_path, hfhpe_path, yunet_path=None):
        import openvino as ov
        from ai_edge_litert.interpreter import Interpreter

        self.yolo = ov.Core().compile_model(str(yolo_path), 'CPU', {
            'INFERENCE_NUM_THREADS': 2, 'INFERENCE_PRECISION_HINT': 'f32',
        })
        self.pose = Interpreter(model_path=str(hfhpe_path), num_threads=2)
        self.pose.allocate_tensors()
        self.images = self.pose.get_input_details()[0]['index']
        self.outputs = {detail['name']: detail['index'] for detail in self.pose.get_output_details()}
        self.yunet = None
        if yunet_path is not None:
            from face_yunet import YuNet

            self.yunet = YuNet(yunet_path)
        self.preferred_k = 0
        self.frame_index = 0
        self.alt_index = 0

    def head_pose(self, rgb, box):
        self.pose.set_tensor(self.images, crop_head_64(rgb, box))
        self.pose.invoke()
        yaw, pitch, roll = decode_cos_sin(self.pose.get_tensor(self.outputs['cos_sin']))
        kappa = self.pose.get_tensor(self.outputs['kappa']).reshape(3)
        return {'box': box, 'yaw': round(float(yaw), 1), 'pitch': round(float(pitch), 1),
                'roll': round(float(roll), 1), 'kappa': [round(float(k), 2) for k in kappa]}

    def _detect_view(self, rgb, k=0):
        view = rgb if k == 0 else np.rot90(rgb, k)
        frame = np.ascontiguousarray(view.transpose(2, 0, 1)[None], dtype=np.float32) / 255
        bodies, head_boxes, faces = extract_wholebody_detections(self.yolo(frame)[0][0].T)
        if k == 0:
            return bodies, head_boxes, faces
        return (
            [unrotate_box(b, k) for b in bodies],
            [unrotate_box(b, k) for b in head_boxes],
            [unrotate_box(b, k) for b in faces],
        )

    def score(self, rgb):
        started = perf_counter()
        self.frame_index += 1
        bodies, head_boxes, faces = self._detect_view(rgb, self.preferred_k)
        if (self.frame_index % 6 == 0 or not any(box[4] >= .35 for box in head_boxes)
                or not any(box[4] >= .30 for box in bodies)):
            views = {self.preferred_k: (bodies, head_boxes, faces)}
            alternates = [k for k in (0, 1, 3) if k != self.preferred_k]
            alternate_k = alternates[self.alt_index]
            self.alt_index = (self.alt_index + 1) % 2
            views[alternate_k] = self._detect_view(rgb, alternate_k)
            self.preferred_k = max(views, key=lambda k: (
                round(sum(box[4] for boxes in views[k][:2] for box in boxes), 7), -k))
            bodies, head_boxes, faces = (
                nms_boxes([box for view in views.values() for box in view[i]], limit)
                for i, limit in enumerate((8, 6, 8))
            )
        heads = [self.head_pose(rgb, box) for box in head_boxes]
        if self.yunet is not None:
            rescued_faces = []
            for head in heads:
                face = head['face'] = derotated_head_face(self.yunet, rgb, head['box'], head['roll'])
                if face is not None:
                    rescued_faces.append(face)
            if rescued_faces:
                faces = nms_boxes(faces + rescued_faces, 8)
        return {'bodies': bodies, 'heads': heads, 'faces': faces, 'ms': round((perf_counter() - started) * 1000, 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('yolo_model')
    parser.add_argument('hfhpe_model')
    parser.add_argument('--yunet', metavar='YUNET_ONNX_PATH')
    args = parser.parse_args()
    model = HeadPoseModel(args.yolo_model, args.hfhpe_model, yunet_path=args.yunet)
    while len(data := sys.stdin.buffer.read(FRAME_BYTES)) == FRAME_BYTES:
        frame = np.frombuffer(data, dtype=np.uint8).reshape(FRAME_SIZE, FRAME_SIZE, 3)
        print(json.dumps(model.score(frame), allow_nan=False, separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()

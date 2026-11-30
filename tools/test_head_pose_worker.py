import json
from pathlib import Path
import subprocess
import sys
import unittest

import numpy as np

from head_pose_worker import HeadPoseModel, crop_head_64, decode_cos_sin, extract_wholebody_detections, unrotate_box


class HeadPoseWorkerTests(unittest.TestCase):
    def test_decodes_pinto_angle_order_and_sign(self):
        np.testing.assert_allclose(decode_cos_sin([[0, 1, 0, -1, -1, 0]]), [90, -90, 180])

    def test_class_threshold_nms_normalization_and_limits(self):
        raw = np.zeros((20, 38), dtype=np.float32)
        raw[:10, :4] = [[32 + i * 64, 64, 32, 64] for i in range(10)]
        raw[:10, 4] = .65
        raw[0, 4] = .85
        raw[10, :4], raw[10, 4] = raw[0, :4], .70
        raw[11:18, :4] = [[32 + i * 64, 64, 32, 64] for i in range(7)]
        raw[11:18, 11] = .75
        raw[18, :4], raw[18, 20] = [8, 8, 32, 32], .35
        raw[19, :4], raw[19, 20] = [250, 250, 32, 32], .34
        bodies, heads, faces = extract_wholebody_detections(raw)
        self.assertEqual((len(bodies), len(heads), len(faces)), (8, 6, 1))
        np.testing.assert_allclose(bodies[0], [.025, .05, .075, .15, .85])
        np.testing.assert_allclose(bodies[1][:4], [.125, .05, .175, .15])
        np.testing.assert_allclose(faces[0], [0, 0, .0375, .0375, .35])

    def test_unrotate_box_inverts_each_numpy_rotation(self):
        mask = np.zeros((8, 16), dtype=bool)
        mask[1:3, 2:7] = True
        for k in range(4):
            with self.subTest(k=k):
                rotated = np.rot90(mask, k)
                height, width = rotated.shape
                y, x = np.nonzero(rotated)
                box = [min(x) / width, min(y) / height, (max(x) + 1) / width, (max(y) + 1) / height, .42]
                self.assertEqual(unrotate_box(box, k), [.125, .125, .4375, .375, .42])

    def test_merges_body_classes_and_retains_low_scores(self):
        raw = np.zeros((8, 38), dtype=np.float32)
        raw[:, :4] = [[64, 80, 64, 96], [65, 80, 64, 96], [220, 80, 64, 96], [400, 80, 64, 96],
                      [500, 80, 64, 96], [64, 64, 32, 32], [220, 64, 32, 32], [400, 64, 32, 32]]
        raw[0, 4], raw[1, 5], raw[2, 6], raw[3, 4], raw[4, 6] = .23, .35, .20, .28, .199
        raw[5:, 11] = [.22, .219, .42]
        bodies, heads, faces = extract_wholebody_detections(raw)
        self.assertEqual(len(bodies), 3)
        np.testing.assert_allclose([body[0] for body in bodies], [33 / 640, 368 / 640, 188 / 640])
        np.testing.assert_allclose([body[4] for body in bodies], [.35, .28, .20])
        self.assertEqual([head[4] for head in heads], [.42, .22])
        self.assertEqual(faces, [])

    def test_sticky_orientation_uses_fallback_then_refreshes_on_sixth_frame(self):
        rgb = np.zeros((640, 640, 3), dtype=np.uint8)
        upright_head = [.6, .3, .7, .4, .5]
        horizontal_head = [.2, .2, .3, .3, .35]
        horizontal_body = [.2, .2, .6, .4, .3]
        calls = []
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.preferred_k = model.frame_index = 0

        def detect_view(image, k):
            self.assertIs(image, rgb)
            calls.append(k)
            if k == 0:
                return [], [upright_head], []
            if k == 1:
                return [horizontal_body], [horizontal_head], []
            return [], [], []

        def estimate_pose(image, box):
            self.assertIs(image, rgb)
            return {'box': box, 'yaw': 0, 'pitch': 0, 'roll': 0, 'kappa': [1, 1, 1]}

        model._detect_view = detect_view
        model.head_pose = estimate_pose
        for frame in range(1, 7):
            with self.subTest(frame=frame):
                calls.clear()
                result = model.score(rgb)
                self.assertEqual(calls, [0, 1, 3] if frame == 1 else [1, 0, 3] if frame == 6 else [1])
                self.assertEqual(model.preferred_k, 1)
                np.testing.assert_allclose(result['bodies'], [horizontal_body])
                expected = [upright_head, horizontal_head] if frame in (1, 6) else [horizontal_head]
                np.testing.assert_allclose([head['box'] for head in result['heads']], expected)

    def test_missing_strong_head_triggers_sweep_and_equal_scores_restore_upright(self):
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.preferred_k, model.frame_index = 3, 1
        body = [.1, .2, .6, .8, .7]
        head = [.15, .2, .25, .3, .34]
        calls = []

        def detect_view(rgb, k):
            calls.append(k)
            return [body], [head], []

        model._detect_view = detect_view
        model.head_pose = lambda rgb, box: {'box': box}
        model.score(np.zeros((640, 640, 3), dtype=np.uint8))
        self.assertEqual(calls, [3, 0, 1])
        self.assertEqual(model.preferred_k, 0)

    def test_crop_has_bilinear_padding_rgb_order_and_normalization(self):
        rgb = np.zeros((640, 640, 3), dtype=np.uint8)
        rgb[:, :, 0] = np.minimum(np.arange(640), 255)
        rgb[:, :, 1] = 255
        crop = crop_head_64(rgb, [0, 0, .2, .1, .9])
        self.assertEqual(crop.shape, (1, 64, 64, 3))
        self.assertEqual(crop.dtype, np.float32)
        np.testing.assert_allclose(crop[0, 0, 0], [-1, 1, -1])
        self.assertAlmostEqual(float(crop[0, 32, 32, 0]), (64 + .5 * 140.8 / 64 - .5) / 127.5 - 1)

    def test_two_synthetic_frames_use_the_persistent_model_protocol(self):
        folder = Path(__file__).resolve().parents[1] / '.local' / 'face-check'
        yolo = folder / 'yolov9_t_wholebody34_0100_1x3x640x640.onnx'
        hfhpe = folder / 'hfhpe_yawnet_1x3x64x64_float32.webgpu.tflite'
        if not (yolo.is_file() and hfhpe.is_file()):
            self.skipTest('Local YOLO and HFHPE weights are unavailable')
        frame = np.full((640, 640, 3), 128, dtype=np.uint8)
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('head_pose_worker.py')), str(yolo), str(hfhpe)],
                                input=frame.tobytes() * 2 + b'partial frame', capture_output=True, check=True, timeout=30)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(set(row), {'bodies', 'heads', 'faces', 'ms'})
            self.assertGreaterEqual(row['ms'], 0)
        # A plain frame need not trigger YOLO. Exercise HFHPE on a known synthetic crop separately.
        head = HeadPoseModel(yolo, hfhpe).head_pose(frame, [.4, .4, .6, .6, .9])
        self.assertTrue(all(-180 <= head[axis] <= 180 for axis in ('yaw', 'pitch', 'roll')))
        self.assertEqual(len(head['kappa']), 3)
        self.assertTrue(np.isfinite(head['kappa']).all())

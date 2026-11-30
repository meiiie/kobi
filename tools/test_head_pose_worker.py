import json
from pathlib import Path
import subprocess
import sys
import unittest

import numpy as np

from head_pose_worker import crop_head_64, decode_cos_sin, extract_wholebody_detections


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
        from head_pose_worker import HeadPoseModel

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

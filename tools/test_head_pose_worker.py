import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

import numpy as np

from head_pose_worker import (
    HeadPoseModel, crop_head_64, decode_cos_sin, derotated_head_face, extract_wholebody_detections, unrotate_box,
)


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

    def test_filters_full_frame_bodies_without_capping_heads_or_faces(self):
        raw = np.zeros((2, 38), dtype=np.float32)
        raw[0, :4] = np.array([.49, .48, .94, .88]) * 640
        raw[0, [4, 11, 20]] = .58
        raw[1, :4] = [320, 320, 256, 384]
        raw[1, 6] = .45

        bodies, heads, faces = extract_wholebody_detections(raw)
        np.testing.assert_allclose(bodies, [[.3, .2, .7, .8, .45]])
        np.testing.assert_allclose(heads, [[.02, .04, .96, .92, .58]], atol=1e-7)
        np.testing.assert_allclose(faces, [[.02, .04, .96, .92, .58]], atol=1e-7)

    def test_sticky_orientation_uses_fallback_then_refreshes_on_sixth_frame(self):
        rgb = np.zeros((640, 640, 3), dtype=np.uint8)
        upright_head = [.6, .3, .7, .4, .5]
        horizontal_head = [.2, .2, .3, .3, .35]
        horizontal_body = [.2, .2, .6, .4, .3]
        calls = []
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.yunet = None
        model.preferred_k = model.frame_index = model.alt_index = 0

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
        for frame in range(1, 13):
            with self.subTest(frame=frame):
                calls.clear()
                result = model.score(rgb)
                self.assertEqual(calls, {1: [0, 1], 6: [1, 3], 12: [1, 0]}.get(frame, [1]))
                self.assertEqual(model.preferred_k, 1)
                np.testing.assert_allclose(result['bodies'], [horizontal_body])
                expected = [upright_head, horizontal_head] if frame in (1, 12) else [horizontal_head]
                np.testing.assert_allclose([head['box'] for head in result['heads']], expected)

    def test_missing_strong_head_checks_alternate_and_equal_scores_restore_upright(self):
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.yunet = None
        model.preferred_k, model.frame_index = 3, 1
        model.alt_index = 0
        body = [.1, .2, .6, .8, .7]
        head = [.15, .2, .25, .3, .34]
        calls = []

        def detect_view(rgb, k):
            calls.append(k)
            return [body], [head], []

        model._detect_view = detect_view
        model.head_pose = lambda rgb, box: {'box': box}
        model.score(np.zeros((640, 640, 3), dtype=np.uint8))
        self.assertEqual(calls, [3, 0])
        self.assertEqual(model.preferred_k, 0)

    def test_empty_frames_check_both_alternates_with_two_views_per_frame(self):
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.yunet = None
        model.preferred_k = model.frame_index = model.alt_index = 0
        rgb = np.zeros((640, 640, 3), dtype=np.uint8)
        model._detect_view = Mock(return_value=([], [], []))

        for alternate in (1, 3):
            model._detect_view.reset_mock()
            result = model.score(rgb)
            self.assertEqual([call.args[1] for call in model._detect_view.call_args_list], [0, alternate])
            self.assertEqual((result['bodies'], result['heads'], result['faces']), ([], [], []))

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

    def test_derotation_uses_positive_roll_and_maps_the_best_face_back(self):
        rgb = np.zeros((640, 640, 3), dtype=np.uint8)
        # Under +90° roll, patch right points up in the source and patch down points right.
        rgb[269:275, 333:339, 0] = 255
        rgb[349:355, 301:307, 2] = 255
        head = [.5 - 80 / 1.9 / 640, .45, .5 + 80 / 1.9 / 640, .55, .95]
        net = Mock()
        net.view.return_value = np.array([[.1, .1, .2, .2, .91], [.6, .5, .8, .7, .94]])

        face = derotated_head_face(net, rgb, head, 90)
        net.view.assert_called_once()
        patch, turns = net.view.call_args.args
        self.assertEqual(turns, 0)
        self.assertEqual(net.view.call_args.kwargs, {'threshold': .90})
        self.assertEqual(patch.shape, (320, 320, 3))
        np.testing.assert_array_equal(patch[192, 256], [255, 0, 0])
        np.testing.assert_array_equal(patch[128, 96], [0, 0, 255])
        np.testing.assert_allclose(face, [320 / 640, 272 / 640, 352 / 640, 304 / 640, .94])

    def test_derotation_pads_past_the_frame_and_clips_a_partial_face(self):
        rgb = np.full((640, 640, 3), 255, dtype=np.uint8)
        net = Mock()
        net.view.return_value = np.array([[0, .25, .5, .75, .92]])

        face = derotated_head_face(net, rgb, [0, .4, .1, .6, .95], 0)
        patch = net.view.call_args.args[0]
        np.testing.assert_array_equal(patch[160, 0], [0, 0, 0])
        np.testing.assert_array_equal(patch[160, 160], [255, 255, 255])
        np.testing.assert_allclose(face, [0, .405, .05, .595, .92])

    def test_derotation_merges_faces_and_preserves_null_for_a_miss(self):
        model = HeadPoseModel.__new__(HeadPoseModel)
        model.preferred_k = model.frame_index = 0
        model.yunet = Mock()
        model.yunet.view.side_effect = [np.array([[.25, .25, .75, .75, .94]]), np.empty((0, 5))]
        body = [.1, .1, .9, .9, .8]
        head_boxes = [[.4, .4, .6, .6, .85], [.7, .4, .9, .6, .8]]
        model._detect_view = lambda rgb, k: ([body], head_boxes, [[.41, .41, .59, .59, .8]])
        model.head_pose = lambda rgb, box: {'box': box, 'roll': 0}

        result = model.score(np.zeros((640, 640, 3), dtype=np.uint8))
        np.testing.assert_allclose(result['faces'], [[.405, .405, .595, .595, .94]])
        np.testing.assert_allclose(result['heads'][0]['face'], result['faces'][0])
        self.assertIsNone(result['heads'][1]['face'])

    def test_local_yunet_scores_a_synthetic_head_crop(self):
        root = Path(__file__).resolve().parents[1]
        folder = root / '.local' / 'face-check'
        yolo = folder / 'yolov9_t_wholebody34_0100_1x3x640x640.onnx'
        hfhpe = folder / 'hfhpe_yawnet_1x3x64x64_float32.webgpu.tflite'
        yunet = root / 'runtime' / 'analysis' / 'yunet.onnx'
        if not yunet.is_file():
            yunet = folder / 'yunet.onnx'
        if not all(path.is_file() for path in (yolo, hfhpe, yunet)):
            self.skipTest('Local YOLO, HFHPE and YuNet weights are unavailable')
        model = HeadPoseModel(yolo, hfhpe, yunet_path=yunet)
        # Supply a head box so HFHPE and YuNet both run even on a blank frame.
        model._detect_view = lambda rgb, k: ([[.1, .1, .9, .9, .8]], [[.4, .4, .6, .6, .9]], [])
        head, = model.score(np.full((640, 640, 3), 128, dtype=np.uint8))['heads']
        face = head['face']
        if face is not None:
            self.assertEqual(len(face), 5)
            self.assertTrue(all(isinstance(value, float) and 0 <= value <= 1 for value in face))

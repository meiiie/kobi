"""Regression checks for time-based observations in the local expert viewer."""
from unittest import TestCase, main
from unittest.mock import patch

import numpy as np

from track_crib_video import SleepWindow, Timeline


class ReviewTiming(TestCase):
    def test_face_needs_repeat_evidence_and_restarts_after_unknown(self):
        timeline = Timeline()
        for time, state, expected in [(0, 'occluded', 'unknown'), (.6, 'occluded', 'unknown'),
                                      (1.1, 'occluded', 'occluded'), (1.6, 'unknown', 'unknown'),
                                      (2, 'occluded', 'unknown'), (3.1, 'occluded', 'occluded')]:
            self.assertEqual(timeline.sample('face', state, time, 1, time+.2), expected)
        self.assertEqual([r['start_s'] for r in timeline.rows], [0, 2])
        self.assertEqual([r['recognized_s'] for r in timeline.rows], [1.3, 3.3])

    def test_sleep_requires_a_continuous_window_after_each_reset(self):
        with patch('track_crib_video.load_head', return_value={'weights':np.full(1024,1/1024), 'bias':0}):
            sleep = SleepWindow()
        def block(start, score):
            sleep.accept(start, start+2, np.full(1024, score))
        for t in range(0,88,2):
            block(t, -5)
        self.assertEqual(sleep.state, 'unknown')

        block(88, -5)
        self.assertEqual(sleep.state, 'asleep')
        sleep.reset()
        for t in range(130,218,2):
            block(t, 5)
        self.assertEqual(sleep.state, 'unknown')
        block(218, 5)
        self.assertEqual(sleep.state, 'awake')
        for t in range(220,310,2):
            block(t, 0)
        self.assertEqual(sleep.state, 'unknown')

    def test_temporal_pooling_tracks_variation_when_the_mean_is_constant(self):
        from sleep_features import pool_stacks
        alternating = np.asarray([np.zeros(1024), np.ones(1024)] * 2)
        steady = np.full((4,1024), .5)
        np.testing.assert_array_equal(pool_stacks(steady, 'mean'), pool_stacks(alternating, 'mean'))
        features = pool_stacks(alternating, 'temporal').reshape(3,1024)
        np.testing.assert_allclose(features[1], .5)
        np.testing.assert_allclose(features[2], 1)
        np.testing.assert_allclose(pool_stacks(steady, 'temporal')[1024:], 0)


if __name__ == '__main__':
    main()

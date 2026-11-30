import assert from 'node:assert/strict';
import test from 'node:test';
import { MultiTracker, projectHeadAxes } from '../web/tracker.mjs';

const detection = (x, angles = {}) => ({ box: [x, .2, x + .06, .28, .85], ...angles });

test('a small head keeps its ID across non-overlapping frames and the box is smoothed', () => {
  const tracker = new MultiTracker({ alpha: .5 });
  assert.equal(tracker.update([detection(.10)], 0)[0].id, 1);
  const [track] = tracker.update([detection(.26)], 100);
  assert.equal(track.id, 1);
  assert.ok(Math.abs(track.box[0] - .18) < 1e-9);
  assert.equal(track.age, 2);
});

test('two detections retain separate IDs when their detection order reverses', () => {
  const tracker = new MultiTracker();
  tracker.update([detection(.1), detection(.6)], 0);
  const tracks = tracker.update([detection(.61), detection(.12)], 100);
  assert.deepEqual(tracks.map(track => track.id), [2, 1]);
});

test('occluded tracks are hidden, recovered before expiry, and replaced after expiry', () => {
  const tracker = new MultiTracker({ maxMissMs: 1500 });
  tracker.update([detection(.1)], 0);
  assert.deepEqual(tracker.update([], 700), []);
  assert.equal(tracker.update([detection(.1)], 1400)[0].id, 1);
  assert.equal(tracker.update([detection(.1)], 2901)[0].id, 2);
  tracker.reset();
  assert.equal(tracker.update([detection(.1)], 3000)[0].id, 1);
});

test('all three angles smooth through the ±180° seam', () => {
  const tracker = new MultiTracker({ alpha: .5 });
  tracker.update([detection(.1, { yaw: 175, pitch: -175, roll: 175 })], 0);
  const [track] = tracker.update([detection(.1, { yaw: -175, pitch: 175, roll: -175, kappa: [1, 2, 3] })], 100);
  for (const angle of [track.yaw, track.pitch, track.roll]) assert.ok(Math.abs(Math.abs(angle) - 180) < 1e-9);
  assert.deepEqual(track.kappa, [1, 2, 3]);
});

test('head axes follow PINTO screen-space cardinal orientations', () => {
  for (const [angles, expected] of [
    [[0, 0, 0], { x: [1, 0], y: [0, 1], z: [0, 0] }],
    [[90, 0, 0], { x: [0, 0], y: [0, 1], z: [-1, 0] }],
    [[0, 90, 0], { x: [1, 0], y: [0, 0], z: [0, -1] }],
    [[0, 0, 90], { x: [0, -1], y: [1, 0], z: [0, 0] }],
  ]) {
    const axes = projectHeadAxes(...angles);
    for (const [key, direction] of Object.entries(expected)) {
      assert.ok(axes[key].every((value, i) => Math.abs(value - direction[i]) < 1e-9));
    }
  }
});

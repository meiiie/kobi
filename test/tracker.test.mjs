import assert from 'node:assert/strict';
import test from 'node:test';
import { describeHeadDirection, linkBodyTracks, MultiTracker, pickHeadAtPoint, projectHeadAxes } from '../web/tracker.mjs';

const detection = (x, angles = {}, score = .85) => ({ box: [x, .2, x + .06, .28, score], ...angles });

test('head direction uses yaw boundaries, wraps angles and abstains at low confidence', () => {
  assert.equal(describeHeadDirection(Infinity, 3), '');
  assert.equal(describeHeadDirection(90, 1.99), '');
  assert.equal(describeHeadDirection(-45), 'Hướng mặt về camera');
  assert.equal(describeHeadDirection(405, 2), 'Hướng mặt về camera');
  assert.equal(describeHeadDirection(125, 2), 'Quay mặt sang trái');
  assert.equal(describeHeadDirection(235, 2), 'Quay mặt sang phải');
  assert.equal(describeHeadDirection(-126, 3), 'Quay mặt khỏi camera');
});

test('head hit testing prefers the smallest padded box and returns null for misses', () => {
  const heads = [
    { id: 1, box: [.1, .1, .6, .6] },
    { id: 2, box: [.2, .2, .4, .4] },
    { id: 3, box: [.38, .3, .46, .42] },
  ];
  assert.equal(pickHeadAtPoint(heads, .25, .25), 2);
  assert.equal(pickHeadAtPoint(heads, .39, .35), 3);
  assert.equal(pickHeadAtPoint(heads, .07, .3), 1);
  assert.equal(pickHeadAtPoint(heads, .07, .3, 0), null);
  assert.equal(pickHeadAtPoint(heads, .8, .8), null);
});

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

test('association accepts nearby non-overlapping boxes or a 0.16 IoU at longer distances', () => {
  const nearby = new MultiTracker();
  nearby.update([detection(.10)], 0);
  assert.equal(nearby.update([detection(.37)], 100)[0].id, 1);

  const overlapping = new MultiTracker();
  overlapping.update([{ box: [0, 0, .5, .5, .85] }], 0);
  assert.equal(overlapping.update([{ box: [.36, 0, .86, .5, .85] }], 100)[0].id, 1);
});

test('a confirmed track coasts for 1200 ms, then stays hidden until reacquired or expired', () => {
  const tracker = new MultiTracker();
  const [first] = tracker.update([detection(.1, { yaw: 10, kappa: [1, 2, 3] })], 0);
  assert.equal(first.coasting, false);
  assert.deepEqual(tracker.update([], 1200), [{ ...first, coasting: true }]);
  assert.deepEqual(tracker.update([], 1201), []);
  const [recovered] = tracker.update([detection(.1, {}, .22)], 8000);
  assert.equal(recovered.id, 1);
  assert.equal(recovered.coasting, false);
  assert.equal(recovered.age, 2);
  assert.equal(tracker.update([detection(.1)], 16001)[0].id, 2);
  tracker.reset();
  assert.equal(tracker.update([detection(.1)], 17000)[0].id, 1);
});

test('a 35% pillow detection never takes an ID and a tentative head needs two qualifying frames', () => {
  const tracker = new MultiTracker();
  const pillow = detection(.8, {}, .35), head = detection(.1, {}, .42);
  assert.deepEqual(tracker.update([head, pillow], 0), []);
  assert.deepEqual(tracker.update([pillow, detection(.1, {}, .41)], 100), []);
  const [confirmed, ...rest] = tracker.update([pillow, head], 200);
  assert.deepEqual(rest, []);
  assert.equal(confirmed.id, 1);
  assert.equal(confirmed.age, 2);
});

test('an expired tentative track never spends an ID and 0.75 confirms on the first hit', () => {
  const tracker = new MultiTracker();
  const tentative = detection(.1, {}, .749);
  assert.deepEqual(tracker.update([tentative], 0), []);
  assert.deepEqual(tracker.update([tentative], 1201), []);
  assert.deepEqual(tracker.update([detection(.1, {}, .75), detection(.8, {}, .75)], 1202)
    .map(({ id, age }) => [id, age]), [[1, 2], [2, 1]]);
});

test('high matches take priority and low matches sustain only remaining confirmed tracks', () => {
  const tracker = new MultiTracker();
  tracker.update([detection(.1), detection(.6)], 0);
  const tracks = tracker.update([
    detection(.1, {}, .41), detection(.7, {}, .219), detection(.6, {}, .22), detection(.2),
  ], 100);
  assert.deepEqual(tracks.map(({ id, box, coasting }) => [id, box[4], coasting]), [[2, .22, false], [1, .85, false]]);
});

test('confirmed tracks have priority over better tentative matches', () => {
  const tracker = new MultiTracker();
  const unconfirmed = detection(.23, {}, .6);
  assert.deepEqual(tracker.update([detection(.1), unconfirmed], 0).map(({ id }) => id), [1]);
  assert.deepEqual(tracker.update([unconfirmed], 100).map(({ id, coasting }) => [id, coasting]), [[1, false]]);
});

test('scores below the tracking floor cannot refresh a confirmed track', () => {
  const tracker = new MultiTracker();
  tracker.update([detection(.1)], 0);
  assert.equal(tracker.update([detection(.1, {}, .219)], 1200)[0].coasting, true);
  assert.deepEqual(tracker.update([detection(.1, {}, .219)], 1201), []);
});

test('body score and hit-count overrides apply to confirmation and recovery', () => {
  const tracker = new MultiTracker({ initScore: .34, trackScore: .20, minHits: 3 });
  const body = detection(.1, {}, .34);
  assert.deepEqual(tracker.update([body], 0), []);
  assert.deepEqual(tracker.update([body], 100), []);
  assert.equal(tracker.update([body], 200)[0].id, 1);
  assert.equal(tracker.update([detection(.1, {}, .20)], 1500)[0].id, 1);
});

test('custom coast and expiry windows apply independently', () => {
  const tracker = new MultiTracker({ coastMs: 0, maxMissMs: 1500 });
  tracker.update([detection(.1)], 0);
  assert.deepEqual(tracker.update([], 1), []);
  assert.equal(tracker.update([detection(.1)], 1500)[0].id, 1);
  assert.equal(tracker.update([detection(.1)], 3001)[0].id, 2);
});

test('body links are one-to-one, favor smaller enclosures and accept padding', () => {
  const heads = [
    { id: 1, box: [.29, .29, .31, .31] },
    { id: 2, box: [.79, .49, .81, .51] },
  ];
  const bodies = [
    { id: 7, box: [.1, .1, .6, .8] },
    { id: 8, box: [.2, .2, .4, .4] },
    { id: 9, box: [.62, .42, .73, .58] },
    { id: 10, box: [.44, .44, .55, .55] },
  ];
  assert.deepEqual(linkBodyTracks(heads, bodies), bodies.map((body, i) => ({
    ...body, personId: [7, 1, 2, 10][i], headId: [null, 1, 2, null][i],
  })));
  assert.ok(bodies.every(body => !Object.hasOwn(body, 'personId')));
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

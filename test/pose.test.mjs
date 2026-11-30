import assert from 'node:assert/strict';
import test from 'node:test';
import * as pose from '../web/pose.mjs';

test('outer joints need 0.45 confidence while face and torso still accept 0.35', () => {
  const outer = [9, 10, 13, 14, 15, 16];
  const points = Array.from({ length: 17 }, (_, i) => [.5, .5, outer.includes(i) ? .449 : .35]);
  assert.deepEqual(pose.visibleJoints(points, 640, 320), points.map((_, i) => outer.includes(i) ? null : [.5, .5]));

  for (const i of outer) points[i][2] = .45;
  assert.deepEqual(pose.visibleJoints(points, 640, 320), points.map(() => [.5, .5]));
});

test('ROI validation rejects malformed coordinates and crops outside the tolerance', () => {
  const crop = { x: .125, y: .25, w: .5, h: .5 };
  assert.deepEqual(pose.validRoi(crop), crop);
  for (const value of [null, [], {}, { ...crop, x: '0.125' }, { ...crop, y: NaN },
    { ...crop, w: Infinity }, { ...crop, h: -Infinity }, { ...crop, x: -.001 }, { ...crop, y: -.001 },
    { ...crop, x: 1 }, { ...crop, y: 1 }, { ...crop, w: .049 }, { ...crop, h: .049 },
    { ...crop, w: .877 }, { ...crop, h: .752 }]) {
    assert.equal(pose.validRoi(value), null);
  }
});

test('ROI validation clamps minor overshoot and returns a reusable minimum-size crop', () => {
  assert.deepEqual(pose.validRoi({ x: .875, y: .75, w: .126, h: .251 }),
    { x: .875, y: .75, w: .125, h: .25 });
  const clamped = pose.validRoi({ x: .9505, y: .9505, w: .05, h: .05 });
  assert.deepEqual(clamped, { x: .95, y: .95, w: .05, h: .05 });
  assert.deepEqual(pose.validRoi(clamped), clamped);
});

function poseFixture(t, { width = 2304, faceDetector = true } = {}) {
  const draws = [];
  const reads = [];
  const pills = [];
  const labels = [];
  const strokes = [];
  function canvas() {
    const surface = {};
    const ctx = {
      canvas: surface,
      globalAlpha: 1,
      drawImage: (...args) => draws.push({ target: surface, args }),
      fillRect(x, y, w, h) {
        if (this.fillStyle === '#0b1220e6') pills.push({ x, y, w, h });
      },
      getImageData: (_x, _y, w, h) => {
        reads.push(w);
        return { data: new Uint8ClampedArray(w * h * 4) };
      },
      translate() { pills.length = labels.length = strokes.length = 0; },
      strokeRect(...rect) { strokes.push({ rect, color: this.strokeStyle, alpha: this.globalAlpha, width: this.lineWidth }); },
      beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, arc() {}, fill() {},
      fillText(text) { labels.push({ text, color: this.fillStyle, alpha: this.globalAlpha }); },
      measureText: text => ({ width: text.length * 6 }),
    };
    surface.getContext = () => ctx;
    return surface;
  }
  globalThis.document = { createElement: canvas, hidden: false };
  t.after(() => { delete globalThis.document; });
  const video = { videoWidth: width, videoHeight: 1296, currentTime: 0, paused: false };
  const requests = [];
  const scorer = {
    request(kind, rgb) {
      requests.push([kind, rgb.length]);
      return kind === 'face' ? { boxes: [] } : { points: [] };
    },
  };
  const errors = [];
  const tracker = new pose.VideoPose(canvas(), () => errors.push('inference failed'), () => {}, faceDetector, scorer);
  t.after(() => assert.deepEqual(errors, []));
  const sample = (seconds, crop) => {
    video.currentTime = seconds;
    return tracker.sample(video, crop);
  };
  return { video, tracker, sample, draws, reads, requests, pills, labels, strokes };
}

for (const [name, width, crop, expected] of [
  ['uncropped 3MP', 2304, undefined, 'Chưa thấy mặt · Bấm Chọn vùng quanh bé'],
  ['nearly full width and height', 1280, { x: 0, y: 0, w: .99, h: .99 }, 'Chưa thấy mặt · Bấm Chọn vùng quanh bé'],
  ['cropped width', 2304, { x: .25, y: 0, w: .5, h: 1 }, 'Chưa tìm thấy khuôn mặt'],
  ['cropped height', 2304, { x: 0, y: .25, w: 1, h: .5 }, 'Chưa tìm thấy khuôn mặt'],
  ['narrow frame', 1279, undefined, 'Chưa tìm thấy khuôn mặt'],
]) {
  test(`zero-face guidance after one second on ${name}`, async t => {
    const { tracker, sample } = poseFixture(t, { width });
    await sample(0, crop);
    await sample(.5, crop);
    await sample(.999, crop);
    assert.equal(tracker.label, '');
    await sample(1, crop);
    assert.equal(tracker.label, expected);
  });
}

test('face and pose inference share one letterboxed crop of the 3MP video', async t => {
  const { video, sample, draws, requests } = poseFixture(t);
  await sample(0, { x: .25, y: .25, w: .5, h: .5 });
  assert.equal(draws.length, 2);
  assert.equal(draws[0].target.width, 640);
  assert.deepEqual(draws[0].args, [video, 576, 324, 1152, 648, 0, 140, 640, 360]);
  assert.equal(draws[1].target.width, 192);
  assert.deepEqual(draws[1].args, [draws[0].target, 0, 0, 192, 192]);
  assert.deepEqual(requests.sort(), [['face', 640 * 640 * 3], ['pose', 192 * 192 * 3]]);
});

test('pose-only inference still letterboxes the crop directly from the video', async t => {
  const { video, sample, draws, requests } = poseFixture(t, { faceDetector: false });
  await sample(0, { x: .25, y: .25, w: .5, h: .5 });
  assert.equal(draws.length, 1);
  assert.equal(draws[0].target.width, 192);
  assert.deepEqual(draws[0].args, [video, 576, 324, 1152, 648, 0, 42, 192, 108]);
  assert.deepEqual(requests, [['pose', 192 * 192 * 3]]);
});

test('inspection shares YuNet RGB and leaves observations running while head analysis is busy', async t => {
  const { tracker, sample, reads } = poseFixture(t);
  const head = Promise.withResolvers();
  const inputs = {};
  const stats = [], observations = [];
  const boxes = [[.2, .3, .3, .4, .9], [.5, .4, .6, .6, .95]];
  tracker.useHeadPose = true;
  tracker.onTelemetry = value => stats.push(value);
  tracker.onObservation = value => observations.push(value);
  tracker.scorer.request = (kind, rgb) => {
    inputs[kind] = rgb;
    if (kind === 'head') return head.promise;
    if (kind === 'face') return { boxes };
    return { points: Array.from({ length: 17 }, () => [.5, .5, .9]) };
  };

  await sample(0);
  assert.equal(inputs.head, undefined);
  tracker.setInspect(true);
  await sample(.34);
  assert.equal(inputs.head, inputs.face);
  assert.deepEqual(reads, [192, 640, 192, 640]);
  assert.equal(stats.at(-1).faceCount, 2);
  assert.equal(stats.at(-1).poseJoints, 17);
  assert.equal(stats.at(-1).headMs, null);
  assert.deepEqual(observations.at(-1), { faces: 2, torso: null, faceVisible: false, seconds: .34 });
  head.resolve(null);
  await head.promise;
  await sample(.68);
  assert.equal(observations.length, 3);
  assert.equal(stats.at(-1).faceCount, 2);
  tracker.setInspect(false);
  assert.equal(stats.at(-1), null);
  assert.equal(tracker.overlay.hidden, true);
});

test('inspection pins cropped heads, highlights linked bodies and recovers the pin after an occlusion', async t => {
  const { tracker, sample, labels, strokes } = poseFixture(t);
  const stats = [];
  const head = (box, yaw, kappa, face = null) => ({ box, yaw, pitch: 0, roll: 0, kappa: [kappa, 1, 1], face });
  const first = head([.13, .29, .20, .37, .85], 90, 3, [.14, .31, .19, .35, .94]);
  const second = head([.55, .29, .62, .37, .8], 0, 1);
  const bodies = [[.1, .25, .27, .65, .85], [.52, .25, .7, .65, .85]];
  let heads = [first, second];
  tracker.useHeadPose = true;
  tracker.onTelemetry = value => stats.push(value);
  tracker.scorer.request = kind => {
    if (kind === 'head') return { head: { bodies, heads, faces: [] } };
    return kind === 'face' ? { boxes: [] } : { points: [] };
  };
  tracker.setInspect(true);
  const crop = { x: .2, y: .25, w: .5, h: .5 };
  await sample(0, crop);

  assert.equal(tracker.togglePinAt(.28, .30, crop), true);
  assert.equal(stats.at(-1).pinnedHeadId, 1);
  assert.equal(stats.at(-1).pinnedDirection, 'Quay mặt sang trái');
  assert.equal(stats.at(-1).derotatedFaces, 1);
  assert.deepEqual(labels.filter(({ text }) => text.startsWith('★')).map(({ text, alpha }) =>
    [text.split(' ').slice(0, 3).join(' '), alpha]), [['★ #1 Đầu', 1], ['★ #1 Thân', 1]]);
  assert.deepEqual(labels.filter(({ text }) => text.startsWith('#2')).map(({ alpha }) => alpha), [.35, .35]);
  assert.equal(strokes.filter(({ alpha, width }) => alpha === 1 && width === 2.5).length, 2);
  assert.deepEqual(labels.find(({ text }) => text === 'Mặt xoay 94%'), { text: 'Mặt xoay 94%', color: '#34d399', alpha: 1 });
  const { rect } = strokes.find(({ color }) => color === '#34d399');
  assert.ok(Math.abs(rect[1] - (.31 * 320 - 70)) < 1e-9, 'rescued face box is unletterboxed');

  assert.equal(tracker.togglePinAt(.49, .30, crop), true);
  assert.equal(stats.at(-1).pinnedHeadId, 2);
  assert.equal(stats.at(-1).pinnedDirection, '');
  assert.equal(tracker.togglePinAt(.49, .30, crop), true);
  assert.equal(stats.at(-1).pinnedHeadId, null);
  assert.equal(tracker.togglePinAt(.9, .9, crop), false);
  assert.equal(tracker.togglePinAt(.28, .3, crop), true);
  assert.equal(tracker.togglePinAt(.9, .9, crop), true);
  assert.equal(stats.at(-1).pinnedHeadId, null);

  tracker.togglePinAt(.28, .3, crop);
  heads = [second];
  await sample(.4, crop);
  assert.equal(stats.at(-1).pinnedDirection, '');
  assert.equal(stats.at(-1).derotatedFaces, 0);
  await sample(1.3, crop);
  assert.equal(stats.at(-1).pinnedHeadId, 1);
  assert.deepEqual(stats.at(-1).heads.map(({ id }) => id), [2]);
  assert.equal(labels.find(({ text }) => text.startsWith('#2 Đầu')).alpha, 1);
  heads = [first, second];
  await sample(7.9, crop);
  assert.equal(stats.at(-1).pinnedDirection, 'Quay mặt sang trái');
  assert.ok(labels.some(({ text }) => text.startsWith('★ #1 Đầu')));
  tracker.setInspect(false);
  assert.equal(tracker.pinnedHeadId, null);
});

test('inspection draws non-overlapping pills, shares linked colors and softens coasting tracks', async t => {
  const { tracker, sample, pills, labels } = poseFixture(t);
  const stats = [];
  const head = box => ({ box, yaw: 0, pitch: 0, roll: 0, kappa: [1, 1, 1] });
  const body = [.1, .25, .27, .65, .34];
  let detections = { bodies: [body], faces: [], heads: [
    head([.13, .29, .20, .37, .42]), head([.3, .29, .37, .37, .8]),
    head([.75, .45, .82, .53, .35]),
  ] };
  tracker.useHeadPose = true;
  tracker.onTelemetry = value => stats.push(value);
  tracker.scorer.request = kind => {
    if (kind === 'head') return { head: detections };
    return kind === 'face' ? { boxes: [] } : { points: [] };
  };
  tracker.setInspect(true);
  const crop = { x: .2, y: .25, w: .5, h: .5 };
  await sample(0, crop);
  assert.deepEqual(stats.at(-1).heads.map(({ id }) => id), [1]);
  await sample(.34, crop);
  assert.deepEqual(stats.at(-1).heads.map(({ id }) => id), [1, 2]);
  assert.equal(pills.length, 3);
  for (const [i, a] of pills.entries()) {
    assert.ok(a.x + 128 >= 0 && a.x + a.w + 128 <= 640 && a.y + 90 >= 0 && a.y + a.h + 90 <= 360);
    for (const b of pills.slice(i + 1)) {
      assert.ok(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y);
    }
  }
  assert.equal(labels.find(label => label.text.startsWith('#2 Thân')).color,
    labels.find(label => label.text.startsWith('#2 Đầu')).color);

  detections = { bodies: [], faces: [], heads: [] };
  await sample(.68, crop);
  assert.equal(labels.length, 3);
  assert.ok(labels.every(({ alpha }) => alpha === .65));
  await sample(1.7, crop);
  assert.deepEqual(stats.at(-1).heads, []);
  assert.equal(tracker.overlay.hidden, true);
});

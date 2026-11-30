import assert from 'node:assert/strict';
import test from 'node:test';
import { EventJournal, summarizeEvents } from '../web/events.mjs';
import { CryEpisodes, CrySourceAttribution, LiveMonitor, MotionDetector, SustainedCry } from '../web/monitor.mjs';
import { FaceVisibility, visibleFaces, visibleJoints } from '../web/pose.mjs';

test('face boxes match the video in either orientation and skip padding-only detections', () => {
  const box = [[.25, .25, .75, .75, .97]];
  assert.deepEqual(visibleFaces(box, 800, 400), [[.25, 0, .75, 1]]);
  assert.deepEqual(visibleFaces(box, 400, 800), [[0, .25, 1, .75]]);
  assert.deepEqual(visibleFaces([[0, 0, 1, .20, .99]], 800, 400), []);
});

test('transport alone remains connecting and stale frames generate one outage', () => {
  const monitor = new LiveMonitor();
  monitor.replace('one');
  assert.equal(monitor.read(0).state, 'connecting');
  assert.equal(monitor.frame('one', 100), true);
  assert.equal(monitor.read(3099).state, 'live');
  assert.deepEqual(monitor.read(3100), { state: 'unavailable', lost: true, restored: false });
  assert.equal(monitor.read(3200).lost, false);
  monitor.replace('two');
  assert.equal(monitor.frame('one', 3300), false);
  assert.equal(monitor.read(3301).state, 'reconnecting');
  monitor.frame('two', 3400);
  assert.deepEqual(monitor.read(3400), { state: 'live', lost: false, restored: true });
  assert.equal(monitor.read(3401).restored, false);
});

test('a new source session must present a frame even if it replaces a healthy source', () => {
  const monitor = new LiveMonitor();
  assert.equal(monitor.read(0, { waiting: true }).state, 'waiting');
  monitor.replace('a');
  monitor.frame('a', 100);
  monitor.replace('b');
  assert.equal(monitor.read(201).state, 'reconnecting');
  assert.equal(monitor.read(202).lost, false);
  assert.equal(monitor.frame('a', 203), false);
  assert.equal(monitor.read(204).state, 'reconnecting');
});

test('recovery from an explicit interruption requires another frame in the same session', () => {
  const monitor = new LiveMonitor();
  monitor.replace('one');
  monitor.frame('one', 10);
  assert.equal(monitor.read(15).state, 'live');
  assert.equal(monitor.read(20, { interrupted: true }).lost, true);
  assert.equal(monitor.read(25).state, 'reconnecting');
  monitor.frame('one', 30);
  assert.equal(monitor.read(30).restored, true);
});

test('dark frames cannot establish motion and multiple samples emit one event', () => {
  const motion = new MotionDetector();
  const one = Uint8Array.of(20, 120, 20, 120);
  const two = Uint8Array.of(120, 20, 120, 20);
  assert.deepEqual(motion.sample(Uint8Array.of(2, 1, 1, 2)), { clear: false, began: false });
  assert.deepEqual(motion.sample(one), { clear: true, began: false });
  assert.equal(motion.sample(two).began, false);
  assert.equal(motion.sample(one).began, true);
  assert.equal(motion.sample(two).began, false);
});

test('motion ignores uniform brightness shifts and still detects local changes', () => {
  const motion = new MotionDetector();
  const original = Uint8Array.from({ length: 48 * 27 }, (_, i) => i % 2 ? 60 : 120);
  const brighter = original.map(value => value + 35);
  const moved = original.map((value, i) => i < original.length / 4 ? 180 - value : value);
  assert.deepEqual([original, brighter, original, moved, original].map(frame => motion.sample(frame)), [
    { clear: true, began: false }, { clear: true, began: false }, { clear: true, began: false },
    { clear: true, began: false }, { clear: true, began: true },
  ]);
});

test('motion starts after two changes inside one tile below the whole-frame threshold', () => {
  const motion = new MotionDetector();
  const original = Uint8Array.from({ length: 48 * 27 }, (_, i) => i % 2 ? 60 : 120);
  const moved = original.slice();
  for (let y = 18; y < 23; y += 1) moved.fill(190, y * 48 + 36, y * 48 + 44);

  assert.deepEqual(motion.sample(original), { clear: true, began: false });
  assert.deepEqual(motion.sample(moved), { clear: true, began: false });
  assert.deepEqual(motion.sample(original), { clear: true, began: true });
  assert.equal(motion.ratio, 40 / (48 * 27));
});

test('motion tiles ignore a uniform 35-luma jump and its reversal', () => {
  const motion = new MotionDetector();
  const original = Uint8Array.from({ length: 48 * 27 }, (_, i) => i % 2 ? 60 : 120);
  const brighter = original.map(value => value + 35);

  for (const frame of [original, brighter, original]) {
    assert.deepEqual(motion.sample(frame), { clear: true, began: false });
    assert.equal(motion.ratio, 0);
  }
});

test('motion tiles ignore sparse pixel noise across the frame', () => {
  const motion = new MotionDetector();
  const original = Uint8Array.from({ length: 48 * 27 }, (_, i) => i % 2 ? 60 : 120);
  // This fixed pattern changes four to six pixels in each 108-pixel tile.
  const noisy = original.map((value, i) => (i * 97) % 1297 < 64 ? 180 - value : value);

  for (const frame of [original, noisy, original]) {
    assert.deepEqual(motion.sample(frame), { clear: true, began: false });
  }
});

test('cry score fixture rearms only after consecutive quiet intervals', () => {
  const gate = new CryEpisodes();
  const fixture = [0.09, 0.10, 0.4, ...Array(8).fill(0.04), 0.2];
  assert.deepEqual(fixture.map(score => gate.sample(score)),
    [false, true, false, ...Array(8).fill(false), true]);
  gate.sample(NaN);
  assert.equal(gate.sample(0.9), true);
});

test('journal persists feedback, enforces time retention and can be erased', () => {
  let raw;
  let now = Date.UTC(2026, 10, 18);
  const storage = { getItem: () => raw, setItem: (_, value) => { raw = value; } };
  let journal = new EventJournal(storage, () => now);
  const row = journal.add('lost', { position: 2.5 });
  journal.mark(row.id, 'incorrect');
  journal = new EventJournal(storage, () => now);
  assert.equal(journal.rows[0].feedback, 'incorrect');
  now += 8 * 86_400_000;
  journal = new EventJournal(storage, () => now);
  assert.equal(journal.rows.length, 0);
  journal.add('motion');
  journal.clear();
  assert.deepEqual(JSON.parse(raw), []);
});

test('only observed events survive migration from the old journal', () => {
  const base = { at: Date.now(), kind: 'motion' };
  let raw = JSON.stringify([{ ...base, id: 'old-demo', fixture: true }, { ...base, id: 'camera', fixture: false }]);
  const storage = { getItem: () => raw, setItem: (_, value) => { raw = value; } };
  const journal = new EventJournal(storage);
  journal.add('motion', { position: 2.5 });
  const restored = new EventJournal(storage);
  assert.equal(restored.rows[0].position, 2.5);
  assert.deepEqual(restored.rows.slice(1).map(row => row.id), ['camera']);
});

test('journal retains cries and picture loss ahead of older motion and dim events', () => {
  let raw;
  let now = Date.UTC(2026, 10, 18);
  const storage = { getItem: () => raw, setItem: (_, value) => { raw = value; } };
  const journal = new EventJournal(storage, () => now++);
  const cry = journal.add('crySustained');
  const lost = journal.add('lost');
  journal.add('dim');
  const motions = Array.from({ length: 520 }, () => journal.add('motion'));
  const restored = new EventJournal(storage, () => now);
  assert.equal(restored.rows.length, 500);
  assert.deepEqual(restored.rows.slice(-2), [lost, cry]);
  assert.ok(restored.rows.slice(0, 498).every((row, i) => row.id === motions.at(-1 - i).id));
});

test('journal summary counts both cry kinds and only the start of each outage or loss of face', () => {
  const rows = ['cry', 'crySustained', 'motion', 'motion', 'motion', 'lost', 'lost', 'restored',
    'dim', 'faceLost', 'faceRecovered', 'clip', 'side'].map(kind => ({ kind }));
  assert.deepEqual(summarizeEvents(rows), { total: 13, cries: 2, motions: 3, outages: 2, faceEvents: 1 });
  assert.deepEqual(summarizeEvents([]), { total: 0, cries: 0, motions: 0, outages: 0, faceEvents: 0 });
});

test('letterboxed keypoints map to video coordinates and weak torso evidence clears the overlay', () => {
  const points = Array.from({ length: 17 }, () => [.375, .5, .8]);
  assert.deepEqual(visibleJoints(points, 640, 320)[0], [.5, .25]);
  for (const index of [5, 6, 11]) points[index][2] = .1;
  assert.deepEqual(visibleJoints(points, 640, 320), []);
});

test('landmark loss needs a visible face first and a continuous torso through the loss', () => {
  const visible = Array.from({ length: 17 }, () => [.5, .4]);
  const missing = visible.map((p, i) => i < 5 ? null : p);
  const tracker = new FaceVisibility();
  const sample = (frames, start, n) => Array.from({length:n}, (_, i) => tracker.sample(frames, start + i * .25));
  assert.ok(!sample(missing, 0, 12).some(Boolean));
  sample(visible, 3, 6);
  assert.equal(sample(missing, 4.5, 12).filter(Boolean).length, 1);
  assert.ok(!sample(missing, 7.5, 12).some(Boolean));
  sample(visible, 11, 6);
  tracker.sample([], 12.5);
  assert.ok(!sample(missing, 13, 12).some(Boolean));
  sample(visible, 16, 6);
  assert.ok(!sample(missing, 20, 12).some(Boolean));
});

test('face landmarks returning must persist on the same uninterrupted torso', () => {
  const points = Array.from({length:17}, () => [.5,.4]);
  const missing = points.map((p,i) => i < 5 ? null : p);
  const tracker = new FaceVisibility();
  const series = (start, n, frame) => Array.from({length:n}, (_,i) => {
    tracker.sample(frame, start+i*.25);
    return tracker.recovered;
  });
  series(0,5,points);
  series(1.25,10,missing);
  assert.deepEqual(series(3.75,6,points), [false,false,false,false,true,false]);
  series(5.25,10,missing);
  assert.ok(!series(10,7,points).some(Boolean));
});

test('sustained cries accept two of three windows, never bridging analysis gaps', () => {
  const gate = new SustainedCry();
  assert.deepEqual([.24, .05, .24, .9].map(x => gate.sample(x)), [false, false, true, false]);
  for (let i = 0; i < 8; i++) gate.sample(.01);
  assert.equal(gate.sample(.8), false);
  assert.equal(gate.sample(NaN), false);
  assert.equal(gate.sample(.8), false);
  assert.equal(gate.sample(.8), true);
});

test('one busy inference window does not alert twice on the same continuous cry', () => {
  const gate = new SustainedCry();
  const scores = [.8, .8, NaN, .8, .8, .8];
  assert.deepEqual(scores.map((s, i) => gate.sample(s, i * 480)),
    [false, true, false, false, false, false]);
  assert.equal(gate.sample(.8, 7000), false);
  assert.equal(gate.sample(.8, 7480), true);
});

test('sustained cries support calibrated SSLAM INT8 thresholds (0.10 enter / 0.05 exit)', () => {
  const sslam = new SustainedCry({ enter: 0.10, exit: 0.05 });
  assert.equal(sslam.sample(0.09, 0), false);
  assert.equal(sslam.sample(0.11, 480), false);
  assert.equal(sslam.sample(0.12, 960), true);
  assert.equal(sslam.sample(0.20, 1440), false);
  for (let i = 0; i < 8; i++) assert.equal(sslam.sample(0.02, 1920 + i * 480), false);
  assert.equal(sslam.sample(0.11, 6000), false);
  assert.equal(sslam.sample(0.15, 6480), true);
});

test('cry source attribution separates in-frame subject, multiple faces and unknown source without bridging gaps', () => {
  const attr = new CrySourceAttribution();
  assert.equal(attr.attribute(1000), 'unknown');
  // Single tracked subject with clear picture and visible face/motion -> inFrame.
  attr.observe({ now: 1000, clear: true, faces: 1, torso: [0.5, 0.5], faceVisible: true, motionRatio: 0.04 });
  attr.observe({ now: 1250, clear: true, faces: 1, torso: [0.51, 0.5], faceVisible: true, motionRatio: 0.05 });
  assert.equal(attr.attribute(1500), 'inFrame');
  // Stale visual (>1.5s) falls back to unknown.
  assert.equal(attr.attribute(3000), 'unknown');
  // Multiple faces in recent window -> multiFace.
  attr.reset();
  attr.observe({ now: 4000, clear: true, faces: 1, torso: [0.5, 0.5], faceVisible: true, motionRatio: 0.05 });
  attr.observe({ now: 4250, clear: true, faces: 2, torso: [0.5, 0.5], faceVisible: false, motionRatio: 0.05 });
  assert.equal(attr.attribute(4400), 'multiFace');
  // Dark frame or tracking gap clears prior evidence.
  attr.observe({ now: 4500, clear: false, faces: 0, torso: null, faceVisible: false, motionRatio: 0 });
  assert.equal(attr.attribute(4600), 'unknown');
  // Sudden torso jump (>15%) clears prior evidence so different subjects are not merged.
  attr.observe({ now: 5000, clear: true, faces: 0, torso: [0.2, 0.5], faceVisible: false, motionRatio: 0.04 });
  attr.observe({ now: 5250, clear: true, faces: 0, torso: [0.8, 0.5], faceVisible: false, motionRatio: 0.04 });
  assert.equal(attr.attribute(5300), 'unknown');
});

test('journal retains valid cry source attribution and ignores invalid source values', () => {
  let raw;
  const storage = { getItem: () => raw, setItem: (_, value) => { raw = value; } };
  const journal = new EventJournal(storage);
  journal.add('crySustained', { position: 3.2, score: 0.85, source: 'inFrame' });
  journal.add('crySustained', { position: 9.0, score: 0.61, source: 'bogus' });
  const restored = new EventJournal(storage);
  assert.equal(restored.rows[1].source, 'inFrame');
  assert.equal(restored.rows[0].source, undefined);
});

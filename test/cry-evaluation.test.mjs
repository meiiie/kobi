import assert from 'node:assert/strict';
import test from 'node:test';
import { evaluateCry } from '../tools/evaluate-cry.mjs';

const windows = values => values.map((score, index) => ({ start_s: index * 0.975, score }));

test('overlapping windows emit at the end of the first qualifying window', () => {
  const scores = [0, 0.1, 0.2].map((score,i) => ({score, start_s: i * .4875}));
  const result = evaluateCry(scores, {duration_s: 2.1, events: [{start_s: 1, end_s: 1.8}]});
  assert.equal(result.detections, 1);
  assert.equal(result.matched[0].detected_at_s, 1.463);
  assert.equal(result.unscored_tail_seconds, .15);
});

test('event scoring counts a true detection, a missed episode and a false alarm separately', () => {
  const scores = windows([.9, .8, .9, .9, .1, .1, .1, .1, .8, .8, .9, .9]);
  const result = evaluateCry(scores, {
    duration_s: 12,
    events: [{ start_s: 1, end_s: 3 }, { start_s: 5, end_s: 6 }],
  });
  assert.deepEqual(result.matched, [{ reference_start_s: 1, detected_at_s: 1.95, delay_s: 0.95 }]);
  assert.equal(result.missed_episodes, 1);
  assert.equal(result.false_alarms, 1);
  assert.equal(result.precision, .5);
  assert.equal(result.recall, .5);
});

test('labels wholly outside the final full window are reported as unscored', () => {
  const result = evaluateCry(windows([.1, .1]), { duration_s: 2.2, events: [{ start_s: 2, end_s: 2.1 }] });
  assert.equal(result.episodes_in_unscored_tail, 1);
  assert.equal(result.recall, null);
});

test('gap, truncated analysis or overlapping annotations fail rather than distort metrics', () => {
  assert.throws(() => evaluateCry([{ start_s: .1, score: .8 }], { duration_s: 1, events: [] }), /window/);
  assert.throws(() => evaluateCry(windows([.1, .2]), { duration_s: 10, events: [] }), /cover/);
  assert.throws(() => evaluateCry(windows([.1, .2]), {
    duration_s: 2, events: [{ start_s: .5, end_s: 1.2 }, { start_s: 1, end_s: 1.5 }],
  }), /non-overlapping/);
});

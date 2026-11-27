import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { CryEpisodes } from '../web/monitor.mjs';

const windowSeconds = 15600 / 16000;
const timeEpsilon = 1e-5;
const round = value => Math.round(value * 1000) / 1000;

export function evaluateCry(scores, labels) {
  if (!Array.isArray(scores) || !scores.length || !labels || !Array.isArray(labels.events)
    || !Number.isFinite(labels.duration_s) || labels.duration_s <= 0) {
    throw new Error('Expected nonempty score windows and an annotation duration with events.');
  }
  const legacy = scores.length > 1 && Math.abs(scores[1]?.start_s - windowSeconds) < timeEpsilon;
  const hop = legacy ? windowSeconds : windowSeconds / 2;
  const coverage = windowSeconds + (scores.length - 1) * hop;
  if (coverage > labels.duration_s + timeEpsilon || labels.duration_s - coverage >= hop + timeEpsilon) {
    throw new Error('The analyzed windows do not cover the annotated recording.');
  }

  const detector = new CryEpisodes(legacy ? { enter: 0.35, exit: 0.20, attack: 2, release: 4 } : {});
  const detections = [];
  for (const [index, row] of scores.entries()) {
    const start = index * hop;
    if (!row || !Number.isFinite(row.start_s) || Math.abs(row.start_s - start) > timeEpsilon
      || !Number.isFinite(row.score) || row.score < 0 || row.score > 1) {
      throw new Error(`Invalid or missing score window at index ${index}.`);
    }
    if (detector.sample(row.score)) detections.push(start + windowSeconds);
  }

  const reference = [];
  let previousEnd = 0;
  for (const event of labels.events) {
    const start = event?.start_s;
    const end = event?.end_s;
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < previousEnd || end <= start
      || end > labels.duration_s + timeEpsilon) {
      throw new Error('Annotation intervals must be valid, sorted and non-overlapping.');
    }
    if (start < coverage - timeEpsilon) reference.push({ start, end: Math.min(end, coverage) });
    previousEnd = end;
  }

  let next = 0;
  const matched = [];
  const falseAlarms = [];
  for (const time of detections) {
    while (next < reference.length && reference[next].end < time - timeEpsilon) next += 1;
    const event = reference[next];
    if (!event || event.start > time + timeEpsilon) {
      falseAlarms.push(round(time));
      continue;
    }
    matched.push({ reference_start_s: event.start, detected_at_s: round(time), delay_s: round(Math.max(0, time - event.start)) });
    next += 1;
  }

  return {
    analyzed_seconds: round(coverage),
    unscored_tail_seconds: round(Math.max(0, labels.duration_s - coverage)),
    reference_episodes: reference.length,
    episodes_in_unscored_tail: labels.events.length - reference.length,
    detections: detections.length,
    missed_episodes: reference.length - matched.length,
    false_alarms: falseAlarms.length,
    false_alarms_per_hour: round(falseAlarms.length * 3600 / coverage),
    precision: detections.length ? round(matched.length / detections.length) : null,
    recall: reference.length ? round(matched.length / reference.length) : null,
    matched,
    false_alarm_times_s: falseAlarms,
  };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const [scores, truth] = process.argv.slice(2);
  try {
    if (!scores || !truth) throw new Error('Usage: node tools/evaluate-cry.mjs scores.json annotations.json');
    const load = path => JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''));
    console.log(JSON.stringify(evaluateCry(load(scores), load(truth)), null, 2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}

import assert from 'node:assert/strict';
import test from 'node:test';
import { rebaseClipFragments } from '../lib/mp4-clip.mjs';

function box(type, ...contents) {
  const header = Buffer.alloc(8);
  header.writeUInt32BE(8 + contents.reduce((size, part) => size + part.length, 0));
  header.write(type, 4);
  return Buffer.concat([header, ...contents]);
}

function track(id, version, time) {
  const tfhd = Buffer.alloc(8);
  tfhd.writeUInt32BE(id, 4);
  const tfdt = Buffer.alloc(version ? 12 : 8);
  tfdt[0] = version;
  if (version) tfdt.writeBigUInt64BE(time, 4);
  else tfdt.writeUInt32BE(Number(time), 4);
  return box('traf', box('tfhd', tfhd), box('tfdt', tfdt));
}

const init = Buffer.concat([box('ftyp', Buffer.from('isom')), box('moov')]);
const fragment = (...tracks) => Buffer.concat([box('moof', ...tracks), box('mdat', Buffer.from('samples'))]);

test('rebases unsigned version 0 decode times past the signed 32-bit boundary', () => {
  const fragments = [fragment(track(1, 0, 2_592_000_000n)), fragment(track(1, 0, 2_592_009_000n))];
  const expected = Buffer.concat([init, fragment(track(1, 0, 0n)), fragment(track(1, 0, 9_000n))]);
  assert.deepEqual(rebaseClipFragments(init, fragments), expected);
});

test('rebases each track independently even above 64-bit JS number precision, without mutating inputs', () => {
  const first = fragment(track(1, 1, 9_007_199_254_740_993n), track(2, 1, 5_184_000_000n));
  const second = fragment(track(1, 1, 9_007_199_254_749_994n), track(2, 1, 5_184_004_800n));
  const originals = [init, first, second].map(bytes => Buffer.from(bytes));
  const expected = Buffer.concat([init, fragment(track(1, 1, 0n), track(2, 1, 0n)),
    fragment(track(1, 1, 9_001n), track(2, 1, 4_800n))]);
  assert.deepEqual(rebaseClipFragments(init, [first, second]), expected);
  assert.deepEqual([init, first, second], originals);
});

test('clamps a decode time earlier than the first fragment and handles a track arriving later', () => {
  const fragments = [
    fragment(track(1, 1, 6_000_000_000n)),
    fragment(track(1, 1, 5_999_999_999n), track(2, 0, 300_000n)),
    fragment(track(1, 1, 6_000_000_003n), track(2, 0, 300_002n)),
  ];
  assert.deepEqual(rebaseClipFragments(init, fragments), Buffer.concat([
    init, fragment(track(1, 1, 0n)), fragment(track(1, 1, 0n), track(2, 0, 0n)),
    fragment(track(1, 1, 3n), track(2, 0, 2n)),
  ]));
});

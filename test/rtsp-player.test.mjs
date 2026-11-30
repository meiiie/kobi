import assert from 'node:assert/strict';
import test from 'node:test';
import { Mp4BoxFramer, RtspMsePlayer, computeLiveEdgeAction } from '../web/rtsp-player.mjs';

function box(type, payload = '') {
  const bytes = Buffer.alloc(8 + payload.length);
  bytes.writeUInt32BE(bytes.length);
  bytes.write(type + payload, 4);
  return bytes;
}

test('MP4 framer assembles init and fragments across split headers and payloads', () => {
  const init = Buffer.concat([box('ftyp', 'isom'), box('moov', 'tracks')]);
  const fragment = Buffer.concat([box('moof', 'timing'), box('mdat', 'samples')]);
  const framer = new Mp4BoxFramer();
  const wire = Buffer.concat([init, fragment]);
  const segments = [...wire].flatMap(byte => [...framer.push(Uint8Array.of(byte))]);
  assert.deepEqual(segments.map(bytes => Buffer.from(bytes)), [init, fragment]);
});

test('MP4 framer emits multiple segments from a single chunk and skips unrelated boxes', () => {
  const init = Buffer.concat([box('ftyp'), box('moov')]);
  const first = Buffer.concat([box('moof', '1'), box('mdat', 'a')]);
  const second = Buffer.concat([box('moof', '2'), box('mdat', 'b')]);
  const wire = Buffer.concat([init, box('free'), first, second]);
  assert.deepEqual([...new Mp4BoxFramer().push(wire)].map(bytes => Buffer.from(bytes)), [init, first, second]);
});

test('live edge skips gaps and only seeks to the tail above 2.4 seconds of lag', () => {
  assert.deepEqual(computeLiveEdgeAction({ currentTime: 2, bufferedStart: 4, bufferedEnd: 5, currentRate: 1.10 }),
    { seekTo: 4.05, playbackRate: 1 });
  assert.deepEqual(computeLiveEdgeAction({ currentTime: 2, bufferedStart: 4, bufferedEnd: 4.08 }),
    { seekTo: 4.04, playbackRate: 1 });
  assert.deepEqual(computeLiveEdgeAction({ currentTime: 10, bufferedStart: 1, bufferedEnd: 12.4, lag: 2.4 }),
    { seekTo: null, playbackRate: 1.10 });
  assert.deepEqual(computeLiveEdgeAction({ currentTime: 10, bufferedStart: 1, bufferedEnd: 12.5, currentRate: 1.10 }),
    { seekTo: 12.15, playbackRate: 1 });
});

test('live edge holds each playback rate until lag crosses its exit threshold', () => {
  let currentRate = 1;
  for (const [lag, playbackRate] of [
    [0.35, 1], [0.48, 1], [0.7, 1], [0.8, 1], [0.35, 1], [0.85, 1],
    [0.86, 1.05], [0.8, 1.05], [0.46, 1.05], [0.44, 1],
    [0.88, 1.05], [1.45, 1.05], [1.46, 1.10], [1.2, 1.10], [0.96, 1.10],
    [0.95, 1.05], [0.7, 1.05], [0.45, 1],
  ]) {
    const action = computeLiveEdgeAction({ currentTime: 10, bufferedStart: 1, bufferedEnd: 10 + lag, lag, currentRate });
    assert.deepEqual(action, { seekTo: null, playbackRate }, `lag ${lag}, current rate ${currentRate}`);
    currentRate = action.playbackRate;
  }
});

test('MSE evicts old media, retries a quota-limited fragment, and aborts on stop', { timeout: 2_000 }, async t => {
  const init = Buffer.concat([box('ftyp'), box('moov')]);
  const first = Buffer.concat([box('moof'), box('mdat', 'first')]);
  const second = Buffer.concat([box('moof'), box('mdat', 'second')]);
  const { promise: appended, resolve: end } = Promise.withResolvers();
  const operations = [];
  const sb = new EventTarget();
  let start = 0;
  let quotaOnce = true;
  const updateEnd = () => queueMicrotask(() => sb.dispatchEvent(new Event('updateend')));
  sb.buffered = { length: 0, start: () => start };
  sb.appendBuffer = bytes => {
    const segment = Buffer.from(bytes);
    if (segment.equals(second) && quotaOnce) {
      quotaOnce = false;
      throw new DOMException('Full', 'QuotaExceededError');
    }
    operations.push(segment);
    if (segment.equals(first)) sb.buffered.length = 1;
    updateEnd();
    if (segment.equals(second)) end();
  };
  sb.remove = (from, to) => {
    operations.push([from, to]);
    start = to;
    updateEnd();
  };
  const source = new EventTarget();
  source.addSourceBuffer = () => sb;
  function MediaSource() { return source; }
  MediaSource.isTypeSupported = () => true;
  t.mock.method(globalThis, 'fetch', async (_, { signal }) => ({
    ok: true,
    body: new ReadableStream({
      start(controller) {
        controller.enqueue(Buffer.concat([init, first, second]));
        signal.addEventListener('abort', () => controller.error(signal.reason), { once: true });
      },
    }),
  }));
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { MediaSource } });
  t.after(() => { delete globalThis.window; });
  t.mock.method(URL, 'createObjectURL', () => 'blob:sample');
  const revoke = t.mock.method(URL, 'revokeObjectURL', () => {});
  const video = {
    currentTime: 14, buffered: { length: 0 }, playbackRate: 1.08,
    pause() {}, load() {}, removeAttribute(name) { delete this[name]; },
  };
  const player = new RtspMsePlayer(video, '/sample', 'video/mp4; codecs="avc1.42e01e"');
  const running = player.start();
  source.dispatchEvent(new Event('sourceopen'));
  try {
    await Promise.race([appended, running]);
    assert.deepEqual(operations, [init, first, [0, 6], [6, 13.5], second]);
  } finally {
    player.stop();
  }
  await assert.rejects(running, { name: 'AbortError' });
  assert.equal(revoke.mock.calls[0].arguments[0], 'blob:sample');
  assert.equal(video.playbackRate, 1);
  assert.equal(video.src, undefined);
});

test('MSE rejects unsupported HEVC profiles and source buffer failures', async t => {
  for (const stage of ['unsupported', 'add', 'append']) {
    await t.test(stage, { timeout: 2_000 }, async t => {
      const mime = 'video/mp4; codecs="hvc1.2.4.L120.90, mp4a.40.2"';
      const failure = new DOMException('Unsupported profile', 'NotSupportedError');
      const sb = new EventTarget();
      sb.appendBuffer = () => queueMicrotask(() => sb.dispatchEvent(new Event('error')));
      const source = new EventTarget();
      source.addSourceBuffer = actualMime => {
        assert.equal(actualMime, mime);
        if (stage === 'add') throw failure;
        return sb;
      };
      function MediaSource() { return source; }
      MediaSource.isTypeSupported = actualMime => actualMime === mime && stage !== 'unsupported';
      Object.defineProperty(globalThis, 'window', { configurable: true, value: { MediaSource } });
      t.after(() => { delete globalThis.window; });
      t.mock.method(URL, 'createObjectURL', () => 'blob:sample');
      t.mock.method(URL, 'revokeObjectURL', () => {});
      const fetchStream = t.mock.method(globalThis, 'fetch', async () => ({
        ok: true,
        body: new ReadableStream({
          start(controller) { controller.enqueue(Buffer.concat([box('ftyp'), box('moov')])); },
        }),
      }));
      const video = { pause() {}, load() {}, removeAttribute(name) { delete this[name]; } };
      const player = new RtspMsePlayer(video, '/sample', mime);
      t.after(() => player.stop());
      const running = player.start();
      source.dispatchEvent(new Event('sourceopen'));
      await assert.rejects(running, stage === 'append'
        ? { message: 'RTSP media operation failed' } : { name: 'NotSupportedError' });
      assert.equal(fetchStream.mock.callCount(), stage === 'append' ? 1 : 0);
      if (stage === 'append') assert.equal(fetchStream.mock.calls[0].arguments[1].signal.aborted, true);
    });
  }
});

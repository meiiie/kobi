import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import test from 'node:test';
import { CryAudio } from '../web/cry-audio.mjs';

const source = readFileSync(new URL('../web/pcm-worklet.mjs', import.meta.url), 'utf8');

test('live audio keeps exact overlap for both models and discards samples before a gap', () => {
  for (const [beats, size, hop] of [[false, 15600, 7800], [true, 32000, 7680]]) {
    let Processor;
    runInNewContext(source, {AudioWorkletProcessor: class {}, registerProcessor: (_, C) => { Processor = C; }});
    const worker = new Processor({processorOptions: {beats}});
    const samples = Float32Array.from({length:size+2*hop}, (_,i) => ((i % 257) - 128) / 512);
    const windows = [];
    worker.port = {postMessage: data => windows.push(data === null ? null : new Int16Array(data))};
    for (let i=0; i<samples.length; i+=128) worker.process([[samples.subarray(i,i+128)]]);
    assert.equal(windows.length, 3);
    for (let n=0; n<3; n++) {
      const expected = Int16Array.from(samples.subarray(n*hop,n*hop+size), x => Math.round(x * (x<0 ? 32768 : 32767)));
      assert.deepEqual(windows[n], expected);
    }
    worker.process([[]]);
    assert.equal(windows.at(-1), null);
    worker.process([[new Float32Array(size-1)]]);
    assert.equal(windows.length, 4);
  }
});

test('CryAudio falls back to ScriptProcessorNode when AudioWorklet.addModule fails', async () => {
  const prevAudioContext = globalThis.AudioContext;
  const prevMediaStream = globalThis.MediaStream;
  const processors = [];
  const scored = [];
  const confirmed = [];
  globalThis.MediaStream = class { constructor(tracks) { this.tracks = tracks; } };
  globalThis.AudioContext = class {
    constructor() {
      this.sampleRate = 16_000;
      this.destination = {};
      this.audioWorklet = { addModule: () => Promise.reject(new Error('worklet unavailable')) };
    }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createGain() { return { gain: { value: 1 }, connect() {} }; }
    createScriptProcessor() {
      const node = { onaudioprocess: null, connect() {}, disconnect() {} };
      processors.push(node);
      return node;
    }
    resume() { return Promise.resolve(); }
    close() { return Promise.resolve(); }
  };
  try {
    const peer = {
      score: async (buf) => { scored.push(buf.byteLength); return 0.25; },
      confirm: async (buf) => { confirmed.push(buf.byteLength); return 0.75; },
    };
    const cry = new CryAudio(peer, {}, { score() {}, confirm() {}, error(e) { throw e; }, confirmError(e) { throw e; } });
    await cry.start();
    assert.equal(processors.length, 2);
    const chunk = new Float32Array(4096);
    for (let i = 0; i < 8; i++) {
      for (const p of processors) p.onaudioprocess({ inputBuffer: { getChannelData: () => chunk } });
      await new Promise((r) => setImmediate(r));
    }
    assert.ok(scored.length >= 1 && scored[0] === 15600 * 2);
    assert.ok(confirmed.length >= 1 && confirmed[0] === 32000 * 2);
    cry.close();
    assert.equal(processors[0].onaudioprocess, null);
    assert.equal(processors[1].onaudioprocess, null);
  } finally {
    globalThis.AudioContext = prevAudioContext;
    globalThis.MediaStream = prevMediaStream;
  }
});

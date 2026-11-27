import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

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

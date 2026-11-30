import assert from 'node:assert/strict';
import test from 'node:test';
import { VideoPose } from '../web/pose.mjs';

async function appFixture(t, storage = new Map()) {
  const elements = new Map();
  function element(id) {
    if (elements.has(id)) return elements.get(id);
    const handlers = new Map();
    const node = {
      value: '', hidden: true, dataset: {}, style: {},
      classList: { toggle() {}, remove() {} },
      addEventListener: (type, handler) => handlers.set(type, handler),
      fire: (type, event) => handlers.get(type)({ type, preventDefault() {}, ...event }),
      querySelector: selector => selector === 'b' ? {} : null,
      setAttribute() {}, removeAttribute() {}, add() {}, append() {}, replaceChildren() {},
    };
    elements.set(id, node);
    return node;
  }
  const video = element('video');
  let frameCallback;
  Object.assign(video, {
    videoWidth: 2304, videoHeight: 1296,
    requestVideoFrameCallback: callback => { frameCallback = callback; return 1; },
    cancelVideoFrameCallback: () => { frameCallback = null; },
    async play() {}, pause() {}, load() {},
  });
  const viewport = element('viewport');
  viewport.getBoundingClientRect = () => ({ left: 0, top: 0, width: 640, height: 360 });
  viewport.setPointerCapture = () => {};
  let now;
  const pictureSamples = [];
  const poseSamples = [];
  const rgba = new Uint8ClampedArray(48 * 27 * 4).fill(160);
  rgba.fill(80, 0, 4);
  const globals = {
    document: {
      getElementById: element, querySelector: () => null, addEventListener() {}, documentElement: { dataset: {} },
      createElement: () => ({ getContext: () => ({
        drawImage: () => pictureSamples.push(now), getImageData: () => ({ data: rgba }),
      }) }),
    },
    window: { addEventListener() {} },
    location: { pathname: '/', hash: '', search: '' },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, String(value)),
      removeItem: key => storage.delete(key),
    },
    Option: class {},
  };
  for (const [name, value] of Object.entries(globals)) {
    const original = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => original ? Object.defineProperty(globalThis, name, original) : delete globalThis[name]);
  }
  t.mock.method(globalThis, 'fetch', async path => Response.json(path === '/api/config'
    ? { rtsp: true, pose: true } : { video: 'h264', mime: 'video/mp4' }));
  t.mock.method(globalThis, 'setInterval', () => 1);
  t.mock.method(globalThis, 'setTimeout', () => 1);
  t.mock.method(VideoPose.prototype, 'sample', (_video, crop) => poseSamples.push([now, crop]));
  await import(`../web/app.mjs?test=${encodeURIComponent(t.name)}`);
  return {
    element, viewport, pictureSamples, poseSamples,
    frame: time => { now = time; frameCallback(time); },
    connect: async ip => {
      element('rtsp-ip').value = ip;
      await element('rtsp-form').fire('submit');
    },
  };
}

test('camera ROI survives reconnect, is isolated by IP, and is removed when cleared or cancelled', async t => {
  const ip = '192.168.1.18', otherIp = '192.168.1.19';
  const key = 'kobi-rtsp-roi:' + ip;
  const otherKey = 'kobi-rtsp-roi:' + otherIp;
  const crop = { x: .25, y: .25, w: .5, h: .5 };
  const storage = new Map([[otherKey, '{broken']]);
  const { element, viewport, poseSamples, frame, connect } = await appFixture(t, storage);
  const roi = element('roi');
  const box = element('region');
  const clear = element('clear-roi');
  let now = performance.now() + 1000;
  const draw = (event = 'pointerup', end = { clientX: 480, clientY: 270 }) => {
    roi.fire('click');
    viewport.fire('pointerdown', { clientX: 160, clientY: 90 });
    viewport.fire('pointermove', end);
    viewport.fire(event);
  };
  await connect(ip);
  frame(now += 500);
  draw();
  assert.equal(storage.get(key), JSON.stringify(crop));
  assert.equal(roi.textContent, 'Đổi vùng');

  await connect(otherIp);
  frame(now += 500);
  assert.equal(box.hidden, true);
  assert.equal(roi.textContent, 'Chọn vùng');
  assert.equal(storage.get(key), JSON.stringify(crop));

  await connect(ip);
  assert.equal(box.hidden, true);
  frame(now += 500);
  assert.deepEqual(poseSamples.at(-1), [now, crop]);
  assert.equal(roi.textContent, 'Đổi vùng');
  assert.equal(clear.hidden, false);
  assert.equal(box.hidden, false);
  assert.deepEqual(box.style, { left: '160px', top: '90px', width: '320px', height: '180px' });

  clear.fire('click');
  assert.equal(storage.has(key), false);
  assert.equal(box.hidden, true);
  assert.equal(clear.hidden, true);
  draw();
  roi.fire('click');
  assert.equal(storage.has(key), true);
  roi.fire('click');
  assert.equal(storage.has(key), false);
  draw();
  draw('pointercancel');
  assert.equal(storage.has(key), false);
  draw();
  draw('pointerup', { clientX: 170, clientY: 95 });
  assert.equal(storage.has(key), false);
});

test('frame callbacks keep picture sampling at 210 ms and pace pose independently at 340 ms', async t => {
  const { frame, connect, pictureSamples, poseSamples } = await appFixture(t);
  const start = Math.ceil(performance.now()) + 1000;
  await connect('192.168.1.18');
  for (const elapsed of [0, 209, 210, 339, 340, 419, 420, 629, 630, 679, 680]) frame(start + elapsed);
  assert.deepEqual(pictureSamples.map(time => time - start), [0, 210, 420, 630]);
  assert.deepEqual(poseSamples.map(([time]) => time - start), [0, 340, 680]);

  await connect('192.168.1.18');
  frame(start + 681);
  assert.deepEqual(poseSamples.at(-1), [start + 681, undefined]);
});

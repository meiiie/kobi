import assert from 'node:assert/strict';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer as tcpServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { HubBridge } from '../lib/hub.mjs';
import { faceBytes } from '../lib/cry-classifier.mjs';
import { Sessions } from '../lib/sessions.mjs';
import { makeServer, makeSetupServer } from '../server.mjs';
import { qrMatrix, qrSvg } from '../web/qr.mjs';

test('the design room and production typography load under the same local asset policy', async t => {
  const server = makeServer();
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://127.0.0.1:${server.address().port}`;
  const room = await fetch(base + '/design');
  assert.equal(room.status, 200);
  assert.match(room.headers.get('content-security-policy'), /default-src 'self'/);
  assert.match(await room.text(), /\/style\.css/);
  const styles = await (await fetch(base + '/style.css')).text();
  for (const path of [...styles.matchAll(/@import url\('([^']+)'\)/g)].map(match => match[1])) {
    const response = await fetch(base + path);
    assert.equal(response.status, 200, path);
    assert.match(response.headers.get('content-type'), /text\/css/);
  }
  const fonts = await (await fetch(base + '/fonts/be-vietnam-pro.css')).text();
  const fontPaths = [...fonts.matchAll(/url\('([^']+)'\)/g)].map(match => match[1]);
  assert.equal(fontPaths.length, 6);
  for (const path of fontPaths) {
    const response = await fetch(base + path);
    assert.equal(response.status, 200, path);
    assert.match(response.headers.get('content-type'), /font\/woff2/);
    assert.ok((await response.arrayBuffer()).byteLength > 0);
  }
  for (const path of ['/design/catalog.css', '/design/catalog.mjs', '/fonts/BeVietnamPro-OFL.txt']) {
    assert.equal((await fetch(base + path)).status, 200, path);
  }
  assert.equal((await fetch(base + '/design/research/references.md')).status, 404);
});

test('roles own one lease each, and an old call cannot replace a new call', () => {
  let currentTime = 1_000;
  const sessions = new Sessions({ clock: () => currentTime, leaseMs: 100 });
  const watch = randomUUID();
  const source = randomUUID();
  sessions.join('watch', watch);
  const first = sessions.join('source', source, true).call;
  assert.ok(first);
  assert.throws(() => sessions.join('source', randomUUID()), { status: 409 });
  assert.throws(() => sessions.signal('watch', watch, first, { type: 'answer', sdp: 'v=0' }), { status: 422 });
  sessions.signal('source', source, first, { type: 'offer', sdp: 'v=0' });
  assert.equal(sessions.state('watch', watch).description.type, 'offer');
  sessions.restart('source', source, first);
  const second = sessions.state('source', source).call;
  assert.notEqual(first, second);
  sessions.restart('watch', watch, first);
  assert.equal(sessions.state('watch', watch).call, second);
  assert.throws(() => sessions.signal('source', source, first, { type: 'offer', sdp: 'v=0' }), { status: 409 });
  currentTime += 100;
  assert.throws(() => sessions.state('watch', watch), { status: 409 });
  assert.equal(sessions.join('watch', watch).call, null);
});

test('an inference finishing after the camera reconnects cannot publish into the new call', async t => {
  const sessions = new Sessions();
  const source = randomUUID(), watch = randomUUID();
  sessions.join('source', source);
  const { call } = sessions.join('watch', watch);
  const started = Promise.withResolvers(), pending = Promise.withResolvers();
  const classifier = { score() { started.resolve(); return pending.promise; }, close() {} };
  const server = makeServer({ sessions, classifier });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const response = fetch(`http://127.0.0.1:${server.address().port}/api/cry`, {
    method: 'POST', body: Buffer.alloc(31_200), headers: {
      'X-Monitor-Role': 'watch', 'X-Monitor-Client': watch, 'X-Monitor-Call': call,
      'Content-Type': 'application/octet-stream',
    },
  });
  await started.promise;
  sessions.restart('source', source, call);
  pending.resolve(0.9);
  assert.equal((await response).status, 409);
});

test('all routes through the local HTTP server validate scope and signal ordering', async t => {
  const server = makeServer();
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://127.0.0.1:${server.address().port}`;
  const ids = { source: randomUUID(), watch: randomUUID() };
  const request = (route, role, body, extra) => fetch(base + route, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'X-Monitor-Role': role, 'X-Monitor-Client': ids[role], 'Content-Type': 'application/json', ...extra },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  assert.equal((await fetch(base + '/api/config')).status, 200);
  assert.equal((await fetch(base + '/AGENTS.md')).status, 404);
  assert.equal((await request('/api/join', 'source', {}, { Origin: 'https://example.test' })).status, 403);
  assert.equal((await request('/api/state', 'watch')).status, 409);
  assert.equal((await request('/api/join', 'source', {})).status, 200);
  const call = (await (await request('/api/join', 'watch', {})).json()).call;
  assert.ok(call);
  assert.equal((await request('/api/signal', 'watch', { call, description: { type: 'answer', sdp: 'v=0' } })).status, 422);
  assert.equal((await request('/api/signal', 'source', { call, description: { type: 'offer', sdp: 'bad' } })).status, 400);
  assert.equal((await request('/api/signal', 'source', { call, description: { type: 'offer', sdp: 'v=0\r\n' } })).status, 204);
  assert.equal((await (await request('/api/state', 'watch')).json()).description.type, 'offer');
  assert.equal((await request('/api/leave', 'source', {})).status, 204);
  assert.equal((await (await request('/api/state', 'watch')).json()).call, null);
});

test('listening beyond loopback requires authentication and TLS', () => {
  assert.throws(() => makeServer({ host: '192.168.1.2' }), /HTTPS/);
});

test('the PC viewer joins the LAN camera session only from its own loopback page', async t => {
  const sessions = new Sessions();
  const source = randomUUID(), watch = randomUUID();
  sessions.join('source', source);
  const server = makeServer({ sessions, localViewer: true });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const url = 'http://127.0.0.1:' + server.address().port;
  const post = (path, role, origin) => fetch(url + path, {
    method: 'POST', body: '{}', headers: {
      'Content-Type': 'application/json', 'X-Monitor-Role': role, 'X-Monitor-Client': watch,
      ...(origin && { Origin: origin }),
    },
  });
  const config = await (await fetch(url + '/api/config')).json();
  assert.equal(config.localViewer, true);
  assert.equal(config.localFiles, false);
  assert.equal((await post('/api/join', 'watch')).status, 403);
  assert.equal((await post('/api/join', 'watch', 'http://example.test')).status, 403);
  assert.equal((await post('/api/join', 'source', url)).status, 403);
  assert.equal((await post('/api/file-audio', 'watch', url)).status, 404);
  const joined = await (await post('/api/join', 'watch', url)).json();
  assert.ok(joined.call);
  assert.equal(joined.call, sessions.state('source', source).call);
});

test('file analysis accepts only bounded same-origin input on loopback', async t => {
  const classifier = { score: pcm => { assert.equal(pcm.length, 31200); return 0.75; }, close() {} };
  const server = makeServer({ classifier });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = (origin, n) => fetch(base + '/api/file-audio', { method: 'POST', body: Buffer.alloc(n),
    headers: { Origin: origin, 'Content-Type': 'application/octet-stream' } });
  assert.equal((await post('https://example.org', 31200)).status, 403);
  assert.equal((await post(base, 31201)).status, 413);
  assert.deepEqual(await (await post(base, 31200)).json(), { score: 0.75 });
  assert.equal((await fetch(base + '/fixture.mjs')).status, 404);
});

test('pairing info is exposed only on the PC loopback viewer and HTTP setup serves public certs only', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'kobi-setup-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const profilePath = join(dir, 'KoBi-LAN.mobileconfig');
  const certPath = join(dir, 'KoBi-LAN.cer');
  writeFileSync(profilePath, '<plist>PROFILE</plist>');
  writeFileSync(certPath, Buffer.from([0x30, 0x82, 0x01, 0x02]));

  const pairing = {
    lanUrl: 'https://192.168.1.22:8788/',
    setupUrl: 'http://192.168.1.22:8789/setup',
    trustName: 'KoBi LAN TEST',
    certFingerprint: 'a'.repeat(64),
    sourceKey: 'S'.repeat(43),
    watchKey: 'W'.repeat(43),
  };
  assert.throws(() => makeServer({ pairing }), /loopback/);

  const viewer = makeServer({ localViewer: true, pairing });
  viewer.listen(0, '127.0.0.1');
  await once(viewer, 'listening');
  t.after(() => new Promise(resolve => viewer.close(resolve)));
  const vUrl = `http://127.0.0.1:${viewer.address().port}`;
  assert.equal((await (await fetch(vUrl + '/api/config')).json()).hasPairing, true);
  assert.deepEqual(await (await fetch(vUrl + '/api/pairing')).json(), pairing);

  const setup = makeSetupServer({ lanUrl: pairing.lanUrl, profilePath, certPath, trustName: pairing.trustName });
  setup.listen(0, '127.0.0.1');
  await once(setup, 'listening');
  t.after(() => new Promise(resolve => setup.close(resolve)));
  const sUrl = `http://127.0.0.1:${setup.address().port}`;
  const html = await (await fetch(sUrl + '/setup')).text();
  assert.ok(html.includes('KoBi-LAN.mobileconfig') && html.includes('KoBi-LAN.cer'));
  assert.ok(!html.includes(pairing.sourceKey) && !html.includes(pairing.watchKey));
  const prof = await fetch(sUrl + '/KoBi-LAN.mobileconfig');
  assert.equal(prof.status, 200);
  assert.equal(prof.headers.get('content-type'), 'application/x-apple-aspen-config');
  const cer = await fetch(sUrl + '/KoBi-LAN.cer');
  assert.equal(cer.status, 200);
  assert.equal(cer.headers.get('content-type'), 'application/x-x509-ca-cert');

  const sample = `${pairing.lanUrl}capture?fp=${pairing.certFingerprint}#k=${pairing.sourceKey}`;
  assert.equal(qrMatrix(sample).length, 45);
  assert.ok(qrSvg(sample).startsWith('<svg '));
});

test('PC hub publishes AI state/events, relays media to companion watch, and receives 2-way commands', async t => {
  const sessions = new Sessions();
  const relaySessions = new Sessions();
  const hub = new HubBridge();
  const viewer = makeServer({ localViewer: true, sessions, relaySessions, hub });
  viewer.listen(0, '127.0.0.1');
  await once(viewer, 'listening');
  t.after(() => new Promise(resolve => viewer.close(resolve)));
  const vUrl = `http://127.0.0.1:${viewer.address().port}`;

  // Loopback PC publishes hub state & AI event
  const stRes = await fetch(vUrl + '/api/hub/state', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ feedState: 'live', audioEngine: 'SSLAM INT8 + YAMNet', aiAudioOn: true, aiPoseOn: true, relayReady: true }),
  });
  assert.equal(stRes.status, 204);
  const evRes = await fetch(vUrl + '/api/hub/event', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: 'ev-1', at: Date.now(), kind: 'crySustained', source: 'inFrame' }),
  });
  assert.equal(evRes.status, 204);

  // Companion reads snapshot, sends feedback & toggleAudio command
  const snap = await (await fetch(vUrl + '/api/hub/sync')).json();
  assert.equal(snap.hubOnline, true);
  assert.equal(snap.state.audioEngine, 'SSLAM INT8 + YAMNet');
  assert.equal(snap.events[0].kind, 'crySustained');
  assert.equal(snap.events[0].source, 'inFrame');

  assert.equal((await fetch(vUrl + '/api/hub/feedback', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: 'ev-1', feedback: 'correct' }),
  })).status, 204);
  assert.equal((await fetch(vUrl + '/api/hub/command', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'toggleAudio' }),
  })).status, 204);

  const drained = await (await fetch(vUrl + '/api/hub/commands?since=0')).json();
  assert.equal(drained.commands.length, 2);
  assert.equal(drained.commands[0].action, 'feedback');
  assert.equal(drained.commands[1].action, 'toggleAudio');

  // PC relays as source on relaySessions; companion watches via LAN server on relaySessions
  const pcRelayId = randomUUID(), phoneId = randomUUID();
  const relayJoin = await fetch(vUrl + '/api/relay/join', {
    method: 'POST',
    headers: { Origin: vUrl, 'Content-Type': 'application/json', 'X-Monitor-Role': 'source', 'X-Monitor-Client': pcRelayId },
    body: '{}',
  });
  assert.equal(relayJoin.status, 200);
  const phoneJoin = relaySessions.join('watch', phoneId);
  assert.ok(phoneJoin.call);
});

test('RTSP camera bridge enforces PC loopback, same-origin and private LAN IPv4 only', async t => {
  const plain = makeServer();
  const viewer = makeServer({ localViewer: true });
  t.after(() => plain.close());
  t.after(() => viewer.close());
  await new Promise(resolve => plain.listen(0, '127.0.0.1', resolve));
  await new Promise(resolve => viewer.listen(0, '127.0.0.1', resolve));
  const pUrl = `http://127.0.0.1:${plain.address().port}`;
  const vUrl = `http://127.0.0.1:${viewer.address().port}`;

  // Non-localViewer server rejects all /api/rtsp/* routes
  assert.equal((await fetch(pUrl + '/api/rtsp/stream')).status, 403);
  assert.equal((await fetch(pUrl + '/api/rtsp/start', {
    method: 'POST', headers: { Origin: pUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ ip: '192.168.1.18' }),
  })).status, 403);

  // PC loopback rejects public IPv4 and missing Origin, and returns 404 when RTSP is inactive
  assert.equal((await fetch(vUrl + '/api/rtsp/stream')).status, 404);
  assert.equal((await fetch(vUrl + '/api/rtsp-face', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/octet-stream' },
    body: new Uint8Array(16),
  })).status, 404);
  assert.equal((await fetch(vUrl + '/api/rtsp/start', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ip: '192.168.1.18' }),
  })).status, 403);
  assert.equal((await fetch(vUrl + '/api/rtsp/start', {
    method: 'POST', headers: { Origin: vUrl, 'Content-Type': 'application/json' },
    body: JSON.stringify({ ip: '8.8.8.8' }),
  })).status, 400);
  assert.equal((await fetch(vUrl + '/api/rtsp/stop', {
    method: 'POST', headers: { Origin: vUrl },
  })).status, 204);
});

test('RTSP clip requires a loopback viewer, same origin and an initialized stream', async t => {
  const plain = makeServer();
  const viewer = makeServer({ localViewer: true });
  for (const server of [plain, viewer]) {
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    t.after(() => new Promise(resolve => server.close(resolve)));
  }
  const base = `http://127.0.0.1:${viewer.address().port}`;
  const clip = headers => fetch(base + '/api/rtsp/clip', { method: 'POST', headers });
  assert.equal((await fetch(`http://127.0.0.1:${plain.address().port}/api/rtsp/clip`, { method: 'POST' })).status, 403);
  assert.equal((await clip()).status, 403);
  assert.equal((await clip({ Origin: 'https://example.test' })).status, 403);
  assert.equal((await clip({ Origin: base })).status, 404);
  viewer.prependOnceListener('request', request => {
    Object.defineProperty(request.socket, 'remoteAddress', { value: '192.168.1.20' });
  });
  assert.equal((await clip({ Origin: base, Connection: 'close' })).status, 403);
});

test('RTSP clips preserve the live stream, bound collection, and release pending requests', { timeout: 15_000 }, async t => {
  function box(type, ...payloads) {
    const header = Buffer.alloc(8);
    header.writeUInt32BE(8 + payloads.reduce((size, part) => size + part.length, 0));
    header.write(type, 4);
    return Buffer.concat([header, ...payloads]);
  }
  const makeFragment = (time, sample, keyframe = false, sampleBytes = 1) => {
    const tfhd = Buffer.alloc(8);
    tfhd.writeUInt32BE(1, 4);
    const tfdt = Buffer.alloc(12);
    tfdt[0] = 1;
    tfdt.writeBigUInt64BE(time, 4);
    const trun = Buffer.alloc(12);
    trun[3] = 4; // first_sample_flags_present
    trun.writeUInt32BE(1, 4);
    trun.writeUInt32BE(keyframe ? 0x02000000 : 0x01010000, 8);
    return Buffer.concat([box('moof', box('traf', box('tfhd', tfhd), box('tfdt', tfdt), box('trun', trun))),
      box('mdat', Buffer.alloc(sampleBytes, sample))]);
  };
  const init = Buffer.concat([box('ftyp', Buffer.from('isom')), box('moov')]);
  const time = 5_184_000_000n;
  const pre = [makeFragment(time - 27_000n, 1, true), makeFragment(time - 18_000n, 2, true),
    makeFragment(time - 9_000n, 3, true), makeFragment(time, 4, true), makeFragment(time + 9_000n, 5)];
  const post = makeFragment(time + 18_000n, 6);
  const control = tcpServer();
  await new Promise(resolve => control.listen(0, '127.0.0.1', resolve));
  const connected = once(control, 'connection');
  const dir = mkdtempSync(join(tmpdir(), 'kobi-rtsp-clip-'));
  const rtspScript = join(dir, 'bridge.cjs');
  writeFileSync(rtspScript, `
    process.stdin.resume();
    process.stdin.on('end', () => {
      require('node:net').connect(${control.address().port}, '127.0.0.1').pipe(process.stdout);
      process.stderr.write('{"ready":true}\\n');
    });`);
  const server = makeServer({ localViewer: true, rtspScript, rtspPython: process.execPath });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
    await new Promise(resolve => control.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  });
  const base = `http://127.0.0.1:${server.address().port}`;
  const request = (path, data, signal) => fetch(base + '/api/rtsp/' + path, {
    method: 'POST', headers: { Origin: base, ...(data && { 'Content-Type': 'application/json' }) },
    body: data ? JSON.stringify(data) : undefined, signal,
  });
  assert.equal((await request('start', { ip: '192.168.1.18' })).status, 200);
  const [bridge] = await connected;
  bridge.on('error', error => assert.equal(error.code, 'ECONNRESET'));
  assert.equal((await request('clip')).status, 404);
  const live = await (await fetch(base + '/api/rtsp/stream')).body.getReader();
  async function readLive(expected) {
    const chunks = [];
    for (let size = 0; size < expected.length;) {
      const { value, done } = await live.read();
      assert.equal(done, false);
      chunks.push(Buffer.from(value));
      size += value.length;
    }
    assert.deepEqual(Buffer.concat(chunks), expected);
  }
  bridge.write(Buffer.concat([init, ...pre]));
  await readLive(Buffer.concat([init, ...pre]));

  function capture(postMs, afterStart, signal) {
    server.prependOnceListener('request', (req, res) => req.once('end', () => setImmediate(afterStart, res)));
    return request('clip', { postMs }, signal);
  }
  await t.test('rebases the last two GOPs plus post-roll and leaves the live timestamps intact', async () => {
    const response = await capture(750, () => bridge.write(post));
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('content-type'), 'video/mp4');
    assert.equal(response.headers.get('cache-control'), 'no-store');
    assert.deepEqual(Buffer.from(await response.arrayBuffer()), Buffer.concat([init,
      makeFragment(0n, 3, true), makeFragment(9_000n, 4, true), makeFragment(18_000n, 5), makeFragment(27_000n, 6)]));
    await readLive(post);
  });
  await live.cancel();

  await t.test('an aborted request releases the capture slot', async () => {
    const controller = new AbortController();
    const closed = Promise.withResolvers();
    const response = capture(5000, res => {
      res.once('close', closed.resolve);
      controller.abort();
    }, controller.signal);
    await assert.rejects(response, { name: 'AbortError' });
    await closed.promise;
    const next = await request('clip', { postMs: 0 });
    assert.equal(next.status, 200);
    await next.arrayBuffer();
  });

  await t.test('stays under 10 MiB and evicts old GOPs from the 8 MiB ring', async () => {
    const size = 5 * 1024 * 1024;
    const response = await capture(5000, () => bridge.write(Buffer.concat([
      makeFragment(time + 27_000n, 7, true, size),
      makeFragment(time + 36_000n, 8, true, size),
    ])), AbortSignal.timeout(2500));
    assert.equal(response.status, 200);
    const bytes = Buffer.from(await response.arrayBuffer());
    assert.ok(bytes.length < 10 * 1024 * 1024);
    assert.equal(bytes.at(-1), 7);

    const next = await request('clip', { postMs: -1 });
    assert.equal(next.status, 200);
    assert.deepEqual(Buffer.from(await next.arrayBuffer()), Buffer.concat([init, makeFragment(0n, 8, true, size)]));
  });

  await t.test('returns collected frames promptly when the RTSP session stops', async () => {
    const stop = Promise.withResolvers();
    const response = await capture(5000, () => stop.resolve(request('stop')), AbortSignal.timeout(2500));
    assert.equal((await stop.promise).status, 204);
    assert.equal(response.status, 200);
    assert.deepEqual(Buffer.from(await response.arrayBuffer()), Buffer.concat([
      init, makeFragment(0n, 8, true, 5 * 1024 * 1024),
    ]));
    assert.equal((await request('clip')).status, 404);
  });
});

test('RTSP head analysis requires the loopback viewer, same origin, an active bridge and a worker', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'kobi-rtsp-head-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const rtspScript = join(dir, 'bridge.cjs');
  writeFileSync(rtspScript, `process.stdin.resume();
    process.stdin.on('end', () => {
      process.stderr.write(JSON.stringify({ ready: true }) + '\\n');
      setInterval(() => {}, 1000);
    });`);
  const result = { bodies: [], heads: [], faces: [], ms: 2 };
  const head = { score(input) { assert.equal(input.length, faceBytes); return result; }, close() {} };
  const open = async (options) => {
    const server = makeServer({ rtspScript, rtspPython: process.execPath, ...options });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    t.after(() => new Promise(resolve => server.close(resolve)));
    const base = `http://127.0.0.1:${server.address().port}`;
    const post = (path, type, body, origin) => fetch(base + path, { method: 'POST', body,
      headers: { 'Content-Type': type, ...(origin && { Origin: origin }) } });
    return {
      config: () => fetch(base + '/api/config').then(res => res.json()),
      start: () => post('/api/rtsp/start', 'application/json', JSON.stringify({ ip: '192.168.1.18' }), base),
      score: (origin = base) => post('/api/rtsp-head', 'application/octet-stream', Buffer.alloc(faceBytes), origin),
    };
  };
  const plain = await open({ head });
  assert.equal((await plain.score()).status, 403);
  const viewer = await open({ localViewer: true, head });
  assert.equal((await viewer.config()).headPose, true);
  assert.equal((await viewer.score()).status, 404);
  assert.equal((await viewer.start()).status, 200);
  assert.equal((await viewer.score('https://example.test')).status, 403);
  assert.equal((await viewer.score(null)).status, 403);
  assert.deepEqual(await (await viewer.score()).json(), { head: result });
  const unavailable = await open({ localViewer: true, head: null });
  assert.equal((await unavailable.config()).headPose, false);
  assert.equal((await unavailable.start()).status, 200);
  assert.equal((await unavailable.score()).status, 404);
});

test('live head analysis requires the current watch call', async t => {
  const sessions = new Sessions();
  const source = randomUUID(), watch = randomUUID();
  sessions.join('source', source);
  const { call } = sessions.join('watch', watch);
  const result = { bodies: [], heads: [], faces: [], ms: 2 };
  const head = { score: () => result, close() {} };
  const server = makeServer({ sessions, localViewer: true, head });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = (role, client, activeCall) => fetch(base + '/api/head', { method: 'POST', body: Buffer.alloc(faceBytes),
    headers: { Origin: base, 'Content-Type': 'application/octet-stream', 'X-Monitor-Role': role,
      'X-Monitor-Client': client, 'X-Monitor-Call': activeCall } });
  assert.equal((await post('source', source, call)).status, 403);
  assert.equal((await post('watch', watch, randomUUID())).status, 409);
  assert.deepEqual(await (await post('watch', watch, call)).json(), { head: result });
});

test('hub ignores republished events it already evicted', () => {
  const hub = new HubBridge();
  hub.publishEvent({ id: 'old', at: 10, kind: 'motion' });
  for (let i = 0; i < 60; i++) hub.publishEvent({ id: 'e' + i, at: 1000 + i, kind: 'motion' });
  assert.equal(hub.publishEvent({ id: 'old', at: 10, kind: 'motion', feedback: null }), null);
  const ids = hub.snapshot().events.map(e => e.id);
  assert.equal(ids.length, 60);
  assert.ok(ids.includes('e0') && !ids.includes('old'));
});

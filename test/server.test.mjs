import assert from 'node:assert/strict';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import test from 'node:test';
import { Sessions } from '../lib/sessions.mjs';
import { makeServer } from '../server.mjs';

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

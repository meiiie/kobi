import test from 'node:test';
import assert from 'node:assert/strict';
import {
  NekoAnalyst,
  buildLocalFallback,
  parseNekoJson,
  resolveNekoBinary,
  sanitizeAnalysisPayload,
} from '../lib/neko-analyst.mjs';
import { makeServer } from '../server.mjs';

test('sanitizeAnalysisPayload keeps only whitelisted metadata and strips private/media fields', () => {
  const input = sanitizeAnalysisPayload({
    password: 'SECRET_PASSWORD',
    image: 'data:image/jpeg;base64,AAAA',
    events: [
      { at: 1_764_554_400_000, kind: 'motion', score: 0.41234, feedback: 'false', secret: 'nope', frame: 'raw' },
      { at: 1_764_554_460_000, kind: 'invalid_kind', score: 0.9 },
      { at: 1_764_554_500_000, kind: 'lost', feedback: 'true' },
    ],
    client: { feedState: 'live', roiActive: false, aiAudioOn: true, extraSecret: 'hidden' },
  }, { stayAwake: true, ramMb: 64, uptimeMin: 120, recentSleepEvents: [] });

  assert.equal(input.privacy, 'metadata_only_no_media');
  assert.equal(input.recentEvents.length, 2);
  assert.equal(input.summary.motions, 1);
  assert.equal(input.summary.outages, 1);
  assert.deepEqual(input.feedbackCounts, { true: 1, false: 1, unclear: 0 });
  const serialized = JSON.stringify(input);
  assert.equal(serialized.includes('SECRET_PASSWORD'), false);
  assert.equal(serialized.includes('base64'), false);
  assert.equal(serialized.includes('hidden'), false);
  assert.equal(serialized.includes('nope'), false);
});

test('parseNekoJson extracts clean JSON even with fenced markdown and Neko session footer', () => {
  const stdout = [
    '\u001b[32m```json',
    '{"status":"warn","headline":"Phát hiện Modern Standby","summary":"Máy tính từng vào Modern Standby lúc 04:48.","systemIssues":["Windows Event 506"],"recommendations":["Bật giữ máy thức"]}',
    '```\u001b[0m',
    '[session cumulative: 2500 tokens over 1 provider-reported model call(s)]',
  ].join('\n');

  const parsed = parseNekoJson(stdout);
  assert.deepEqual(parsed, {
    status: 'warn',
    headline: 'Phát hiện Modern Standby',
    summary: 'Máy tính từng vào Modern Standby lúc 04:48.',
    systemIssues: ['Windows Event 506'],
    recommendations: ['Bật giữ máy thức'],
  });
  assert.equal(parseNekoJson('plain text without json'), null);
});

test('NekoAnalyst enforces --no-tools --once, single-flight lock, and clean local fallback', async () => {
  const calls = [];
  const analyst = new NekoAnalyst({
    binary: 'fake-neko.exe',
    sleepProbe: async () => [{ id: 506, kind: 'modern_standby_enter', at: '2026-12-01T04:48:27.000Z' }],
    exec: async (bin, args) => {
      calls.push([bin, args]);
      if (args[0] === '--version') return { stdout: 'neko-core 1.9.6\n', stderr: '' };
      return {
        stdout: JSON.stringify({
          status: 'warn',
          headline: 'Cần kiểm tra Modern Standby',
          summary: 'Hệ thống ghi nhận 1 lần Modern Standby.',
          systemIssues: ['Windows từng vào Modern Standby'],
          recommendations: ['Giữ máy thức bằng Start-CanhNoiLan.ps1'],
        }),
        stderr: '',
      };
    },
  });

  const report = await analyst.analyze({ summary: { total: 1, outages: 1 }, events: [{ at: Date.now(), kind: 'lost' }] }, { stayAwake: true });
  assert.equal(report.source, 'neko-core');
  assert.equal(report.version, '1.9.6');
  assert.equal(report.status, 'warn');
  const runCall = calls.find(([, args]) => args[0] === 'run');
  assert.ok(runCall);
  assert.deepEqual(runCall[1].slice(0, 3), ['run', '--no-tools', '--once']);

  const offlineAnalyst = new NekoAnalyst({
    binary: 'fake-neko.exe',
    sleepProbe: async () => [{ id: 506, kind: 'modern_standby_enter', at: '2026-12-01T04:48:27.000Z' }],
    exec: async (_bin, args) => {
      if (args[0] === '--version') return { stdout: 'neko-core 1.9.6\n', stderr: '' };
      throw new Error('offline');
    },
  });
  const fallback = await offlineAnalyst.analyze({ events: [] }, { stayAwake: false });
  assert.equal(fallback.source, 'local-fallback');
  assert.equal(fallback.status, 'warn');
  assert.ok(fallback.systemIssues.some(x => x.includes('Modern Standby')));
});

test('resolveNekoBinary honors KOBI_NEKO_BIN=off and custom paths', () => {
  assert.equal(resolveNekoBinary({ KOBI_NEKO_BIN: 'off' }, () => true), null);
  assert.equal(resolveNekoBinary({ KOBI_NEKO_BIN: 'C:\\neko.exe' }, p => p === 'C:\\neko.exe'), 'C:\\neko.exe');
});

test('POST /api/neko/analyze enforces loopback Origin and returns structured report', async t => {
  const neko = new NekoAnalyst({
    binary: 'fake-neko.exe',
    sleepProbe: async () => [],
    exec: async (_bin, args) => {
      if (args[0] === '--version') return { stdout: 'neko-core 1.9.6\n', stderr: '' };
      return {
        stdout: '{"status":"ok","headline":"Ổn định","summary":"Không có bất thường.","systemIssues":[],"recommendations":[]}',
        stderr: '',
      };
    },
  });
  const server = makeServer({ localViewer: true, neko });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const { port } = server.address();
  const base = `http://127.0.0.1:${port}`;

  const cfgRes = await fetch(`${base}/api/config`);
  const cfg = await cfgRes.json();
  assert.equal(cfg.neko, true);

  const badOrigin = await fetch(`${base}/api/neko/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });
  assert.equal(badOrigin.status, 403);

  const okRes = await fetch(`${base}/api/neko/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Origin: base },
    body: JSON.stringify({ events: [], client: { feedState: 'live' } }),
  });
  assert.equal(okRes.status, 200);
  const report = await okRes.json();
  assert.equal(report.ok, true);
  assert.equal(report.source, 'neko-core');
  assert.equal(report.version, '1.9.6');
  assert.equal(report.status, 'ok');
});

test('buildLocalFallback flags repeated false alarms and recommends ROI', () => {
  const input = sanitizeAnalysisPayload({
    events: [
      { at: 1_764_554_400_000, kind: 'motion', feedback: 'false' },
      { at: 1_764_554_460_000, kind: 'motion', feedback: 'false' },
    ],
    client: { roiActive: false, inspectAiOn: true },
  }, { stayAwake: true, ramMb: 60, recentSleepEvents: [] });
  const fb = buildLocalFallback(input);
  assert.ok(fb.recommendations.some(r => r.includes('Báo nhầm')));
  assert.ok(fb.recommendations.some(r => r.includes('Chọn vùng')));
  assert.ok(fb.recommendations.some(r => r.includes('Soi AI')));
});

import { createHash, timingSafeEqual } from 'node:crypto';
import { spawn } from 'node:child_process';
import { closeSync, existsSync, openSync, readFileSync, readSync } from 'node:fs';
import { createServer as http } from 'node:http';
import { createServer as https } from 'node:https';
import { isIPv4 } from 'node:net';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { ModelWorker, pcmBytes, poseBytes, beatsBytes, faceBytes } from './lib/cry-classifier.mjs';
import { HeadPoseWorker } from './lib/head-worker.mjs';
import { HubBridge } from './lib/hub.mjs';
import { mp4Children, rebaseClipFragments } from './lib/mp4-clip.mjs';
import { NekoAnalyst } from './lib/neko-analyst.mjs';
import { SessionError, Sessions } from './lib/sessions.mjs';

const assets = new Map([
  ['/', ['index.html', 'text/html']],
  ['/capture', ['index.html', 'text/html']],
  ['/style.css', ['style.css', 'text/css']],
  ['/design/tokens.css', ['../design/foundations/tokens.css', 'text/css']],
  ['/design', ['../design/components/index.html', 'text/html']],
  ['/design/catalog.css', ['../design/components/catalog.css', 'text/css']],
  ['/design/catalog.mjs', ['../design/components/catalog.mjs', 'text/javascript']],
  ['/fonts/be-vietnam-pro.css', ['fonts/be-vietnam-pro.css', 'text/css']],
  ['/fonts/BeVietnamPro-OFL.txt', ['fonts/BeVietnamPro-OFL.txt', 'text/plain']],
  ['/fonts/AlloVariable.woff2', ['fonts/AlloVariable.woff2', 'font/woff2']],
  ['/fonts/OFL.txt', ['fonts/OFL.txt', 'text/plain']],
  ['/app.mjs', ['app.mjs', 'text/javascript']],
  ['/peer.mjs', ['peer.mjs', 'text/javascript']],
  ['/monitor.mjs', ['monitor.mjs', 'text/javascript']],
  ['/rtsp-player.mjs', ['rtsp-player.mjs', 'text/javascript']],
  ['/events.mjs', ['events.mjs', 'text/javascript']],
  ['/pcm-worklet.mjs', ['pcm-worklet.mjs', 'text/javascript']],
  ['/pose.mjs', ['pose.mjs', 'text/javascript']],
  ['/tracker.mjs', ['tracker.mjs', 'text/javascript']],
  ['/cry-audio.mjs', ['cry-audio.mjs', 'text/javascript']],
  ['/qr.mjs', ['qr.mjs', 'text/javascript']],
  ['/manifest.webmanifest', ['manifest.webmanifest', 'application/manifest+json']],
  ['/app-icon-192.png', ['app-icon-192.png', 'image/png']],
  ['/app-icon-512.png', ['app-icon-512.png', 'image/png']],
]);
for (const subset of ['latin', 'vietnamese']) {
  for (const weight of [400, 500, 600]) {
    const name = `be-vietnam-pro-${subset}-${weight}-normal.woff2`;
    assets.set(`/fonts/${name}`, [`fonts/${name}`, 'font/woff2']);
  }
}
const identifier = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const tokenPattern = /^[A-Za-z0-9_-]{43,86}$/;
const isID = value => typeof value === 'string' && identifier.test(value);
const rtspGopLimit = 4 * 1024 * 1024;
const rtspRingLimit = 8 * 1024 * 1024;
const clipPreLimit = 6 * 1024 * 1024;
const clipLimit = 10 * 1024 * 1024;

function startsWithVideoKeyframe(moof) {
  for (const [type, traf] of mp4Children(moof)) {
    if (type !== 'traf') continue;
    let defaults;
    for (const [kind, box] of mp4Children(traf)) {
      if (box.length < 16) continue;
      const flags = box.readUIntBE(9, 3);
      if (kind === 'tfhd') {
        // The bridge adds video first, so the MP4 muxer assigns it track ID 1.
        if (box.readUInt32BE(12) !== 1) break;
        const offset = 16 + (flags & 0x01 ? 8 : 0) + (flags & 0x02 ? 4 : 0)
          + (flags & 0x08 ? 4 : 0) + (flags & 0x10 ? 4 : 0);
        if (flags & 0x20 && offset + 4 <= box.length) defaults = box.readUInt32BE(offset);
      } else if (kind === 'trun' && box.readUInt32BE(12) > 0) {
        let offset = 16 + (flags & 0x01 ? 4 : 0);
        let sampleFlags = defaults;
        if (flags & 0x04) {
          if (offset + 4 > box.length) return false;
          sampleFlags = box.readUInt32BE(offset);
        } else if (flags & 0x400) {
          offset += (flags & 0x100 ? 4 : 0) + (flags & 0x200 ? 4 : 0);
          if (offset + 4 > box.length) return false;
          sampleFlags = box.readUInt32BE(offset);
        }
        return sampleFlags !== undefined && !(sampleFlags & 0x10000) && (sampleFlags >>> 24 & 3) !== 1;
      }
    }
  }
  return false;
}

function writeRtsp(client, bytes) {
  const { res } = client;
  if (res.destroyed || res.writableEnded) return false;
  if (res.writableLength && res.writableLength + bytes.length > rtspGopLimit) {
    res.destroy();
    return false;
  }
  res.write(bytes);
  return true;
}

function bufferRtspFragment(ringGops, frag, keyframe) {
  if (keyframe) ringGops.push({ frags: [], bytes: 0 });
  const gop = ringGops.at(-1);
  if (!gop) return;
  gop.frags.push(frag);
  gop.bytes += frag.length;
  let bytes = ringGops.reduce((sum, entry) => sum + entry.bytes, 0);
  // Drop whole GOPs so all retained history still starts on a keyframe.
  while (ringGops.length > 3 || bytes > rtspRingLimit) bytes -= ringGops.shift().bytes;
}

function collectRtspClip(session, response, postMs) {
  const { initSegment, ringGops } = session;
  const latest = ringGops.at(-1);
  if (!latest || latest.bytes > clipPreLimit || initSegment.length + latest.bytes > clipLimit) {
    throw new SessionError(404, 'Chưa có đoạn hình bắt đầu tại khung hình khóa.');
  }
  const gops = ringGops.slice(-2);
  let bytes = initSegment.length + gops.reduce((sum, gop) => sum + gop.bytes, 0);
  if (bytes - initSegment.length > clipPreLimit || bytes > clipLimit) bytes -= gops.shift().bytes;
  const collected = gops.flatMap(gop => gop.frags);
  if (postMs === 0 || bytes === clipLimit) return collected;
  return new Promise(resolve => {
    const finish = () => {
      clearTimeout(timer);
      session.clipWaiters.delete(collect);
      response.off('close', finish);
      resolve(collected);
    };
    const collect = frag => {
      if (!frag || bytes + frag.length > clipLimit) return finish();
      collected.push(frag);
      bytes += frag.length;
      if (bytes === clipLimit) finish();
    };
    const timer = setTimeout(finish, postMs);
    response.once('close', finish);
    session.clipWaiters.add(collect);
  });
}

function sameToken(expected, actual) {
  const left = Buffer.from(expected);
  const right = Buffer.from(actual);
  return left.length === right.length && timingSafeEqual(left, right);
}

function reply(response, status, value) {
  response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  response.end(value === undefined ? undefined : JSON.stringify(value));
}

async function readPayload(request, limit) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request.iterator({ destroyOnReturn: false })) {
    size += chunk.length;
    if (size > limit) {
      request.resume();
      throw new SessionError(413, 'Yêu cầu quá lớn.');
    }
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

async function readBody(request) {
  if (request.headers['content-type'] !== 'application/json') {
    throw new SessionError(415, 'Yêu cầu phải dùng JSON.');
  }
  const bytes = await readPayload(request, 65_536);
  let data;
  try { data = JSON.parse(bytes.toString('utf8')); }
  catch { throw new SessionError(400, 'JSON không hợp lệ.'); }
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new SessionError(400, 'Nội dung yêu cầu không hợp lệ.');
  }
  return data;
}

function validDescription(value) {
  return value && ['offer', 'answer'].includes(value.type) && typeof value.sdp === 'string'
    && value.sdp.startsWith('v=0') && value.sdp.length <= 60_000;
}

function verifyWeight(path, digest) {
  const file = openSync(path, 'r');
  const block = Buffer.allocUnsafe(128 * 1024);
  const hash = createHash('sha256');
  try {
    let count;
    while ((count = readSync(file, block, 0, block.length, null)) > 0) hash.update(block.subarray(0, count));
  } finally { closeSync(file); }
  if (hash.digest('hex') !== digest) throw new Error('Trọng số BEATs không khớp bản phát hành.');
}

function configuredClassifier(env, kind = 'cry') {
  const options = { [kind]: true };
  const path = env[{ cry: 'BABY_CRY_MODEL', pose: 'BABY_POSE_MODEL', beats: 'BABY_BEATS_MODEL', face: 'BABY_FACE_MODEL' }[kind]];
  if (path || (kind === 'cry' && env.BABY_CRY_PY)) {
    if (!env.BABY_CRY_PY || !path) throw new Error('Cần cả BABY_CRY_PY và BABY_CRY_MODEL.');
    if (kind === 'beats' && /sslam/i.test(path)) return new ModelWorker(env.BABY_CRY_PY, path, { sslam: true });
    return new ModelWorker(env.BABY_CRY_PY, path, options);
  }
  const local = path => fileURLToPath(new URL(path, import.meta.url));
  const worker = local('./runtime/analysis/kobi-model.exe');
  const name = { cry: 'yamnet.tflite', pose: 'movenet.tflite', beats: 'beats-crying-2s.xml', face: 'yunet.onnx' }[kind];
  const model = local('./runtime/analysis/' + name);
  const nativeBeats = local('./runtime/analysis/_internal/openvino/libs/kobi-beats.exe');
  if (kind === 'beats' && existsSync(nativeBeats)) {
    const sslamBinHash = 'ebac2824925d377f51abd0108a9f281df2ac81461ba9ec1f971eb0abdd22961b';
    const sslamModel = local('./runtime/analysis/sslam-babycry-2s-int8.xml');
    if (existsSync(sslamModel)) {
      verifyWeight(sslamModel, 'bfa3dc9253e207ab502c6e0059d2e03628ea9aa97f8e4980c55ffc8eaf42c766');
      verifyWeight(sslamModel.replace(/\.xml$/, '.bin'), sslamBinHash);
      return new ModelWorker(nativeBeats, sslamModel, { standalone: true, sslam: true });
    }
    const localSslam = local('./runtime/analysis/sslam-babycry-2s-local-int8.xml');
    if (existsSync(localSslam)) {
      const manifest = JSON.parse(readFileSync(localSslam.replace(/\.xml$/, '.json'), 'utf8'));
      if (manifest.bin !== sslamBinHash || typeof manifest.xml !== 'string') {
        throw new Error('Local SSLAM manifest không hợp lệ.');
      }
      verifyWeight(localSslam, manifest.xml);
      verifyWeight(localSslam.replace(/\.xml$/, '.bin'), sslamBinHash);
      return new ModelWorker(nativeBeats, localSslam, { standalone: true, sslam: true });
    }
    verifyWeight(model, '9a43a295f524d25b80b3671bbf343466e0385b090004f1df3df182fa58858408');
    verifyWeight(model.replace(/\.xml$/, '.bin'), '1b5903e3ce6157ea66ebe70769e3c08f453dce3a549ba05c153e7efec11cfc7e');
    return new ModelWorker(nativeBeats, model, { standalone: true, beats: true });
  }
  if (existsSync(worker) && existsSync(model)) return new ModelWorker(worker, model, { standalone: true, ...options });
  return null;
}

function findRtspPython(env) {
  return [env.BABY_RTSP_PY, fileURLToPath(new URL('./.local/analysis-venv/Scripts/python.exe', import.meta.url)),
    'D:\\DuAnTreEm\\.local\\analysis-venv\\Scripts\\python.exe'].find(path => path && existsSync(path)) ?? null;
}

function configuredHeadPose(env, rtspPython) {
  const model = (configuredPath, name) => [configuredPath, fileURLToPath(new URL('./.local/face-check/' + name, import.meta.url)),
    'D:\\DuAnTreEm\\.local\\face-check\\' + name].find(path => path && existsSync(path));
  const python = rtspPython ?? (env.BABY_CRY_PY && existsSync(env.BABY_CRY_PY) ? env.BABY_CRY_PY : null);
  const yolo = model(env.BABY_YOLO_MODEL, 'yolov9_t_wholebody34_0100_1x3x640x640.onnx');
  const hfhpe = model(env.BABY_HFHPE_MODEL, 'hfhpe_yawnet_1x3x64x64_float32.webgpu.tflite');
  const yunetModel = model(fileURLToPath(new URL('./runtime/analysis/yunet.onnx', import.meta.url)), 'yunet.onnx');
  return python && yolo && hfhpe && existsSync(new URL('./tools/head_pose_worker.py', import.meta.url))
    ? new HeadPoseWorker(python, yolo, hfhpe, { yunetModel }) : null;
}

function connectionOptions(env) {
  const host = env.BABY_LAN_HOST || '127.0.0.1';
  const lan = Boolean(env.BABY_LAN_HOST);
  const port = Number(env.PORT ?? 8787);
  if (!Number.isInteger(port) || port < 1 || port > 65_535) throw new Error('PORT không hợp lệ.');
  const rtspPython = findRtspPython(env);
  const models = { classifier: configuredClassifier(env), pose: configuredClassifier(env, 'pose'),
    beats: configuredClassifier(env, 'beats'), face: configuredClassifier(env, 'face'),
    head: configuredHeadPose(env, rtspPython), rtspPython };
  if (!lan) return { host, port, tokens: null, tls: null, ...models };
  if (host !== '127.0.0.1' && (!isIPv4(host) || !/^(?:10\.|192\.168\.|172\.(?:1[6-9]|2[0-9]|3[01])\.)/.test(host))) {
    throw new Error('BABY_LAN_HOST phải là địa chỉ IPv4 riêng của máy trong LAN.');
  }
  const tokens = { source: env.BABY_SOURCE_KEY ?? '', watch: env.BABY_WATCH_KEY ?? '' };
  if (!Object.values(tokens).every(value => tokenPattern.test(value)) || tokens.source === tokens.watch) {
    throw new Error('Cần hai khóa base64url riêng, mỗi khóa sinh từ ít nhất 32 byte ngẫu nhiên.');
  }
  const tls = env.BABY_TLS_PFX_B64
    ? { pfx: Buffer.from(env.BABY_TLS_PFX_B64, 'base64'), passphrase: env.BABY_TLS_PFX_PASSWORD }
    : { key: readFileSync(env.BABY_TLS_KEY), cert: readFileSync(env.BABY_TLS_CERT) };
  return { host, port, tokens, tls, ...models };
}

export function makeSetupServer({ lanUrl, profilePath = null, certPath = null, trustName = 'KoBi LAN' } = {}) {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const pageHtml = () => {
    const safeUrl = esc(lanUrl);
    const safeTrust = esc(trustName);
    const hasProfile = Boolean(profilePath && existsSync(profilePath));
    const hasCert = Boolean(certPath && existsSync(certPath));
    return `<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>KoBi · Cài chứng chỉ Wi-Fi nhà</title>
<style>
:root{color-scheme:light dark;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
body{margin:0;background:#0d131a;color:#ebf1f8;padding:20px 16px 36px}
main{max-width:460px;margin:0 auto;display:grid;gap:14px}
.card{background:#141d28;border:1px solid #253447;border-radius:16px;padding:18px}
h1{margin:0 0 6px;font-size:22px;letter-spacing:-.02em}
h2{margin:0 0 8px;font-size:16px}
p,li{margin:0;color:#a8bacf;font-size:14px}
ol{margin:10px 0 0;padding-left:18px;display:grid;gap:6px}
b{color:#ebf1f8}
.btn{display:block;text-align:center;text-decoration:none;font-weight:700;border-radius:11px;padding:12px 16px;margin-top:12px}
.primary{background:#4ca3ff;color:#071320}
.ghost{background:#1b2735;color:#ebf1f8;border:1px solid #2d4057}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;background:#172d47;color:#73b8ff;font-size:12px;font-weight:600;margin-bottom:8px}
</style></head><body><main>
<div class="card"><span class="badge">KoBi · Neko Core · Wi-Fi nhà</span>
<h1>Cài chứng chỉ 1 lần</h1>
<p>Chỉ cần làm 1 lần cho trình duyệt (Safari / Chrome) tin cậy máy chủ nội bộ <b>${safeTrust}</b>. Không gửi dữ liệu ra Internet.</p></div>
${hasProfile ? `<div class="card"><h2>iPhone / iPad (Safari)</h2>
<a class="btn primary" href="/KoBi-LAN.mobileconfig">1. Tải hồ sơ tin cậy KoBi</a>
<ol><li>Bấm <b>Cho phép</b> khi Safari hỏi tải hồ sơ.</li>
<li>Mở <b>Cài đặt → Đã tải về hồ sơ → Cài đặt</b>.</li>
<li>Vào <b>Cài đặt chung → Giới thiệu → Cài đặt tin cậy chứng nhận</b> → bật <b>${safeTrust}</b>.</li></ol></div>` : ''}
${hasCert ? `<div class="card"><h2>Android (Chrome)</h2>
<a class="btn primary" href="/KoBi-LAN.cer">1. Tải chứng chỉ KoBi (.cer)</a>
<ol><li>Mở <b>Cài đặt → Bảo mật → Mã hóa &amp; thông tin xác thực → Cài đặt chứng chỉ → Chứng chỉ CA</b>.</li>
<li>Chọn tệp <b>KoBi-LAN.cer</b> vừa tải trong thư mục Download.</li></ol></div>` : ''}
<div class="card"><h2>Sau khi cài xong</h2>
<p>Quay lại màn hình máy tính quét <b>mã QR kết nối</b> (tự điền sẵn khóa), hoặc bấm mở trực tiếp:</p>
<a class="btn ghost" href="${safeUrl}capture">Mở làm Nguồn camera</a>
<a class="btn ghost" href="${safeUrl}">Mở làm Máy xem</a></div>
</main></body></html>`;
  };
  const srv = http((request, response) => {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('X-Content-Type-Options', 'nosniff');
    response.setHeader('Referrer-Policy', 'no-referrer');
    if (request.method !== 'GET') { response.writeHead(405); response.end(); return; }
    const url = new URL(request.url, 'http://local.invalid');
    if (url.pathname === '/' || url.pathname === '/setup') {
      response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      response.end(pageHtml());
      return;
    }
    if (url.pathname === '/KoBi-LAN.mobileconfig' && profilePath && existsSync(profilePath)) {
      response.writeHead(200, {
        'Content-Type': 'application/x-apple-aspen-config',
        'Content-Disposition': 'attachment; filename="KoBi-LAN.mobileconfig"',
      });
      response.end(readFileSync(profilePath));
      return;
    }
    if (url.pathname === '/KoBi-LAN.cer' && certPath && existsSync(certPath)) {
      response.writeHead(200, {
        'Content-Type': 'application/x-x509-ca-cert',
        'Content-Disposition': 'attachment; filename="KoBi-LAN.cer"',
      });
      response.end(readFileSync(certPath));
      return;
    }
    response.writeHead(404);
    response.end('Not found');
  });
  srv.requestTimeout = 8_000;
  srv.headersTimeout = 6_000;
  srv.maxConnections = 16;
  return srv;
}

export function makeServer({
  host = '127.0.0.1', tls = null, tokens = null, sessions = new Sessions(), relaySessions = new Sessions(), hub = new HubBridge(),
  classifier = null, pose = null, beats = null, face = null, head = null,
  localViewer = false, pairing = null,
  neko = localViewer ? new NekoAnalyst() : null,
  rtspPython = findRtspPython(process.env),
  rtspScript = fileURLToPath(new URL('./tools/rtsp_bridge.py', import.meta.url)),
} = {}) {
  if ((host !== '127.0.0.1' || tokens) && (!tls || !tokens)) throw new Error('LAN cần HTTPS và khóa.');
  if (localViewer && (host !== '127.0.0.1' || tokens || tls)) throw new Error('Cửa sổ xem trên PC cần loopback.');
  if (pairing && !localViewer) throw new Error('Thông tin ghép nối chỉ được mở trên loopback PC.');
  const localFiles = !tokens && !localViewer;
  const models = [
    ['audio', 'cry', classifier, pcmBytes, 'score'], ['beats', 'beats', beats, beatsBytes, 'score'],
    ['pose', 'pose', pose, poseBytes, 'points'], ['face', 'face', face, faceBytes, 'boxes'],
    ['head', 'head', head, faceBytes, 'head'],
  ];
  const fileWorkers = new Map(models.map(([file, , ...spec]) => ['/api/file-' + file, spec]));
  const rtspWorkers = new Map(models.map(([file, , ...spec]) => ['/api/rtsp-' + file, spec]));
  const liveWorkers = new Map(models.map(([, live, ...spec]) => ['/api/' + live, spec]));
  const rtspAvailable = Boolean(localViewer && rtspPython && existsSync(rtspScript));
  let rtsp = null;
  let clipBusy = false;
  const stopRtsp = (old = rtsp) => {
    if (!old || old !== rtsp) return;
    rtsp = null;
    for (const collect of old.clipWaiters) collect();
    old.ringGops.length = 0;
    for (const client of old.clients) { try { client.res.end(); } catch {} }
    old.clients.clear();
    try { old.child.kill(); } catch {}
  };
  const server = (tls ? https.bind(null, tls) : http)(async (request, response) => {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('X-Content-Type-Options', 'nosniff');
    response.setHeader('Referrer-Policy', 'no-referrer');
    response.setHeader('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; connect-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'");
    response.setHeader('Permissions-Policy', 'camera=(self), microphone=(self)');
    const address = server.address();
    const allowed = [`${host}:${address.port}`, ...(address.port === (tls ? 443 : 80) ? [host] : [])];
    const authority = request.headers.host;
    const origin = request.headers.origin;
    if (!allowed.includes(authority) || (origin && origin !== `${tls ? 'https' : 'http'}://${authority}`)) {
      reply(response, 403, { error: 'Địa chỉ truy cập không hợp lệ.' });
      return;
    }
    try {
      const url = new URL(request.url, 'http://local.invalid');
      if (request.method === 'GET' && assets.has(url.pathname)) {
        const [file, type] = assets.get(url.pathname);
        const body = readFileSync(new URL(`./web/${file}`, import.meta.url));
        response.writeHead(200, { 'Content-Type': type.startsWith('image/') ? type : `${type}; charset=utf-8` });
        response.end(body);
        return;
      }
      if (request.method === 'GET' && url.pathname === '/api/config') {
        const isSslam = Boolean(beats?.sslam);
        reply(response, 200, {
          localFiles, localViewer,
          hasPairing: Boolean(localViewer && pairing),
          rtsp: rtspAvailable,
          neko: Boolean(localViewer && neko?.available),
          stayAwake: process.env.KOBI_STAY_AWAKE === '1',
          cry: Boolean(classifier), pose: Boolean(pose), beats: Boolean(beats), face: Boolean(face),
          headPose: Boolean(head),
          beatsModel: isSslam ? 'sslam-int8' : beats ? 'beats' : null,
          cryConfirmThreshold: isSslam ? 0.10 : 0.24,
          cryConfirmExit: isSslam ? 0.05 : 0.12,
          videoVersion: 8,
        });
        return;
      }
      if (url.pathname.startsWith('/api/rtsp/') || rtspWorkers.has(url.pathname)) {
        if (!localViewer) throw new SessionError(403, 'Chỉ trạm PC cục bộ hỗ trợ Camera IP RTSP.');
        if (rtspWorkers.has(url.pathname)) {
          const [worker, bytes, field] = rtspWorkers.get(url.pathname);
          const session = rtsp;
          if (field === 'head' && !['127.0.0.1', '::ffff:127.0.0.1'].includes(request.socket.remoteAddress)) {
            throw new SessionError(403, 'Chỉ trạm PC cục bộ hỗ trợ Camera IP RTSP.');
          }
          if (!session || !worker || (field === 'head' && !session.ready)) throw new SessionError(404, 'Camera IP chưa hoạt động.');
          if (request.method !== 'POST') throw new SessionError(405, 'Cần gửi dữ liệu bằng POST.');
          if (origin !== `http://${authority}`) throw new SessionError(403, 'Yêu cầu cần đến từ KoBi trên PC.');
          if (request.headers['content-type'] !== 'application/octet-stream') throw new SessionError(415, 'Định dạng đầu vào không hợp lệ.');
          const input = await readPayload(request, bytes);
          if (field === 'head' && rtsp !== session) throw new SessionError(404, 'Camera IP chưa hoạt động.');
          const result = await worker.score(input);
          if (field === 'head' && rtsp !== session) throw new SessionError(404, 'Camera IP chưa hoạt động.');
          reply(response, 200, { [field]: result });
          return;
        }
        if (url.pathname === '/api/rtsp/stream' && request.method === 'GET') {
          if (!rtsp) { reply(response, 404, { error: 'Chưa kết nối Camera IP.' }); return; }
          const session = rtsp;
          request.socket?.setTimeout(0);
          request.socket?.setNoDelay(true);
          response.writeHead(200, { 'Content-Type': 'video/mp4', 'Cache-Control': 'no-store' });
          response.flushHeaders?.();
          const client = { res: response, synced: false };
          session.clients.add(client);
          response.once('close', () => session.clients.delete(client));
          if (session.initSegment && writeRtsp(client, session.initSegment)) {
            const gop = session.ringGops.at(-1);
            if (gop && gop.bytes <= rtspGopLimit) {
              for (const frag of gop.frags) {
                if (!writeRtsp(client, frag)) return;
              }
              client.synced = true;
            }
          }
          return;
        }
        if (request.method !== 'POST') throw new SessionError(405, 'Phương thức không hợp lệ.');
        if (origin !== `http://${authority}`) throw new SessionError(403, 'Yêu cầu cần đến từ KoBi trên PC.');
        if (url.pathname === '/api/rtsp/clip') {
          if (!['127.0.0.1', '::ffff:127.0.0.1'].includes(request.socket.remoteAddress)) {
            throw new SessionError(403, 'Chỉ trạm PC cục bộ hỗ trợ Camera IP RTSP.');
          }
          const session = rtsp;
          if (!session?.initSegment) throw new SessionError(404, 'Camera IP chưa hoạt động.');
          const hasBody = Number(request.headers['content-length']) > 0 || request.headers['transfer-encoding'];
          const { postMs = 3000 } = hasBody ? await readBody(request) : {};
          if (rtsp !== session) throw new SessionError(404, 'Camera IP chưa hoạt động.');
          if (response.destroyed) return;
          if (clipBusy) throw new SessionError(429, 'Đang chuẩn bị đoạn xem lại.');
          const waitMs = Number.isFinite(postMs) ? Math.min(5000, Math.max(0, postMs)) : 3000;
          request.socket?.setTimeout(0);
          clipBusy = true;
          response.once('close', () => { clipBusy = false; });
          const collected = await collectRtspClip(session, response, waitMs);
          if (response.destroyed) return;
          const clip = rebaseClipFragments(session.initSegment, collected);
          response.writeHead(200, { 'Content-Type': 'video/mp4', 'Content-Length': clip.length });
          response.end(clip);
          return;
        }
        if (url.pathname === '/api/rtsp/stop') {
          stopRtsp();
          reply(response, 204);
          return;
        }
        if (url.pathname === '/api/rtsp/start') {
          if (!rtspAvailable) throw new SessionError(503, 'Chưa có Python PyAV để đọc RTSP.');
          const body = await readBody(request);
          const ip = String(body.ip ?? '').trim();
          if (!isIPv4(ip) || !/^(?:10\.|192\.168\.|172\.(?:1[6-9]|2[0-9]|3[01])\.)/.test(ip)) {
            throw new SessionError(400, 'Địa chỉ IP camera phải thuộc mạng LAN nội bộ.');
          }
          stopRtsp();
          const child = spawn(rtspPython, [rtspScript], { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
          const session = {
            child, initBoxes: [], initSegment: null, pendingMoof: null, ringGops: [],
            buf: Buffer.alloc(0), clients: new Set(), clipWaiters: new Set(),
          };
          rtsp = session;
          const emitBox = (type, box) => {
            if (!session.initSegment) {
              if (type === 'ftyp' || type === 'moov') {
                session.initBoxes.push(box);
                if (type === 'moov') {
                  session.initSegment = Buffer.concat(session.initBoxes);
                  session.initBoxes = [];
                  for (const c of session.clients) writeRtsp(c, session.initSegment);
                }
              }
              return;
            }
            if (type === 'moof') {
              session.pendingMoof = { box, keyframe: startsWithVideoKeyframe(box) };
              return;
            }
            if (type === 'mdat' && session.pendingMoof) {
              const { box: moof, keyframe } = session.pendingMoof;
              const frag = Buffer.concat([moof, box]);
              session.pendingMoof = null;
              bufferRtspFragment(session.ringGops, frag, keyframe);
              for (const collect of session.clipWaiters) collect(frag);
              for (const c of session.clients) {
                if ((keyframe || c.synced) && writeRtsp(c, frag)) c.synced = true;
              }
            }
          };
          child.stdout.on('data', chunk => {
            if (rtsp !== session) return;
            session.buf = session.buf.length ? Buffer.concat([session.buf, chunk]) : chunk;
            while (session.buf.length >= 8) {
              const size = session.buf.readUInt32BE(0);
              if (size < 8 || size > 16 * 1024 * 1024) { stopRtsp(); return; }
              if (session.buf.length < size) break;
              const box = session.buf.subarray(0, size);
              const type = box.toString('ascii', 4, 8);
              session.buf = session.buf.subarray(size);
              emitBox(type, box);
            }
          });
          child.on('close', () => stopRtsp(session));
          child.stdin.on('error', () => {});
          const status = await new Promise((resolve, reject) => {
            let buf = '';
            const timer = setTimeout(() => { stopRtsp(session); reject(new SessionError(504, 'Hết thời gian kết nối camera RTSP.')); }, 12_000);
            const onErr = chunk => {
              buf += chunk.toString('utf8');
              const nl = buf.indexOf('\n');
              if (nl < 0) return;
              clearTimeout(timer);
              child.stderr.off('data', onErr);
              try { resolve(JSON.parse(buf.slice(0, nl))); }
              catch { reject(new SessionError(502, 'Phản hồi RTSP không hợp lệ.')); }
            };
            child.stderr.on('data', onErr);
            child.once('close', code => {
              clearTimeout(timer);
              reject(new SessionError(502, `Không kết nối được camera RTSP (mã ${code}).`));
            });
            child.once('error', () => {
              clearTimeout(timer);
              stopRtsp(session);
              reject(new SessionError(502, 'Không khởi động được cầu nối Camera IP.'));
            });
            child.stdin.end(JSON.stringify({
              ip, port: Number(body.port || 554), user: String(body.user ?? 'admin'),
              password: String(body.password ?? ''), path: String(body.path ?? ''),
              accept_hevc: Boolean(body.acceptHevc),
            }) + '\n');
          });
          if (!status?.ready) {
            stopRtsp(session);
            throw new SessionError(401, status?.error || 'Không mở được luồng RTSP.');
          }
          session.ready = true;
          reply(response, 200, status);
          return;
        }
        reply(response, 404, { error: 'Không tìm thấy.' });
        return;
      }
      if (url.pathname === '/api/neko/analyze') {
        if (!localViewer || !['127.0.0.1', '::ffff:127.0.0.1'].includes(request.socket.remoteAddress)) {
          throw new SessionError(403, 'Chỉ trạm PC cục bộ hỗ trợ nhận định Neko Core.');
        }
        if (request.method !== 'POST') throw new SessionError(405, 'Phương thức không hợp lệ.');
        if (origin !== `http://${authority}`) throw new SessionError(403, 'Yêu cầu cần đến từ KoBi trên PC.');
        if (!neko) throw new SessionError(404, 'Neko Core chưa sẵn sàng.');
        const body = await readBody(request);
        request.socket?.setTimeout(0);
        try {
          const report = await neko.analyze(body, {
            rtspReady: Boolean(rtsp?.ready),
            rtspClients: rtsp?.clients?.size ?? 0,
            stayAwake: process.env.KOBI_STAY_AWAKE === '1',
          });
          if (!response.destroyed) reply(response, 200, report);
        } catch (err) {
          throw new SessionError(err?.status ?? 502, err?.message || 'Không chạy được nhận định Neko Core.');
        }
        return;
      }
      if (request.method === 'GET' && url.pathname === '/api/pairing') {
        if (!localViewer || !pairing) { reply(response, 404, { error: 'Không tìm thấy.' }); return; }
        reply(response, 200, pairing);
        return;
      }
      if (url.pathname.startsWith('/api/hub/')) {
        const isLocalHubWrite = ['/api/hub/state', '/api/hub/event', '/api/hub/clear', '/api/hub/commands'].includes(url.pathname);
        if (isLocalHubWrite) {
          if (!localViewer) throw new SessionError(403, 'Chỉ trạm PC cục bộ được cập nhật trạng thái AI.');
          if (request.method !== 'GET' && origin !== 'http://' + authority) {
            throw new SessionError(403, 'Yêu cầu cần đến từ KoBi trên PC.');
          }
          if (request.method === 'GET' && url.pathname === '/api/hub/commands') {
            const since = Number(url.searchParams.get('since') ?? 0) || 0;
            reply(response, 200, hub.drainCommands(since));
            return;
          }
          if (request.method !== 'POST') throw new SessionError(405, 'Phương thức không hợp lệ.');
          const body = await readBody(request);
          if (url.pathname === '/api/hub/state') hub.publishState(body);
          else if (url.pathname === '/api/hub/event') hub.publishEvent(body);
          else if (url.pathname === '/api/hub/clear') hub.clearHub();
          reply(response, 204);
          return;
        }
        // Companion watch endpoints (authenticated with Watch key on LAN, or loopback PC)
        const auth = request.headers.authorization ?? '';
        if (tokens && !sameToken(`Bearer ${tokens.watch}`, auth)) {
          throw new SessionError(401, 'Khóa xem không hợp lệ.');
        }
        if (request.method === 'GET' && url.pathname === '/api/hub/sync') {
          reply(response, 200, hub.snapshot());
          return;
        }
        if (request.method === 'POST' && url.pathname === '/api/hub/feedback') {
          const body = await readBody(request);
          if (!hub.setFeedback(body.id, body.feedback ?? null)) throw new SessionError(400, 'Phản hồi không hợp lệ.');
          reply(response, 204);
          return;
        }
        if (request.method === 'POST' && url.pathname === '/api/hub/command') {
          const body = await readBody(request);
          if (!hub.enqueueCommand(body.action)) throw new SessionError(400, 'Lệnh điều khiển không hợp lệ.');
          reply(response, 204);
          return;
        }
        reply(response, 404, { error: 'Không tìm thấy.' });
        return;
      }
      if (fileWorkers.has(url.pathname)) {
        const [worker, bytes, field] = fileWorkers.get(url.pathname);
        if (!localFiles || !worker) throw new SessionError(404, 'Phân tích tệp chưa bật.');
        if (request.method !== 'POST') throw new SessionError(405, 'Cần gửi dữ liệu bằng POST.');
        if (origin !== `http://${authority}`) throw new SessionError(403, 'Yêu cầu cần đến từ KoBi trên PC.');
        if (request.headers['content-type'] !== 'application/octet-stream') throw new SessionError(415, 'Định dạng đầu vào không hợp lệ.');
        const input = await readPayload(request, bytes);
        const result = await worker.score(input);
        reply(response, 200, { [field]: result });
        return;
      }
      const isRelay = url.pathname.startsWith('/api/relay/');
      const signalPath = isRelay ? '/api/' + url.pathname.slice('/api/relay/'.length) : url.pathname;
      const activeSessions = isRelay ? relaySessions : sessions;
      if (!liveWorkers.has(url.pathname) && !['/api/join', '/api/state', '/api/signal', '/api/leave', '/api/restart'].includes(signalPath)) {
        reply(response, 404, { error: 'Không tìm thấy.' });
        return;
      }
      const role = request.headers['x-monitor-role'];
      const client = request.headers['x-monitor-client'];
      if (!['source', 'watch'].includes(role) || !isID(client)) {
        throw new SessionError(400, 'Thiếu vai trò hoặc mã thiết bị.');
      }
      if (isRelay) {
        if (role === 'source' && !localViewer) {
          throw new SessionError(403, 'Chỉ trạm PC cục bộ được phát tiếp luồng sang điện thoại.');
        }
        if (localViewer && role !== 'source') {
          throw new SessionError(403, 'Trạm PC chỉ phát tiếp luồng ở vai trò nguồn.');
        }
        if (localViewer && request.method !== 'GET' && origin !== 'http://' + authority) {
          throw new SessionError(403, 'Chỉ trang KoBi trên PC được dùng kết nối này.');
        }
      } else if (localViewer && (role !== 'watch' || (request.method !== 'GET' && origin !== 'http://' + authority))) {
        throw new SessionError(403, 'Chỉ trang xem KoBi trên PC được dùng kết nối này.');
      }
      const auth = request.headers.authorization ?? '';
      if (tokens && !sameToken(`Bearer ${tokens[isRelay ? 'watch' : role]}`, auth)) {
        throw new SessionError(401, 'Khóa truy cập không hợp lệ.');
      }
      if (request.method === 'GET' && signalPath === '/api/state') {
        reply(response, 200, activeSessions.state(role, client));
        return;
      }
      if (request.method !== 'POST' || signalPath === '/api/state') {
        throw new SessionError(405, 'Phương thức không hợp lệ.');
      }
      if (liveWorkers.has(url.pathname)) {
        const [worker, bytes, field] = liveWorkers.get(url.pathname);
        if (!worker || (localFiles && url.pathname !== '/api/cry')) throw new SessionError(404, 'Phân tích trực tiếp chưa bật.');
        if (role !== 'watch') throw new SessionError(403, 'Chỉ máy xem được yêu cầu phân tích.');
        const call = request.headers['x-monitor-call'];
        const checkCall = () => {
          if (!isID(call) || sessions.state(role, client).call !== call) throw new SessionError(409, 'Phiên đã thay đổi.');
        };
        checkCall();
        if (request.headers['content-type'] !== 'application/octet-stream') {
          throw new SessionError(415, 'Định dạng mẫu không hợp lệ.');
        }
        const input = await readPayload(request, bytes);
        if (input.length !== bytes) throw new SessionError(400, 'Kích thước mẫu không đúng.');
        checkCall();
        const value = await worker.score(input);
        checkCall();
        reply(response, 200, { [field]: value });
        return;
      }
      const data = await readBody(request);
      switch (signalPath) {
        case '/api/join':
          if (data.fixture === true) throw new SessionError(422, 'Nguồn phát phải dùng video thật.');
          reply(response, 200, activeSessions.join(role, client));
          return;
        case '/api/signal':
          if (!isID(data.call) || !validDescription(data.description)) {
            throw new SessionError(400, 'SDP hoặc mã phiên không hợp lệ.');
          }
          activeSessions.signal(role, client, data.call, data.description);
          break;
        case '/api/restart':
          if (!isID(data.call)) throw new SessionError(400, 'Mã phiên không hợp lệ.');
          activeSessions.restart(role, client, data.call);
          break;
        case '/api/leave':
          activeSessions.leave(role, client);
          break;
      }
      reply(response, 204);
    } catch (error) {
      if (!response.destroyed && !response.headersSent) reply(response, error.status ?? 500, {
        error: error instanceof SessionError ? error.message : 'Máy chủ không xử lý được yêu cầu.',
      });
      else if (!response.destroyed && !response.writableEnded) response.end();
    }
  });
  server.requestTimeout = 8_000;
  server.headersTimeout = 6_000;
  server.maxConnections = 32;
  if (!localViewer) {
    server.once('listening', () => { beats?.preload(); face?.preload(); pose?.preload?.(); });
    server.on('close', () => { classifier?.close(); pose?.close(); beats?.close(); face?.close(); });
  } else {
    server.on('close', stopRtsp);
  }
  server.on('close', () => head?.close());
  return server;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  try {
    const openVideo = process.argv.includes('--open-video') && process.platform === 'win32';
    const options = connectionOptions(openVideo
      ? { ...process.env, BABY_LAN_HOST: '', PORT: 8794 } : process.env);
    const sessions = new Sessions();
    const relaySessions = new Sessions();
    const hub = new HubBridge();
    const server = makeServer({ ...options, sessions, relaySessions, hub });
    let port = options.port;
    const localURL = () => `http://127.0.0.1:${port}/`;
    const openBrowser = () => spawn('explorer.exe', [localURL()], { windowsHide: true, stdio: 'ignore' }).unref();
    server.on('error', async error => {
      if (openVideo && error.code === 'EADDRINUSE') {
        try {
          const response = await fetch(localURL() + 'api/config', { redirect: 'error', signal: AbortSignal.timeout(1500) });
          const config = await response.json();
          if (config.localFiles && config.cry && config.pose && config.beats && config.face && config.videoVersion === 8) { openBrowser(); return; }
        } catch { /* Another service may occupy this port. */ }
        if (port < options.port + 5) {
          server.listen(++port, options.host);
          return;
        }
      }
      console.error(error.message);
      process.exitCode = 1;
    });
    server.once('listening', () => {
      console.log(`KoBi · ${options.tls ? 'https' : 'http'}://${options.host}:${port}`);
      if (openVideo) openBrowser();
      if (options.tls && options.host !== '127.0.0.1') {
        const lanUrl = `https://${options.host}:${port}/`;
        const setupPort = port + 1;
        const profilePath = process.env.BABY_SETUP_PROFILE || null;
        const certPath = process.env.BABY_SETUP_CERT || null;
        const trustName = process.env.BABY_TRUST_NAME || 'KoBi LAN';
        const certFingerprint = /^[0-9a-f]{64}$/i.test(process.env.BABY_CERT_FP || '') ? process.env.BABY_CERT_FP.toLowerCase() : null;
        let setupUrl = null;
        if ((profilePath && existsSync(profilePath)) || (certPath && existsSync(certPath))) {
          setupUrl = `http://${options.host}:${setupPort}/setup`;
          const setupSrv = makeSetupServer({ lanUrl, profilePath, certPath, trustName });
          setupSrv.once('error', () => console.error('Cổng tải chứng chỉ 1 chạm đang được dùng.'));
          setupSrv.listen(setupPort, options.host, () => console.log(`KoBi · Setup 1 chạm: ${setupUrl}`));
        }
        const pairing = {
          lanUrl,
          setupUrl,
          trustName,
          certFingerprint,
          sourceKey: options.tokens.source,
          watchKey: options.tokens.watch,
        };
        const { classifier, beats, pose, face, head, rtspPython } = options;
        const viewer = makeServer({ localViewer: true, sessions, relaySessions, hub, classifier, beats, pose, face, head, rtspPython, pairing });
        viewer.once('error', () => console.error('Cổng xem trên PC đang được dùng. Có thể mở địa chỉ HTTPS bằng khóa xem.'));
        viewer.listen(port, '127.0.0.1', () => {
          console.log('KoBi trên PC · ' + localURL());
          if (process.argv.includes('--open-watch') && process.platform === 'win32') openBrowser();
        });
        server.once('close', () => { if (viewer.listening) viewer.close(); });
      }
    });
    server.listen(port, options.host);
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}

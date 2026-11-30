import { createHash, timingSafeEqual } from 'node:crypto';
import { spawn } from 'node:child_process';
import { closeSync, existsSync, openSync, readFileSync, readSync } from 'node:fs';
import { createServer as http } from 'node:http';
import { createServer as https } from 'node:https';
import { isIPv4 } from 'node:net';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { ModelWorker, pcmBytes, poseBytes, beatsBytes, faceBytes } from './lib/cry-classifier.mjs';
import { SessionError, Sessions } from './lib/sessions.mjs';

const assets = new Map([
  ['/', ['index.html', 'text/html']],
  ['/capture', ['index.html', 'text/html']],
  ['/style.css', ['style.css', 'text/css']],
  ['/fonts/AlloVariable.woff2', ['fonts/AlloVariable.woff2', 'font/woff2']],
  ['/fonts/OFL.txt', ['fonts/OFL.txt', 'text/plain']],
  ['/app.mjs', ['app.mjs', 'text/javascript']],
  ['/peer.mjs', ['peer.mjs', 'text/javascript']],
  ['/monitor.mjs', ['monitor.mjs', 'text/javascript']],
  ['/events.mjs', ['events.mjs', 'text/javascript']],
  ['/pcm-worklet.mjs', ['pcm-worklet.mjs', 'text/javascript']],
  ['/pose.mjs', ['pose.mjs', 'text/javascript']],
  ['/cry-audio.mjs', ['cry-audio.mjs', 'text/javascript']],
  ['/manifest.webmanifest', ['manifest.webmanifest', 'application/manifest+json']],
  ['/app-icon-192.png', ['app-icon-192.png', 'image/png']],
  ['/app-icon-512.png', ['app-icon-512.png', 'image/png']],
]);
const identifier = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const tokenPattern = /^[A-Za-z0-9_-]{43,86}$/;
const isID = value => typeof value === 'string' && identifier.test(value);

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

function connectionOptions(env) {
  const host = env.BABY_LAN_HOST || '127.0.0.1';
  const lan = Boolean(env.BABY_LAN_HOST);
  const port = Number(env.PORT ?? 8787);
  if (!Number.isInteger(port) || port < 1 || port > 65_535) throw new Error('PORT không hợp lệ.');
  const models = { classifier: configuredClassifier(env), pose: configuredClassifier(env, 'pose'),
    beats: configuredClassifier(env, 'beats'), face: configuredClassifier(env, 'face') };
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

export function makeServer({
  host = '127.0.0.1', tls = null, tokens = null, sessions = new Sessions(), classifier = null, pose = null, beats = null, face = null,
  localViewer = false,
} = {}) {
  if ((host !== '127.0.0.1' || tokens) && (!tls || !tokens)) throw new Error('LAN cần HTTPS và khóa.');
  if (localViewer && (host !== '127.0.0.1' || tokens || tls)) throw new Error('Cửa sổ xem trên PC cần loopback.');
  const localFiles = !tokens && !localViewer;
  const models = [
    ['audio', 'cry', classifier, pcmBytes, 'score'], ['beats', 'beats', beats, beatsBytes, 'score'],
    ['pose', 'pose', pose, poseBytes, 'points'], ['face', 'face', face, faceBytes, 'boxes'],
  ];
  const fileWorkers = new Map(models.map(([file, , ...spec]) => ['/api/file-' + file, spec]));
  const liveWorkers = new Map(models.map(([, live, ...spec]) => ['/api/' + live, spec]));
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
        response.writeHead(200, { 'Content-Type': type.startsWith('image/') ? type : `${type}; charset=utf-8` });
        response.end(readFileSync(new URL(`./web/${file}`, import.meta.url)));
        return;
      }
      if (request.method === 'GET' && url.pathname === '/api/config') {
        const isSslam = Boolean(beats?.sslam);
        reply(response, 200, {
          localFiles, localViewer,
          cry: Boolean(classifier), pose: Boolean(pose), beats: Boolean(beats), face: Boolean(face),
          beatsModel: isSslam ? 'sslam-int8' : beats ? 'beats' : null,
          cryConfirmThreshold: isSslam ? 0.10 : 0.24,
          cryConfirmExit: isSslam ? 0.05 : 0.12,
          videoVersion: 8,
        });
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
      if (!liveWorkers.has(url.pathname) && !['/api/join', '/api/state', '/api/signal', '/api/leave', '/api/restart'].includes(url.pathname)) {
        reply(response, 404, { error: 'Không tìm thấy.' });
        return;
      }
      const role = request.headers['x-monitor-role'];
      const client = request.headers['x-monitor-client'];
      if (!['source', 'watch'].includes(role) || !isID(client)) {
        throw new SessionError(400, 'Thiếu vai trò hoặc mã thiết bị.');
      }
      if (localViewer && (role !== 'watch' || (request.method !== 'GET' && origin !== 'http://' + authority))) {
        throw new SessionError(403, 'Chỉ trang xem KoBi trên PC được dùng kết nối này.');
      }
      const auth = request.headers.authorization ?? '';
      if (tokens && !sameToken(`Bearer ${tokens[role]}`, auth)) {
        throw new SessionError(401, 'Khóa truy cập không hợp lệ.');
      }
      if (request.method === 'GET' && url.pathname === '/api/state') {
        reply(response, 200, sessions.state(role, client));
        return;
      }
      if (request.method !== 'POST' || url.pathname === '/api/state') {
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
      switch (url.pathname) {
        case '/api/join':
          if (data.fixture === true) throw new SessionError(422, 'Nguồn phát phải dùng video thật.');
          reply(response, 200, sessions.join(role, client));
          return;
        case '/api/signal':
          if (!isID(data.call) || !validDescription(data.description)) {
            throw new SessionError(400, 'SDP hoặc mã phiên không hợp lệ.');
          }
          sessions.signal(role, client, data.call, data.description);
          break;
        case '/api/restart':
          if (!isID(data.call)) throw new SessionError(400, 'Mã phiên không hợp lệ.');
          sessions.restart(role, client, data.call);
          break;
        case '/api/leave':
          sessions.leave(role, client);
          break;
      }
      reply(response, 204);
    } catch (error) {
      if (!response.destroyed) reply(response, error.status ?? 500, {
        error: error instanceof SessionError ? error.message : 'Máy chủ không xử lý được yêu cầu.',
      });
    }
  });
  server.requestTimeout = 8_000;
  server.headersTimeout = 6_000;
  server.maxConnections = 32;
  if (!localViewer) {
    server.once('listening', () => { beats?.preload(); face?.preload(); pose?.preload?.(); });
    server.on('close', () => { classifier?.close(); pose?.close(); beats?.close(); face?.close(); });
  }
  return server;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  try {
    const openVideo = process.argv.includes('--open-video') && process.platform === 'win32';
    const options = connectionOptions(openVideo
      ? { ...process.env, BABY_LAN_HOST: '', PORT: 8794 } : process.env);
    const sessions = new Sessions();
    const server = makeServer({ ...options, sessions });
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
        const { classifier, beats, pose, face } = options;
        const viewer = makeServer({ localViewer: true, sessions, classifier, beats, pose, face });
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

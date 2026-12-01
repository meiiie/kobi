import { EventJournal, crySourceNames, eventNames, feedbackNames, observerLabels, summarizeEvents } from './events.mjs';
import { validRoi, VideoPose } from './pose.mjs';
import { CryAudio } from './cry-audio.mjs';
import { CryEpisodes, CrySourceAttribution, LiveMonitor, MotionDetector, SustainedCry } from './monitor.mjs';
import { LocalPeer } from './peer.mjs';
import { qrSvg } from './qr.mjs';
import { RtspMsePlayer } from './rtsp-player.mjs';

const $ = id => document.getElementById(id);
const setBtnText = (el, text) => {
  const span = el?.querySelector?.('.tlabel, .btn-label');
  if (span) span.textContent = text;
  else if (el) el.textContent = text;
};
const eventTones = {
  lost: 'alert', crySustained: 'alert',
  cry: 'warn', dim: 'warn', faceLost: 'warn',
  restored: 'ok', faceRecovered: 'ok',
  motion: 'info', clip: 'info',
};
const role = location.pathname === '/capture' ? 'source' : 'watch';
const video = $('video');
const viewport = $('viewport');
const workspace = document.querySelector('.workspace');
const monitor = new LiveMonitor({ staleMs: 2_750 });
const motion = new MotionDetector();
const crying = new CryEpisodes();
const sustainedCry = new SustainedCry();
const crySource = new CrySourceAttribution();
let earlyCry;
let earlyCryAt;
let liveAudioWanted = true;
let clearArmedUntil = 0;
let clearTimer;
let chimeCtx;
const journal = new EventJournal(localStorage);
const sampling = document.createElement('canvas');
sampling.width = 48;
sampling.height = 27;
const sampleContext = sampling.getContext('2d', { willReadFrequently: true });
const time = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const timeAndDate = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'medium' });
const states = {
  paused: ['Tạm dừng', '', ''],
  idle: ['Chưa kết nối', 'Chưa có hình ảnh', 'Kết nối nguồn camera.'],
  waiting: ['Chờ nguồn', 'Đang chờ thiết bị', 'Giữ trang nguồn camera mở trên thiết bị phát.'],
  connecting: ['Đang kết nối', 'Đang chờ hình ảnh', 'Hình sẽ hiện khi trình phát nhận khung đầu tiên.'],
  live: ['Trực tiếp', '', ''],
  reconnecting: ['Đang kết nối lại', 'Đang kết nối lại', 'Đang chờ khung mới từ nguồn camera.'],
  unavailable: ['Không thể quan sát', 'Không thể quan sát', 'Không có khung hình mới từ camera.'],
};
let config;
let peer;
let relayPeer;
let relayTimer;
let hubCmdSeq = 0;
let source;
let fileURL;
let rtspActive = false;
let rtspIp;
let rtspPlayer;
let resumeRtsp;
let fileResult = '';
let connection;
let remote;
let frameTask;
let frameCount = 0;
let frameTime;
let networkOK = true;
let quality = null;
let poorSamples = 0;
let lastSample = 0;
let lastPoseSample = -Infinity;
let region;
let selecting = false;
let anchor;
let lastState;
let toastTimer;
let capturing;
let generation = 0;
let videoEpoch;
let analysis;
let pose;
let inspectAi = false;
try { inspectAi = localStorage.getItem('kobi-inspect-ai') === '1'; } catch {}
let poseTelemetry;
let lastYamnetScore, lastSslamScore;
let review;
let messageOwner;
const clips = new Map();
const autoClipKinds = new Set(['motion', 'cry', 'crySustained', 'faceLost']);
let clipScope = new AbortController();
let autoClip;
let lastAutoClipAt = -Infinity;

function status(state) {
  if (lastState !== state) {
    lastState = state;
    $('state').dataset.state = state;
    $('state').querySelector('b').textContent = states[state][0];
    $('cover-title').textContent = states[state][1];
    $('cover-text').textContent = states[state][2];
  }
  $('cover').hidden = state === 'live' || state === 'paused';
  workspace?.classList.toggle('is-idle', state === 'idle');
  workspace?.classList.toggle('is-session', state !== 'idle' && !config?.localFiles);
  if (fileURL) $('analyze-audio').disabled = state !== 'live' || !remote?.getAudioTracks().length;
  $('file-pause').hidden = !fileURL;
  setBtnText($('file-pause'), state === 'paused' ? 'Phát tiếp' : 'Tạm dừng');
  if (state !== 'live') $('pose-overlay').hidden = true;
  const freshWatch = role === 'watch' && state === 'live';
  $('pose').disabled = hubSync ? !hubSync.online : !freshWatch;
  $('inspect-ai').disabled = !freshWatch;
  renderInspectionHud();
  $('mark-observation').disabled = !fileURL || !['live', 'paused'].includes(state);
  if (config?.localFiles) {
    if (state === 'live') $('state').querySelector('b').textContent = 'Đang phát';
    if (state === 'idle') {
      $('state').querySelector('b').textContent = fileResult || 'Chờ video';
      $('cover-title').textContent = fileResult || 'Chọn hoặc kéo thả video vào đây';
      $('cover-text').textContent = fileResult ? 'Bấm để chọn video khác.' : 'MP4, WebM, MOV · Phát ở tốc độ 1×.';
    }
    $('cover').classList.toggle('clickable', state === 'idle');
  } else {
    $('cover').classList.remove('clickable');
    if (role === 'source' && state === 'idle') {
      $('cover-title').textContent = 'Sẵn sàng phát camera';
      $('cover-text').textContent = '';
    }
  }
  $('quality').hidden = state !== 'live' || quality !== false;
  $('face-quality').textContent = pose?.label || '';
  $('face-quality').hidden = state !== 'live' || quality !== true || !pose?.label;
  $('frame-time').textContent = fileURL && Number.isFinite(video.duration)
    ? formatPosition(video.currentTime) + ' / ' + formatPosition(video.duration) : frameTime ? 'Khung cuối · ' + time.format(frameTime) : 'Chưa có khung hình';
  $('roi').disabled = role === 'source' || state !== 'live';
  $('clear-roi').hidden = !region || role === 'source' || state !== 'live';
  $('record').disabled = role === 'source' || state !== 'live' || !remote || typeof MediaRecorder === 'undefined' || Boolean(capturing);
  placeRegion();
}

function message(text = '', owner = 'ui') {
  messageOwner = text ? owner : null;
  $('problem').textContent = text;
  $('problem').hidden = !text;
}

function formatEventTime(at) {
  const date = new Date(at);
  return date.toDateString() === new Date().toDateString() ? time.format(date) : timeAndDate.format(date);
}

function playChime() {
  if (!$('chime-alert')?.checked) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    chimeCtx ??= new AudioCtx();
    if (chimeCtx.state === 'suspended') void chimeCtx.resume();
    const now = chimeCtx.currentTime;
    for (const [offset, freq] of [[0, 587.33], [0.16, 783.99]]) {
      const osc = chimeCtx.createOscillator();
      const gain = chimeCtx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + offset);
      gain.gain.setValueAtTime(0.0001, now + offset);
      gain.gain.exponentialRampToValueAtTime(0.08, now + offset + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + 0.28);
      osc.connect(gain).connect(chimeCtx.destination);
      osc.start(now + offset);
      osc.stop(now + offset + 0.3);
    }
  } catch { /* Optional sound cue must never break monitoring. */ }
}

function announce(text, { chime = false } = {}) {
  clearTimeout(toastTimer);
  $('toast').textContent = text;
  $('toast').hidden = false;
  if (chime) playChime();
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4_500);
}

function hubPost(path, body) {
  if (!config?.localViewer) return;
  void fetch('/api/hub/' + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body), keepalive: path === 'clear', redirect: 'error',
  }).catch(() => {});
}

function publishHubEvent(row) {
  if (!row || !config?.localViewer || fileURL) return;
  hubPost('event', { id: row.id, at: row.at, kind: row.kind, source: row.source ?? null, feedback: row.feedback ?? null });
}

function publishHubState() {
  if (!config?.localViewer || (!peer && !rtspActive)) return;
  hubPost('state', {
    feedState: lastState ?? 'idle',
    audioEngine: audioEngineLabel(),
    faceLabel: pose?.label || '',
    aiAudioOn: Boolean(analysis),
    aiPoseOn: Boolean(pose),
    relayReady: Boolean(relayPeer),
  });
}

function stopRelay() {
  clearTimeout(relayTimer);
  relayTimer = undefined;
  const old = relayPeer;
  relayPeer = null;
  if (old) void old.stop();
}

function scheduleRelay() {
  if (!config?.localViewer || (!peer && !rtspActive) || !remote?.getVideoTracks().length) return;
  const targetStream = remote;
  const targetEpoch = rtspActive ? 'rtsp' : connection;
  clearTimeout(relayTimer);
  relayTimer = setTimeout(() => {
    if ((!peer && !rtspActive) || remote !== targetStream || (rtspActive ? 'rtsp' : connection) !== targetEpoch) return;
    const old = relayPeer;
    relayPeer = null;
    if (old) void old.stop();
    const next = new LocalPeer('source', '', { prefix: '/api/relay/' });
    relayPeer = next;
    void next.start(targetStream).then(() => publishHubState()).catch(() => {
      if (relayPeer === next) relayPeer = null;
    });
  }, 260);
}

function addEvent(kind, score = null, position = fileURL ? video.currentTime : null, source = null) {
  const row = journal.add(kind, { position, score, source });
  if (fileURL && review && Number.isFinite(position)) {
    review.duration_s = video.duration;
    review.events.push({ seconds: Math.round(position * 1000) / 1000, kind,
      source: Object.hasOwn(observerLabels, kind) ? 'observer' : 'kobi', score,
      ...(row.source ? { cry_source: row.source } : {}) });
    $('export-marks').hidden = false;
  }
  renderEvents();
  publishHubEvent(row);
  if (autoClipKinds.has(kind)) void autoCaptureEventClip(row);
  if ((kind === 'lost' && $('alerts').checked)) announce(eventNames[kind], { chime: true });
  return row;
}

const detectionKinds = new Set(['motion', 'dim', 'cry', 'crySustained', 'faceLost', 'faceRecovered']);

const groupable = new Set(['motion', 'dim', 'cry', 'faceLost', 'faceRecovered']);
let renderedEvents = new Set(journal.rows.map(row => row.id));

function filteredJournalRows(type = $('filter').value, date = $('day').value) {
  const selected = date && new Date(date + 'T00:00:00').toDateString();
  return journal.rows.filter(row => (!type || type === row.kind)
    && (!selected || new Date(row.at).toDateString() === selected));
}

function renderEvents() {
  const type = $('filter').value;
  const date = $('day').value;
  $('filter-toggle')?.classList.toggle('has-filter', Boolean(type || date));
  const rows = filteredJournalRows(type, date);
  const { total, cries, motions, outages, faceEvents } = summarizeEvents(rows);
  const summary = $('journal-summary');
  summary.textContent = `Khóc: ${cries} · Chuyển động: ${motions} · Mất hình: ${outages} · Mất dấu mặt: ${faceEvents}`;
  summary.hidden = !journal.rows.length;
  $('export-journal').hidden = !total;
  const countEl = $('event-count');
  if (countEl) {
    countEl.textContent = String(total);
    countEl.hidden = journal.rows.length === 0;
  }
  $('journal-empty').hidden = Boolean(rows.length);
  $('empty').textContent = journal.rows.length ? 'Không có sự kiện theo bộ lọc.' : 'Chưa có sự kiện.';
  $('clear').hidden = !journal.rows.length;
  const showScores = Boolean($('show-scores')?.checked);
  const groups = [];
  for (const row of rows) {
    const last = groups.at(-1);
    const head = last?.[last.length - 1];
    if (head && last.length < 20 && groupable.has(row.kind) && head.kind === row.kind && head.feedback === row.feedback
      && head.source === row.source && !Number.isFinite(head.position) && !Number.isFinite(row.position)
      && head.at - row.at <= 120_000) last.push(row);
    else groups.push([row]);
  }
  const items = groups.map(group => {
    const row = group[0];
    const item = document.createElement('li');
    item.className = 'event';
    if (!renderedEvents.has(row.id)) item.classList.add('is-new');
    if (eventTones[row.kind]) item.dataset.tone = eventTones[row.kind];
    const heading = document.createElement('b');
    heading.textContent = eventNames[row.kind];
    if (group.length > 1) {
      const count = document.createElement('span');
      count.className = 'event-repeat';
      count.textContent = '×' + group.length;
      heading.append(' ', count);
    }
    const detail = document.createElement('small');
    detail.textContent = (Object.hasOwn(observerLabels, row.kind) ? 'Bạn đánh dấu · ' : '')
      + (group.length > 1 ? formatEventTime(group.at(-1).at) + ' – ' : '') + formatEventTime(row.at)
      + (Number.isFinite(row.position) ? ' · Video ' + formatPosition(row.position) : '')
      + (row.source && Object.hasOwn(crySourceNames, row.source) ? ' · ' + crySourceNames[row.source] : '')
      + (showScores && Number.isFinite(row.score) ? ' · Điểm ' + row.score.toFixed(2) : '');
    if (Number.isFinite(row.score)) detail.title = 'Điểm mô hình: ' + row.score.toFixed(2);
    item.append(heading, detail);
    const clipRow = group.find(entry => clips.has(entry.id));
    if (clipRow) {
      const button = document.createElement('button');
      button.className = 'clip-btn';
      button.textContent = 'Xem lại';
      button.type = 'button';
      button.addEventListener('click', () => {
        const href = clips.get(clipRow.id);
        if (!href) return;
        const dialog = $('replay');
        const player = dialog.querySelector('video');
        player.src = href;
        dialog.showModal();
        void player.play().catch(() => {});
      });
      item.append(button);
    } else if (row.kind === 'clip') {
      const note = document.createElement('small');
      note.textContent = 'Đoạn hình chỉ lưu trong bộ nhớ của phiên xem.';
      item.append(note);
    }
    if (detectionKinds.has(row.kind)) {
      const bar = document.createElement('div');
      bar.className = 'feedback-row';
      bar.setAttribute('role', 'group');
      bar.setAttribute('aria-label', 'Đánh dấu sự kiện');
      for (const [key, name] of Object.entries(feedbackNames)) {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'fb-chip';
        chip.textContent = name;
        chip.setAttribute('aria-pressed', String(row.feedback === key));
        chip.addEventListener('click', () => {
          const nextFeedback = row.feedback === key ? null : key;
          for (const entry of group) {
            journal.mark(entry.id, nextFeedback);
            if (entry.hub && hubSync) hubRequest('feedback', { id: entry.id, feedback: nextFeedback });
            publishHubEvent(entry);
          }
          renderEvents();
        });
        bar.append(chip);
      }
      item.append(bar);
    }
    return item;
  });
  renderedEvents = new Set(rows.map(row => row.id));
  $('events').replaceChildren(...items);
}

function valueForPixel(px, i) {
  return (px[i] * 54 + px[i + 1] * 183 + px[i + 2] * 19) >> 8;
}

function samplePicture() {
  const w = video.videoWidth;
  const h = video.videoHeight;
  if (!w || !h || selecting || role !== 'watch') return;
  const crop = region ?? { x: 0, y: 0, w: 1, h: 1 };
  const { width, height } = sampling;
  sampleContext.drawImage(video, crop.x * w, crop.y * h, crop.w * w, crop.h * h, 0, 0, width, height);
  const pixels = sampleContext.getImageData(0, 0, width, height).data;
  const light = new Uint8Array(width * height);
  for (let i = 0; i < light.length; i += 1) light[i] = valueForPixel(pixels, i * 4);
  const result = motion.sample(light);
  if (result.clear) {
    poorSamples = 0;
    quality = true;
  } else if (++poorSamples >= 3 && quality !== false) {
    quality = false;
    addEvent('dim');
  }
  if (result.began) addEvent('motion');
}

function clearVideo() {
  stopRelay();
  stopAnalysis();
  stopPose();
  if (frameTask !== undefined) video.cancelVideoFrameCallback(frameTask);
  frameTask = undefined;
  videoEpoch = null;
  video.srcObject = null;
  remote = null;
  motion.reset();
  crying.reset();
  crySource.reset();
  quality = null;
  poorSamples = 0;
  lastSample = 0;
  lastPoseSample = -Infinity;
  $('mute').disabled = true;
  $('analyze-audio').disabled = true;
}

function showStream(stream, epoch) {
  if (frameTask !== undefined) video.cancelVideoFrameCallback(frameTask);
  if (stream) video.srcObject = stream;
  videoEpoch = epoch;
  const tick = now => {
    if (videoEpoch !== epoch) return;
    frameTask = video.requestVideoFrameCallback(tick);
    if (document.hidden || !monitor.frame(epoch, now)) return;
    frameCount += 1;
    frameTime = new Date();
    if (now - lastSample >= 210) {
      lastSample = now;
      samplePicture();
      if (selecting || quality !== true || poorSamples) pose?.reset();
    }
    if (pose && !selecting && quality === true && !poorSamples && now - lastPoseSample >= 340) {
      lastPoseSample = now;
      void pose.sample(video, region ?? undefined);
    }
    renderStatus();
  };
  frameTask = video.requestVideoFrameCallback(tick);
  void video.play().catch(err => {
    if (err?.name !== 'AbortError') message('Trình duyệt đang chặn phát video. Bấm vào màn hình để tiếp tục.');
  });
}

function renderStatus() {
  if (!peer && !fileURL && !rtspActive) return status('idle');
  if (fileURL && video.paused && video.readyState >= 2 && !video.ended) return status('paused');
  const { state, lost, restored } = monitor.read(performance.now(), {
    waiting: !fileURL && !rtspActive && !connection && role === 'watch',
    interrupted: !networkOK || document.hidden,
  });
  if (role === 'watch' && lost) {
    motion.reset();
    crying.reset();
    sustainedCry.reset();
    crySource.reset();
    earlyCry = null;
    pose?.reset();
    addEvent('lost');
  }
  if (role === 'watch' && restored) addEvent('restored');
  status(state);
}

const keySlot = () => 'kobi-key-' + role;
function storedKey() {
  try { return sessionStorage.getItem(keySlot()) ?? ''; } catch { return ''; }
}
function rememberKey(key) {
  try { key ? sessionStorage.setItem(keySlot(), key) : sessionStorage.removeItem(keySlot()); } catch {}
}

async function hubOnline(key) {
  if (role !== 'watch' || !key || config?.localViewer) return false;
  try {
    const response = await fetch('/api/hub/sync', { headers: { Authorization: `Bearer ${key}` },
      cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(3_000) });
    return response.ok && (await response.json()).hubOnline === true;
  } catch { return false; }
}

const hubKinds = new Set(['cry', 'crySustained', 'faceLost', 'faceRecovered']);
let hubSync = null;

function hubRequest(path, body) {
  if (!hubSync) return;
  void fetch('/api/hub/' + path, {
    method: 'POST', cache: 'no-store', redirect: 'error',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${hubSync.key}` },
    body: JSON.stringify(body),
  }).catch(() => {});
}

function applyHub(sync, snapshot) {
  const state = snapshot.state;
  sync.online = snapshot.hubOnline;
  $('analyze-audio').setAttribute('aria-pressed', String(Boolean(state?.aiAudioOn)));
  $('pose').setAttribute('aria-pressed', String(Boolean(state?.aiPoseOn)));
  $('analyze-audio').disabled = $('pose').disabled = !snapshot.hubOnline;
  for (const entry of [...(snapshot.events ?? [])].reverse()) {
    if (!hubKinds.has(entry.kind)) continue;
    const seenKind = sync.seen.get(entry.id);
    if (seenKind === entry.kind && !journal.rows.some(row => row.id === entry.id)) continue;
    const row = journal.adopt(entry);
    sync.seen.set(entry.id, entry.kind);
    if (row && seenKind !== entry.kind && !sync.first && row.kind === 'crySustained' && $('cry-alert').checked) {
      announce(eventNames.crySustained + (row.source ? ' · ' + crySourceNames[row.source] : ''), { chime: true });
    }
  }
  sync.first = false;
  renderEvents();
}

function startHubSync(key) {
  stopHubSync();
  const sync = { key, first: true, online: false, timer: 0, seen: new Map() };
  hubSync = sync;
  $('inspect-ai').hidden = true;
  const tick = async () => {
    try {
      const response = await fetch('/api/hub/sync', { headers: { Authorization: `Bearer ${key}` },
        cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(3_000) });
      if (response.ok) {
        const snapshot = await response.json();
        if (hubSync === sync) applyHub(sync, snapshot);
      }
    } catch {}
    if (hubSync === sync) sync.timer = setTimeout(tick, 2_000);
  };
  void tick();
}

function stopHubSync() {
  if (!hubSync) return;
  clearTimeout(hubSync.timer);
  hubSync = null;
  $('inspect-ai').hidden = !(config.pose || config.face || config.headPose);
  $('analyze-audio').setAttribute('aria-pressed', 'false');
  $('pose').setAttribute('aria-pressed', 'false');
}

function createPeer(key, prefix) {
  return new LocalPeer(role, key, {
    prefix,
    onUnauthorized: () => rememberKey(''),
    onNetwork(ok) {
      if (role === 'watch') networkOK = ok;
      if (ok && messageOwner === 'signal') message();
      renderStatus();
    },
    onCall(call) {
      connection = call;
      $('transport').textContent = call ? 'Đang nối hình (WebRTC)' : 'Đang chờ thiết bị';
      if (role === 'source') return;
      clearVideo();
      monitor.replace(call);
      renderStatus();
    },
    onTrack(epoch, track) {
      if (role !== 'watch' || connection !== epoch) return;
      remote ??= new MediaStream();
      remote.addTrack(track);
      if (track.kind === 'video') {
        if (!hubSync && !pose) startPose();
        if (!remote.getAudioTracks().length) $('audio-state').textContent = 'Chưa có luồng âm thanh';
        showStream(remote, epoch);
        scheduleRelay();
      }
      if (track.kind === 'audio') {
        $('mute').disabled = false;
        $('analyze-audio').disabled = hubSync ? !hubSync.online : false;
        scheduleRelay();
        const syncAudio = () => {
          if (connection !== epoch || hubSync) return;
          if (track.muted || track.readyState === 'ended') {
            stopAnalysis();
            $('audio-state').textContent = 'Luồng âm thanh gián đoạn';
          }
          else if (liveAudioWanted && !analysis && !document.hidden) void toggleAnalysis();
        };
        track.addEventListener('mute', syncAudio);
        track.addEventListener('unmute', syncAudio);
        syncAudio();
      }
      track.addEventListener('ended', () => {
        if (connection === epoch && track.kind === 'audio') {
          $('mute').disabled = true;
          if (!hubSync) {
            $('analyze-audio').disabled = true;
            stopAnalysis();
          }
        }
      });
    },
    onConnection(value) {
      const labels = { connected: 'Đã nối hình (WebRTC)', failed: 'Kết nối hình gặp lỗi', disconnected: 'Kết nối hình gián đoạn' };
      $('transport').textContent = labels[value] ?? 'Đang nối hình';
    },
    onError: text => message(text, 'signal'),
  });
}

const cameraConstraints = { facingMode: { ideal: 'environment' }, width: { ideal: 1280 },
  height: { ideal: 720 }, frameRate: { ideal: 20, max: 30 } };

function watchSourceCamera(stream, token, canRecover = true) {
  const camera = stream.getVideoTracks()[0];
  const current = () => source === stream && generation === token;
  const ended = async () => {
    if (!current()) return;
    try {
      if (canRecover && !document.hidden &&
          (await navigator.permissions?.query({ name: 'camera' }))?.state === 'granted' && current()) {
        let fresh;
        for (const delay of [0, 350, 700]) {
          if (delay) await new Promise(resolve => setTimeout(resolve, delay));
          if (!current()) return;
          try {
            fresh = await navigator.mediaDevices.getUserMedia({ video: cameraConstraints, audio: false });
            break;
          } catch (err) {
            if (!['NotFoundError', 'NotReadableError', 'AbortError'].includes(err?.name) || delay === 700) throw err;
          }
        }
        const next = fresh.getVideoTracks()[0];
        if (!current()) { next.stop(); return; }
        const sender = peer?.pc?.getSenders().find(item => item.track === camera);
        stream.removeTrack(camera);
        stream.addTrack(next);
        if (sender) await sender.replaceTrack(next);
        if (!current()) return;
        showStream(stream, 'preview');
        watchSourceCamera(stream, token, false);
        return;
      }
    } catch { /* The device or permission may have disappeared. */ }
    if (!current()) return;
    await closeSession();
    if (generation === token + 1) message('Camera đã dừng. Bấm Bắt đầu phát để kết nối lại.');
  };
  if (camera.readyState === 'ended') void ended();
  else camera.addEventListener('ended', ended, { once: true });
}

async function openSession(event) {
  event.preventDefault();
  if (peer) return;
  if (typeof video.requestVideoFrameCallback !== 'function') {
    return message('Cần trình duyệt có hỗ trợ theo dõi khung video.');
  }
  const token = ++generation;
  const key = $('key').value.trim() || storedKey();
  $('key').value = '';
  $('connect').disabled = true;
  message();
  if (role === 'watch') $('camera-label').textContent = 'Camera';
  try {
    if (role === 'source') {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Cần mở trang bằng HTTPS được thiết bị tin cậy.');
      const stream = await navigator.mediaDevices.getUserMedia({ video: cameraConstraints, audio: $('microphone').checked });
      if (generation !== token) { stream.getTracks().forEach(track => track.stop()); return; }
      source = stream;
    }
    const prefix = await hubOnline(key) ? '/api/relay/' : '/api/';
    if (generation !== token) return;
    peer = createPeer(key, prefix);
    if (prefix === '/api/relay/') startHubSync(key);
    if (role === 'source') {
      monitor.replace('preview');
      showStream(source, 'preview');
    }
    renderStatus();
    await peer.start(source);
    if (generation !== token) return;
    if (key) rememberKey(key);
    if (role === 'source') try { sessionStorage.setItem('kobi-mic', $('microphone').checked ? '1' : '0'); } catch {}
    $('disconnect').disabled = false;
    if (source) watchSourceCamera(source, token);
    void holdScreen();
  } catch (error) {
    if (generation !== token) return;
    await closeSession();
    if (error.status === 401) rememberKey('');
    message(error.name === 'NotAllowedError' ? 'Thiết bị chưa cho phép dùng camera hoặc mic.' : error.message);
  }
}

let screenLock = null;
let screenPending = null;
async function holdScreen() {
  const owner = generation;
  if (!(source || rtspActive || peer) || document.hidden || (screenLock && !screenLock.released)
      || screenPending === owner || !navigator.wakeLock) return;
  screenPending = owner;
  try {
    const lock = await navigator.wakeLock.request('screen');
    if (owner !== generation || document.hidden || !(source || rtspActive || peer)) {
      return void lock.release().catch(() => {});
    }
    screenLock = lock;
    lock.addEventListener('release', () => { if (screenLock === lock) screenLock = null; });
  } catch {} finally {
    if (screenPending === owner) screenPending = null;
  }
}

async function closeSession(keepStats = false) {
  const closing = ++generation;
  screenLock?.release().catch(() => {});
  screenLock = null;
  const previousPeer = peer;
  const previousFile = fileURL;
  const previousRtspPlayer = rtspPlayer;
  const wasRtsp = rtspActive;
  autoClip?.abort();
  fileURL = null;
  rtspActive = false;
  rtspIp = null;
  rtspPlayer = null;
  resumeRtsp = null;
  peer = null;
  stopRelay();
  stopHubSync();
  if (wasRtsp) void fetch('/api/rtsp/stop', { method: 'POST', keepalive: true }).catch(() => {});
  if (config?.localViewer) hubPost('clear', {});
  if (capturing?.state === 'recording') capturing.stop();
  if (previousFile || wasRtsp) {
    video.onended = video.onerror = null;
    remote?.getTracks().forEach(track => track.stop());
    previousRtspPlayer?.stop();
    if (previousFile) {
      video.pause();
      video.removeAttribute('src');
      video.load();
      URL.revokeObjectURL(previousFile);
    }
    $('file').value = '';
  }
  source?.getTracks().forEach(track => track.stop());
  source = null;
  clearVideo();
  monitor.reset();
  networkOK = true;
  if (!keepStats) { frameTime = null; frameCount = 0; }
  connection = null;
  region = null;
  anchor = null;
  selecting = false;
  $('disconnect').disabled = true;
  $('connect').disabled = true;
  $('transport').textContent = 'Chưa kết nối';
  if (!keepStats) {
    $('codec').textContent = 'Chưa có số liệu';
    $('audio-state').textContent = 'Chưa có dữ liệu';
    $('frames').textContent = '0';
  }
  video.muted = true;
  setBtnText($('mute'), 'Bật tiếng');
  $('mute').setAttribute('aria-pressed', 'false');
  $('roi').setAttribute('aria-pressed', 'false');
  setBtnText($('roi'), 'Chọn vùng');
  $('clear-roi').hidden = true;
  viewport.classList.remove('selecting');
  renderStatus();
  await previousPeer?.stop();
  if (generation === closing) $('connect').disabled = !config;
}

function videoArea() {
  const outer = viewport.getBoundingClientRect();
  const scale = Math.min(outer.width / video.videoWidth, outer.height / video.videoHeight);
  const w = video.videoWidth * scale;
  const h = video.videoHeight * scale;
  return { x: (outer.width - w) / 2, y: (outer.height - h) / 2, w, h, outer };
}

function localPoint(event) {
  const { x, y, w, h, outer } = videoArea();
  const clamp = value => Math.max(0, Math.min(1, value));
  return { x: clamp((event.clientX - outer.left - x) / w), y: clamp((event.clientY - outer.top - y) / h) };
}

function placeRegion() {
  const box = $('region');
  box.hidden = !region || lastState !== 'live';
  if (box.hidden) return;
  const { x, y, w, h } = videoArea();
  Object.assign(box.style, {
    left: x + region.x * w + 'px', top: y + region.y * h + 'px',
    width: region.w * w + 'px', height: region.h * h + 'px',
  });
}

function resetReplay() {
  const player = $('replay').querySelector('video');
  player.pause();
  player.removeAttribute('src');
  player.load();
}

function removeClip(id) {
  const href = clips.get(id);
  const dialog = $('replay');
  if (dialog.querySelector('video').getAttribute('src') === href) {
    if (dialog.open) dialog.close();
    resetReplay();
  }
  URL.revokeObjectURL(href);
  clips.delete(id);
}

function clearClips() {
  clipScope.abort();
  clipScope = new AbortController();
  autoClip?.abort();
  lastAutoClipAt = -Infinity;
  for (const id of clips.keys()) removeClip(id);
}

function saveClip(row, blob) {
  while (clips.size >= 20) removeClip(clips.keys().next().value);
  clips.set(row.id, URL.createObjectURL(blob));
  renderEvents();
}

function recordClip(stream, options, duration, signal, updateCountdown) {
  const recorder = new MediaRecorder(stream, options);
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    let failure;
    const stop = () => { if (recorder.state === 'recording') recorder.stop(); };
    const abort = () => { chunks.length = 0; stop(); };
    recorder.ondataavailable = ({ data }) => {
      if (signal.aborted || failure || !data.size) return;
      total += data.size;
      if (total <= 2_500_000) chunks.push(data);
      else abort();
    };
    recorder.onerror = event => { failure = event.error ?? new Error('Không thể ghi đoạn hình.'); };
    recorder.onstop = () => {
      clearTimeout(timer);
      clearInterval(tick);
      signal.removeEventListener('abort', abort);
      capturing = null;
      renderStatus();
      if (failure) reject(failure);
      else resolve(signal.aborted || !chunks.length ? null : new Blob(chunks, { type: recorder.mimeType }));
    };
    recorder.start(500);
    capturing = recorder;
    const timer = setTimeout(stop, duration);
    const startedAt = performance.now();
    const tick = updateCountdown && setInterval(() => {
      updateCountdown(Math.max(1, Math.ceil((duration - (performance.now() - startedAt)) / 1000)));
    }, 250);
    signal.addEventListener('abort', abort, { once: true });
    renderStatus();
  });
}

async function beginRecord() {
  if (!remote || capturing) return;
  const position = fileURL ? video.currentTime : null;
  const recordingGeneration = generation;
  const { signal } = clipScope;
  const countdown = left => setBtnText($('record'), `Đang ghi · ${left} giây`);
  try {
    const stream = new MediaStream(remote.getVideoTracks());
    countdown(8);
    const blob = await recordClip(stream, { videoBitsPerSecond: 1_200_000 }, 8_000, signal, countdown);
    if (blob && !signal.aborted && generation === recordingGeneration) saveClip(journal.add('clip', { position }), blob);
  } catch {
    if (!signal.aborted) message('Trình duyệt không thể tạo đoạn xem lại.');
  } finally {
    setBtnText($('record'), 'Ghi 8 giây');
  }
}

async function autoCaptureEventClip(row) {
  if (fileURL || role !== 'watch' || lastState !== 'live' || !$('auto-clip')?.checked
    || autoClip || performance.now() - lastAutoClipAt < 6_000) return;
  if (!rtspActive && (!peer || !remote || typeof MediaRecorder === 'undefined' || capturing)) return;

  autoClip = new AbortController();
  const { signal } = autoClip;
  try {
    let blob;
    if (rtspActive) {
      const reply = await fetch('/api/rtsp/clip', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ postMs: 3000 }),
        signal: AbortSignal.any([signal, AbortSignal.timeout(8_000)]), cache: 'no-store', redirect: 'error',
      });
      if (!reply.ok || reply.headers.get('Content-Type') !== 'video/mp4') return;
      blob = await reply.blob();
    } else {
      blob = await recordClip(new MediaStream(remote.getTracks()), {
        mimeType: 'video/webm', videoBitsPerSecond: 900_000, audioBitsPerSecond: 64_000,
      }, 5_000, signal);
    }
    if (blob?.size && !signal.aborted && journal.rows.includes(row)) saveClip(row, blob);
  } catch {
    // An unavailable clip does not interrupt live viewing or the journal.
  } finally {
    if (!signal.aborted) lastAutoClipAt = performance.now();
    autoClip = null;
  }
}

function audioEngineLabel() {
  if (config?.beats) return config.beatsModel === 'sslam-int8' ? 'SSLAM INT8 + YAMNet' : 'BEATs + YAMNet';
  return config?.cry ? 'YAMNet' : 'Chưa cài mô hình';
}

function stopAnalysis() {
  sustainedCry.reset();
  earlyCry = null;
  analysis?.close();
  analysis = null;
  lastYamnetScore = lastSslamScore = null;
  renderInspectionHud();
  crying.reset();
  setBtnText($('analyze-audio'), 'Nghe khóc');
  $('analyze-audio').setAttribute('aria-pressed', 'false');
  if (remote?.getAudioTracks().length) $('audio-state').textContent = 'Đã tạm dừng';
}

async function toggleAnalysis() {
  if (analysis) return stopAnalysis();
  const track = remote?.getAudioTracks()[0];
  if (!track || (!peer && !fileURL && !rtspActive) || !config.cry) return;
  let next;
  try {
    next = new CryAudio(peer ?? (rtspActive ? rtspScorer : fileScorer), track, {
      score(score) {
        lastYamnetScore = score;
        renderInspectionHud();
        if (!Number.isFinite(score)) earlyCry = null;
        if (crying.sample(score) && !sustainedCry.active) {
          const clock = fileURL ? video.currentTime * 1000 : performance.now();
          earlyCry = addEvent('cry', score, fileURL ? video.currentTime : null, crySource.attribute(clock));
          earlyCryAt = fileURL ? video.currentTime : performance.now() / 1000;
        }
      },
      confirm: config.beats ? score => {
        if (config.beatsModel === 'sslam-int8') {
          lastSslamScore = score;
          renderInspectionHud();
        }
        if (!sustainedCry.sample(score)) return;
        const at = fileURL ? video.currentTime : performance.now() / 1000;
        const crySrc = crySource.attribute(fileURL ? video.currentTime * 1000 : performance.now());
        if (earlyCry && journal.rows.includes(earlyCry) && (crying.active || at - earlyCryAt <= 4)) {
          earlyCry.kind = 'crySustained';
          earlyCry.score = score;
          earlyCry.source = crySrc;
          if (fileURL) earlyCry.confirmed_s = at;
          journal.persist();
          const first = fileURL && review?.events.findLast(e => e.kind === 'cry' && e.seconds === Math.round(earlyCry.position * 1000) / 1000);
          if (first) Object.assign(first, { kind: 'crySustained', score, confirmed_s: at, cry_source: crySrc });
          publishHubEvent(earlyCry);
          renderEvents();
        } else addEvent('crySustained', score, fileURL ? video.currentTime : null, crySrc);
        earlyCry = null;
        if ($('cry-alert').checked) announce(eventNames.crySustained + ' · ' + crySourceNames[crySrc], { chime: true });
      } : null,
      confirmError() {
        lastSslamScore = null;
        renderInspectionHud();
        sustainedCry.reset();
        $('audio-state').textContent = 'YAMNet (dự phòng)';
        message('Bộ lọc phòng ồn tạm nghỉ. KoBi vẫn đang nghe tiếng khóc.');
      },
      error(error) {
        if (analysis === next) {
          stopAnalysis();
          message(error.message);
        }
      },
    });
    analysis = next;
    await next.start();
    if (analysis !== next) return;
    $('audio-state').textContent = audioEngineLabel();
    setBtnText($('analyze-audio'), 'Đang nghe khóc');
    $('analyze-audio').setAttribute('aria-pressed', 'true');
  } catch (error) {
    if (analysis === next || !next) {
      stopAnalysis();
      message(error.message);
    }
  }
}

function renderInspectionHud() {
  const hud = $('ai-hud');
  hud.hidden = !inspectAi || !pose || role !== 'watch' || lastState !== 'live';
  if (hud.hidden) return;
  const stats = poseTelemetry;
  const timed = (count, label, ms) => ms == null ? '—' : `${count} ${label} (${ms} ms)`;
  const visual = [];
  if (config.face) visual.push(`YuNet: ${timed(stats?.faceCount, 'mặt', stats?.faceMs)}`);
  if (config.pose) visual.push(`MoveNet: ${timed(stats?.poseJoints, 'khớp', stats?.poseMs)}`);
  if (config.headPose) {
    visual.push(`HFHPE: ${timed(stats?.headTracks, 'đầu', stats?.headMs)}`);
    if (stats?.headMs != null) visual.push(`${stats.bodyTracks} thân`);
    if (stats?.heads.length) visual.push('ID đầu: ' + stats.heads.map(({ id }) => `#${id}`).join(' '));
    if (stats?.derotatedFaces > 0) visual.push(`Mặt xoay: ${stats.derotatedFaces}`);
    if (stats?.pinnedHeadId != null) {
      const direction = stats.pinnedDirection ? `: ${stats.pinnedDirection}` : '';
      visual.push(`★ Khóa #${stats.pinnedHeadId}${direction}`);
    } else if (stats?.headTracks >= 2) visual.push('Chạm vào đầu để khóa');
  }
  const audio = [];
  if (config.cry) audio.push(`YAMNet: ${Number.isFinite(lastYamnetScore) ? lastYamnetScore.toFixed(2) : '—'}`);
  if (config.beatsModel === 'sslam-int8') audio.push(`SSLAM: ${Number.isFinite(lastSslamScore) ? lastSslamScore.toFixed(2) : '—'}`);
  const text = [visual.join(' · '), audio.join(' · ')].filter(Boolean).join('\n');
  if (hud.textContent !== text) hud.textContent = text;
}

function stopPose() {
  pose?.close();
  pose = null;
  poseTelemetry = null;
  $('inspect-ai').setAttribute('aria-pressed', 'false');
  renderInspectionHud();
  crySource.reset();
  $('pose').setAttribute('aria-pressed', 'false');
}

function startPose() {
  if (!config.pose && !(inspectAi && (config.face || config.headPose))) return;
  pose = new VideoPose($('pose-overlay'), () => {
    stopPose();
    message('Bộ phân tích hình ảnh chưa sẵn sàng.');
  }, (kind, seconds) => addEvent(kind, null, fileURL ? seconds : null), config.face, peer ?? (rtspActive ? rtspScorer : fileScorer), config.pose ? obs => {
    crySource.observe({
      now: fileURL ? obs.seconds * 1000 : performance.now(),
      clear: quality === true && !poorSamples,
      faces: obs.faces,
      torso: obs.torso,
      faceVisible: obs.faceVisible,
      motionRatio: motion.ratio,
    });
  } : null, {
    usePose: Boolean(config.pose), useHeadPose: config.headPose,
    onTelemetry(stats) {
      poseTelemetry = stats;
      renderInspectionHud();
    },
  });
  pose.setInspect(inspectAi);
  $('inspect-ai').setAttribute('aria-pressed', String(inspectAi));
  $('pose').setAttribute('aria-pressed', String(Boolean(config.pose)));
  renderInspectionHud();
}

function setInspection(enabled) {
  inspectAi = enabled;
  try { localStorage.setItem('kobi-inspect-ai', enabled ? '1' : '0'); } catch {}
  if (enabled && !pose) startPose();
  else if (!enabled && !config.pose) stopPose();
  else pose?.setInspect(enabled);
  poseTelemetry = null;
  $('inspect-ai').setAttribute('aria-pressed', String(enabled && Boolean(pose)));
  renderInspectionHud();
}

function togglePose() {
  if (!pose) return startPose();
  if (inspectAi) setInspection(false);
  stopPose();
}

$('pose').addEventListener('click', () => {
  if (hubSync) return hubRequest('command', { action: 'togglePose' });
  togglePose();
});
$('inspect-ai').addEventListener('click', () => {
  if (role === 'watch' && lastState === 'live' && !$('inspect-ai').hidden) setInspection(!inspectAi || !pose);
});

function formatPosition(seconds) {
  return [Math.floor(seconds / 60), Math.floor(seconds % 60).toString().padStart(2, '0')].join(':');
}

const fileScorer = {
  async score(pcm, signal) { return (await this.request('audio', pcm, signal))?.score ?? null; },
  async confirm(pcm, signal) { return (await this.request('beats', pcm, signal))?.score ?? null; },
  async request(kind, pcm, signal) {
    const reply = await fetch('/api/file-' + kind, {
      method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: pcm,
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]), redirect: 'error',
    });
    if (reply.status === 429 || (kind === 'head' && reply.status === 404)) return null;
    if (!reply.ok) throw new Error('Bộ phân tích âm thanh chưa sẵn sàng.');
    return reply.json();
  },
};

const rtspScorer = {
  async score(pcm, signal) { return (await this.request('audio', pcm, signal))?.score ?? null; },
  async confirm(pcm, signal) { return (await this.request('beats', pcm, signal))?.score ?? null; },
  async request(kind, pcm, signal) {
    const reply = await fetch('/api/rtsp-' + kind, {
      method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: pcm,
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]), redirect: 'error',
    });
    if (reply.status === 429 || reply.status === 404) return null;
    if (!reply.ok) throw new Error('Bộ phân tích chưa sẵn sàng.');
    return reply.json();
  },
};

async function openRtsp(event) {
  event.preventDefault();
  if (!config?.rtsp) return;
  const ip = $('rtsp-ip').value.trim();
  const user = $('rtsp-user').value.trim() || 'admin';
  const password = $('rtsp-pass').value;
  if (!ip) return message('Nhập địa chỉ IP camera (vd: 192.168.1.18).');
  await closeSession();
  const current = ++generation;
  $('rtsp-connect').disabled = true;
  $('connect').disabled = true;
  message();
  try {
    const acceptHevc = Boolean(window.MediaSource?.isTypeSupported?.('video/mp4; codecs="hvc1.1.6.L120.90, mp4a.40.2"'));
    const res = await fetch('/api/rtsp/start', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ip, port: 554, user, password, acceptHevc }),
      redirect: 'error',
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || 'Không kết nối được Camera IP.');
    if (generation !== current) return;
    $('rtsp-pass').value = '';
    try { localStorage.setItem('kobi-rtsp-ip', ip); localStorage.setItem('kobi-rtsp-user', user); } catch {}
    rtspActive = true;
    void holdScreen();
    rtspIp = ip;
    try { region = validRoi(JSON.parse(localStorage.getItem('kobi-rtsp-roi:' + ip))); } catch {}
    if (region) setBtnText($('roi'), 'Đổi vùng');
    $('camera-label').textContent = `Camera IP · ${ip}`;
    $('transport').textContent = `RTSP (${data.video}${data.audio ? ' · ' + data.audio : ''})`;
    $('disconnect').disabled = false;
    monitor.replace('rtsp-' + current);
    const onRtspError = () => {
      if (generation !== current) return;
      const closing = closeSession();
      const closedGeneration = generation;
      void closing.then(() => {
        if (generation === closedGeneration) message('Luồng Camera IP bị ngắt. Bấm Kết nối Camera IP để nối lại.');
      });
    };
    video.onended = video.onerror = onRtspError;
    const attachRtspTracks = () => {
      if (generation !== current || !rtspActive) return;
      if (!pose) startPose();
      showStream(null, 'rtsp-' + current);
      if (!remote) {
        remote = video.captureStream?.();
        const bindRtspAudio = () => {
          if (generation !== current || !rtspActive) return;
          const hasAudio = Boolean(remote?.getAudioTracks().length);
          $('mute').disabled = !hasAudio;
          $('analyze-audio').disabled = !hasAudio;
          $('audio-state').textContent = hasAudio ? audioEngineLabel() : 'Không có luồng âm thanh';
          if (hasAudio && config.cry && liveAudioWanted && !analysis && !document.hidden) void toggleAnalysis();
        };
        bindRtspAudio();
        remote?.addEventListener?.('addtrack', () => { bindRtspAudio(); scheduleRelay(); });
      }
      scheduleRelay();
      publishHubState();
    };
    let playPending = false;
    resumeRtsp = async () => {
      if (generation !== current || playPending) return;
      playPending = true;
      try {
        await video.play();
        if (generation !== current || !rtspActive) return;
        message();
        attachRtspTracks();
      } catch (playErr) {
        if (generation !== current || !rtspActive) return;
        if (playErr?.name === 'AbortError' || playErr?.name === 'NotAllowedError') {
          message('Giữ tab KoBi mở (hoặc bấm vào khung hình) để trình duyệt phát Camera IP.');
        } else {
          onRtspError();
        }
      } finally {
        playPending = false;
      }
    };
    rtspPlayer = new RtspMsePlayer(video, '/api/rtsp/stream', data.mime);
    void rtspPlayer.start().catch(onRtspError);
    await resumeRtsp();
  } catch (err) {
    if (generation !== current) return;
    await closeSession();
    message(err.message || 'Không kết nối được Camera IP.');
  } finally {
    $('rtsp-connect').disabled = false;
    if (!rtspActive && !peer) $('connect').disabled = false;
  }
}

async function openFile(file) {
  if (!file || !config?.localFiles) return;
  await closeSession();
  const current = ++generation;
  fileResult = '';
  message();
  fileURL = URL.createObjectURL(file);
  review = { schema: 1, duration_s: null, events: [] };
  $('export-marks').hidden = true;
  resumeAnalysis = false;
  video.src = fileURL;
  video.playbackRate = 1;
  $('camera-label').textContent = file.name;
  $('transport').textContent = 'Tệp trên máy · 1×';
  $('disconnect').disabled = false;
  monitor.replace(current);
  const finish = async (label, problem) => {
    if (current !== generation) return;
    fileResult = label;
    await closeSession(label === 'Đã phát hết');
    if (problem) message(problem);
  };
  video.onended = () => void finish('Đã phát hết');
  video.onerror = () => void finish('Lỗi video', 'Trình duyệt chưa đọc được tệp này.');
  try {
    if (typeof video.requestVideoFrameCallback !== 'function') throw new Error('Cần Chrome hoặc Edge để theo dõi khung video.');
    await video.play();
    if (generation !== current) return;
    if (!video.videoWidth) throw new Error('Tệp cần có hình ảnh.');
    startPose();
    showStream(null, current);
    remote = video.captureStream?.();
    const audio = Boolean(remote?.getAudioTracks().length);
    $('mute').disabled = !audio;
    $('analyze-audio').disabled = !audio;
    $('audio-state').textContent = audio ? audioEngineLabel() : 'Không có luồng âm thanh';
    if (audio && config.cry) await toggleAnalysis();
    else if (audio) message('Mô hình tiếng khóc chưa được cài trên máy.');
  } catch (error) {
    await finish('Lỗi video', error.message);
  }
}

let resumeAnalysis = false;
function pauseFile() {
  if (!fileURL || video.paused) return;
  video.pause();
  pose?.reset();
  crySource.reset();
  resumeAnalysis = Boolean(analysis);
  stopAnalysis();
  motion.reset();
  renderStatus();
}
$('file-pause').addEventListener('click', async () => {
  if (!fileURL) return;
  if (!video.paused) return pauseFile();
  const id = generation;
  try {
    monitor.reset();
    monitor.replace(id);
    await video.play();
    if (id === generation && resumeAnalysis) await toggleAnalysis();
  } catch { message('Trình duyệt chưa thể tiếp tục phát.'); }
});
$('file').addEventListener('change', () => void openFile($('file').files[0]));
$('choose-file').addEventListener('click', () => $('file').click());
for (const [key, title] of Object.entries(observerLabels)) $('observation').add(new Option(title, key));
$('mark-observation').addEventListener('click', () => {
  if (!fileURL || $('mark-observation').disabled) return;
  addEvent($('observation').value);
});
function downloadJson(data, filename) {
  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$('export-marks').addEventListener('click', () => {
  if (!review?.events.length) return;
  downloadJson(review, 'KoBi-nhat-ky-video.json');
});

for (const [kind, label] of Object.entries(eventNames)) $('filter').append(new Option(label, kind));
$(role + '-nav').setAttribute('aria-current', 'page');
$('connect-form').addEventListener('submit', openSession);
$('rtsp-form').addEventListener('submit', openRtsp);
try {
  const savedIp = localStorage.getItem('kobi-rtsp-ip');
  const savedUser = localStorage.getItem('kobi-rtsp-user');
  if (savedIp) $('rtsp-ip').value = savedIp;
  if (savedUser) $('rtsp-user').value = savedUser;
} catch {}
$('disconnect').addEventListener('click', () => { void closeSession(); });
$('filter').addEventListener('change', renderEvents);
$('day').addEventListener('change', renderEvents);
$('export-journal').addEventListener('click', () => {
  const rows = filteredJournalRows();
  if (!rows.length) return;
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  const date = `${now.getFullYear()}-${month}-${day}`;
  const events = rows.map(row => ({
    id: row.id, at: row.at, kind: row.kind,
    position: Number.isFinite(row.position) ? row.position : null,
    score: Number.isFinite(row.score) ? row.score : null,
    feedback: typeof row.feedback === 'string' && Object.hasOwn(feedbackNames, row.feedback) ? row.feedback : null,
    ...(typeof row.source === 'string' && Object.hasOwn(crySourceNames, row.source) ? { source: row.source } : {}),
    ...(row.hub === true ? { hub: true } : {}),
  }));
  const data = { schema: 1, exportedAt: now.toISOString(), summary: summarizeEvents(rows), events };
  downloadJson(data, `KoBi-nhat-ky-${date}.json`);
});
const nekoStatusLabels = { ok: 'Ổn định', warn: 'Cần kiểm tra', attention: 'Cần chú ý' };
function renderNekoReport(report) {
  const box = $('neko-report');
  if (!box) return;
  box.replaceChildren();
  if (!report) { box.hidden = true; return; }
  const head = document.createElement('div');
  head.className = 'neko-report-head';
  const badge = document.createElement('span');
  badge.className = 'neko-badge';
  badge.dataset.status = report.status || 'ok';
  badge.textContent = nekoStatusLabels[report.status] || 'Nhận định';
  const meta = document.createElement('span');
  meta.className = 'neko-meta';
  const sec = Number.isFinite(report.elapsedMs) ? `${(report.elapsedMs / 1000).toFixed(1)}s` : '';
  meta.textContent = report.source === 'neko-core'
    ? `Neko Core${report.version ? ' ' + report.version : ''}${sec ? ' · ' + sec : ''}`
    : `Tóm tắt cục bộ${sec ? ' · ' + sec : ''}`;
  head.append(badge, meta);
  box.append(head);
  if (report.headline) {
    const h = document.createElement('p');
    h.className = 'neko-headline';
    h.textContent = report.headline;
    box.append(h);
  }
  if (report.summary) {
    const s = document.createElement('p');
    s.className = 'neko-summary';
    s.textContent = report.summary;
    box.append(s);
  }
  const addList = (title, items) => {
    if (!Array.isArray(items) || !items.length) return;
    const ul = document.createElement('ul');
    ul.className = 'neko-list';
    for (const item of items) {
      const li = document.createElement('li');
      const b = document.createElement('b');
      b.textContent = title + ': ';
      li.append(b, document.createTextNode(String(item)));
      ul.append(li);
    }
    box.append(ul);
  };
  addList('Hệ thống', report.systemIssues);
  addList('Gợi ý', report.recommendations);
  const foot = document.createElement('div');
  foot.className = 'neko-foot';
  const note = document.createElement('span');
  note.textContent = 'Chỉ phân tích số liệu · Không gửi hình/tiếng';
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'neko-close';
  close.textContent = 'Ẩn';
  close.addEventListener('click', () => { box.hidden = true; });
  foot.append(note, close);
  box.append(foot);
  box.hidden = false;
}
$('neko-analyze')?.addEventListener('click', async () => {
  const btn = $('neko-analyze');
  if (!btn || btn.disabled) return;
  const rows = filteredJournalRows();
  const events = rows.slice(0, 120).map(row => ({
    at: row.at,
    kind: row.kind,
    score: Number.isFinite(row.score) ? row.score : null,
    feedback: typeof row.feedback === 'string' && Object.hasOwn(feedbackNames, row.feedback) ? row.feedback : null,
    ...(typeof row.source === 'string' && Object.hasOwn(crySourceNames, row.source) ? { source: row.source } : {}),
  }));
  btn.disabled = true;
  btn.textContent = 'Đang nhận định…';
  try {
    const response = await fetch('/api/neko/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        summary: summarizeEvents(rows),
        events,
        client: {
          feedState: lastState || 'idle',
          transport: $('transport')?.textContent || 'unknown',
          roiActive: Boolean(region),
          aiAudioOn: $('analyze-audio')?.getAttribute('aria-pressed') === 'true',
          aiPoseOn: $('pose')?.getAttribute('aria-pressed') === 'true',
          inspectAiOn: inspectAi,
        },
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Không chạy được nhận định Neko Core.');
    renderNekoReport(data);
  } catch (error) {
    renderNekoReport({
      status: 'warn',
      source: 'local-fallback',
      headline: 'Chưa nhận được phản hồi từ Neko Core',
      summary: error?.message || 'Vui lòng thử lại sau vài giây.',
      systemIssues: [],
      recommendations: [],
    });
  } finally {
    btn.disabled = false;
    btn.textContent = 'Nhận định Neko';
  }
});
$('filter-toggle').addEventListener('click', () => {
  const open = $('filter-bar').hidden;
  $('filter-bar').hidden = !open;
  $('filter-toggle').setAttribute('aria-expanded', String(open));
});
function resetClearConfirm() {
  clearArmedUntil = 0;
  clearTimeout(clearTimer);
  $('clear').textContent = 'Xóa nhật ký';
  $('clear').classList.remove('confirming');
}
$('clear').addEventListener('click', () => {
  if (Date.now() > clearArmedUntil) {
    clearArmedUntil = Date.now() + 4_000;
    $('clear').textContent = 'Bấm lần nữa để xóa?';
    $('clear').classList.add('confirming');
    clearTimeout(clearTimer);
    clearTimer = setTimeout(resetClearConfirm, 4_000);
    return;
  }
  resetClearConfirm();
  journal.clear();
  if (review) review.events.length = 0;
  $('export-marks').hidden = true;
  clearClips();
  renderEvents();
});
$('mute').addEventListener('click', () => {
  video.muted = !video.muted;
  setBtnText($('mute'), video.muted ? 'Bật tiếng' : 'Tắt tiếng');
  $('mute').setAttribute('aria-pressed', String(!video.muted));
  void video.play().catch(() => {});
});
$('record').addEventListener('click', beginRecord);
function toggleAudioAnalysis() {
  if (peer || rtspActive) liveAudioWanted = !analysis;
  void toggleAnalysis();
}
$('analyze-audio').addEventListener('click', () => {
  if (hubSync) return hubRequest('command', { action: 'toggleAudio' });
  toggleAudioAnalysis();
});
$('fullscreen').addEventListener('click', async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (viewport.requestFullscreen) await viewport.requestFullscreen();
    else if (lastState === 'live' && video.webkitEnterFullscreen) video.webkitEnterFullscreen();
    else announce('Thiết bị chưa hỗ trợ toàn màn hình.');
  } catch { announce('Thiết bị chưa mở được toàn màn hình.'); }
});
$('replay').addEventListener('close', () => { if (!$('replay').open) resetReplay(); });
viewport.addEventListener('click', event => {
  if (!selecting && inspectAi && pose && lastState === 'live') {
    const pt = localPoint(event);
    if (pose.togglePinAt(pt.x, pt.y, region ?? undefined)) return;
  }
  if (rtspActive) void resumeRtsp?.();
  else if (video.srcObject) void video.play().catch(() => {});
  else if (config?.localFiles && lastState === 'idle') $('file').click();
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && rtspActive && video.paused) void resumeRtsp?.();
});
viewport.addEventListener('dragover', event => {
  if (!config?.localFiles) return;
  event.preventDefault();
  viewport.classList.add('dragover');
});
viewport.addEventListener('dragleave', () => viewport.classList.remove('dragover'));
viewport.addEventListener('drop', event => {
  if (!config?.localFiles) return;
  event.preventDefault();
  viewport.classList.remove('dragover');
  const dropped = event.dataTransfer?.files?.[0];
  if (dropped) void openFile(dropped);
});
function saveRtspRegion() {
  if (!rtspActive || !rtspIp) return;
  const key = 'kobi-rtsp-roi:' + rtspIp;
  try {
    if (region) localStorage.setItem(key, JSON.stringify(region));
    else localStorage.removeItem(key);
  } catch {}
}
$('roi').addEventListener('click', () => {
  selecting = !selecting;
  anchor = null;
  pose?.reset();
  crySource.reset();
  region = null;
  if (!selecting) saveRtspRegion();
  setBtnText($('roi'), selecting ? 'Hủy chọn' : 'Chọn vùng');
  $('roi').setAttribute('aria-pressed', String(selecting));
  $('clear-roi').hidden = true;
  viewport.classList.toggle('selecting', selecting);
  if (selecting) announce('Kéo trên hình để chọn vùng theo dõi.');
  placeRegion();
});
$('clear-roi').addEventListener('click', () => {
  region = null;
  anchor = null;
  selecting = false;
  saveRtspRegion();
  pose?.reset();
  crySource.reset();
  motion.reset();
  viewport.classList.remove('selecting');
  setBtnText($('roi'), 'Chọn vùng');
  $('roi').setAttribute('aria-pressed', 'false');
  $('clear-roi').hidden = true;
  placeRegion();
});
viewport.addEventListener('pointerdown', event => {
  if (!selecting || lastState !== 'live' || !video.videoWidth) return;
  anchor = localPoint(event);
  viewport.setPointerCapture(event.pointerId);
});
viewport.addEventListener('pointermove', event => {
  if (!anchor || !selecting) return;
  const end = localPoint(event);
  region = { x: Math.min(anchor.x, end.x), y: Math.min(anchor.y, end.y), w: Math.abs(anchor.x - end.x), h: Math.abs(anchor.y - end.y) };
  placeRegion();
});
function endSelection(event) {
  if (!anchor) return;
  anchor = null;
  region = event.type === 'pointercancel' ? null : validRoi(region);
  saveRtspRegion();
  selecting = false;
  motion.reset();
  viewport.classList.remove('selecting');
  setBtnText($('roi'), region ? 'Đổi vùng' : 'Chọn vùng');
  if (region) { clearTimeout(toastTimer); $('toast').hidden = true; }
  $('roi').setAttribute('aria-pressed', 'false');
  $('clear-roi').hidden = !region;
  placeRegion();
}

// Theme, Settings, Guide, Preferences & Keyboard Shortcuts
function applyTheme(theme) {
  const dark = theme === 'dark';
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', getComputedStyle(document.documentElement).getPropertyValue('--paper').trim());
  $('theme-toggle').setAttribute('aria-pressed', String(dark));
  setBtnText($('theme-toggle'), dark ? 'Sáng' : 'Đêm');
  if ($('night-check')) $('night-check').checked = dark;
  try { localStorage.setItem('kobi-theme', dark ? 'dark' : 'light'); } catch {}
}
let savedTheme = 'light';
try {
  if (localStorage.getItem('kobi-theme') === 'dark') savedTheme = 'dark';
} catch {}
applyTheme(savedTheme);
$('theme-toggle').addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
$('night-check').addEventListener('change', () => applyTheme($('night-check').checked ? 'dark' : 'light'));
try {
  $('chime-alert').checked = localStorage.getItem('kobi-chime') === '1';
  $('show-scores').checked = localStorage.getItem('kobi-show-scores') === '1';
  $('auto-clip').checked = localStorage.getItem('kobi-auto-clip') !== '0';
} catch {}
$('chime-alert').addEventListener('change', () => { try { localStorage.setItem('kobi-chime', $('chime-alert').checked ? '1' : '0'); } catch {} });
$('auto-clip').addEventListener('change', () => {
  const { checked } = $('auto-clip');
  if (!checked) autoClip?.abort();
  try { localStorage.setItem('kobi-auto-clip', checked ? '1' : '0'); } catch {}
});
$('show-scores').addEventListener('change', () => {
  try { localStorage.setItem('kobi-show-scores', $('show-scores').checked ? '1' : '0'); } catch {}
  renderEvents();
});
for (const [btnId, dlgId] of [['settings-btn', 'settings-dialog'], ['guide-btn', 'guide-dialog']]) {
  $(btnId).addEventListener('click', () => $(dlgId).showModal());
  $(dlgId).addEventListener('click', event => { if (event.target === $(dlgId)) $(dlgId).close(); });
}

let pairingInfo = null;
let pairRole = 'source';
function renderPairDialog() {
  if (!pairingInfo) return;
  const isSource = pairRole === 'source';
  $('pair-source-tab').setAttribute('aria-selected', String(isSource));
  $('pair-watch-tab').setAttribute('aria-selected', String(!isSource));
  const path = isSource ? 'capture' : '';
  const fp = pairingInfo.certFingerprint ? `?fp=${pairingInfo.certFingerprint}` : '';
  const token = isSource ? pairingInfo.sourceKey : pairingInfo.watchKey;
  const qrPayload = `${pairingInfo.lanUrl}${path}${fp}#k=${encodeURIComponent(token)}`;
  $('pair-qr').innerHTML = qrSvg(qrPayload);
  $('pair-url').textContent = `${pairingInfo.lanUrl}${path}`;
  $('pair-desc').textContent = isSource
    ? 'Quét bằng app KoBi hoặc camera điện thoại.'
    : 'Quét bằng app KoBi hoặc Safari.';
  const hasSetup = Boolean(pairingInfo.setupUrl);
  $('pair-cert-box').hidden = !hasSetup;
  if (hasSetup && !$('setup-qr').innerHTML) {
    $('setup-qr').innerHTML = qrSvg(pairingInfo.setupUrl);
    $('setup-url').textContent = pairingInfo.setupUrl;
  }
}
$('pair-source-tab').addEventListener('click', () => { pairRole = 'source'; renderPairDialog(); });
$('pair-watch-tab').addEventListener('click', () => { pairRole = 'watch'; renderPairDialog(); });
$('pair-dialog').addEventListener('click', event => { if (event.target === $('pair-dialog')) $('pair-dialog').close(); });
$('pair-btn').addEventListener('click', async () => {
  try {
    if (!pairingInfo) {
      const r = await fetch('/api/pairing', { cache: 'no-store' });
      if (!r.ok) throw new Error();
      pairingInfo = await r.json();
    }
    renderPairDialog();
    $('pair-dialog').showModal();
  } catch {
    message('Chưa lấy được mã QR ghép nối.');
  }
});

// Consume pairing key passed via URL fragment (#k=...) and strip it from the address bar immediately.
let pairedFromQR = false;
{
  const hashParams = new URLSearchParams(location.hash.replace(/^#/, ''));
  const qrKey = hashParams.get('k');
  if (qrKey || location.search) {
    try { history.replaceState(null, '', location.pathname); } catch {}
  }
  if (qrKey && /^[A-Za-z0-9_-]{43,86}$/.test(qrKey)) {
    $('key').value = qrKey;
    if (role === 'source') $('microphone').checked = true;
    pairedFromQR = true;
  } else if (role === 'source' && storedKey()) {
    try { $('microphone').checked = sessionStorage.getItem('kobi-mic') === '1'; } catch {}
  }
}
document.addEventListener('keydown', event => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const tag = document.activeElement?.tagName;
  if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || document.querySelector('dialog[open]')) return;
  const key = event.key.toLowerCase();
  if (event.code === 'Space' && fileURL && !$('file-pause').hidden) { event.preventDefault(); $('file-pause').click(); }
  else if (key === 'm' && !$('mute').disabled && !$('mute').hidden) $('mute').click();
  else if (key === 'f') $('fullscreen').click();
  else if (key === 'n') $('theme-toggle').click();
});
viewport.addEventListener('pointerup', endSelection);
viewport.addEventListener('pointercancel', endSelection);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    if (fileURL) pauseFile();
    else if (!hubSync) stopAnalysis();
  } else void holdScreen();
  if (!document.hidden && !hubSync && (peer || rtspActive) && liveAudioWanted && !analysis
      && remote?.getAudioTracks().some(t => t.readyState === 'live' && !t.muted)) void toggleAnalysis();
  renderStatus();
});
window.addEventListener('pagehide', event => {
  clearClips();
  if (event.persisted) renderEvents();
  void closeSession();
});
setInterval(renderStatus, 250);
setInterval(async () => {
  if (!config?.localViewer || (!peer && !rtspActive)) return;
  publishHubState();
  try {
    const r = await fetch(`/api/hub/commands?since=${hubCmdSeq}`, { cache: 'no-store' });
    if (!r.ok) return;
    const data = await r.json();
    if (Number.isFinite(data.seq)) hubCmdSeq = Math.max(hubCmdSeq, data.seq);
    for (const cmd of data.commands ?? []) {
      if (cmd.action === 'feedback' && cmd.id) {
        journal.mark(cmd.id, cmd.feedback ?? null);
        renderEvents();
      } else if (cmd.action === 'toggleAudio' && config.cry) {
        toggleAudioAnalysis();
      } else if (cmd.action === 'togglePose' && config.pose) {
        togglePose();
      }
    }
  } catch { /* Hub command polling must never disrupt monitoring. */ }
}, 1_000);
setInterval(async () => {
  $('frames').textContent = frameCount.toLocaleString('vi-VN');
  if (fileURL) {
    const q = video.getVideoPlaybackQuality?.();
    if (q) $('codec').textContent = [q.totalVideoFrames, q.droppedVideoFrames].join(' / ');
  }
  const rtc = peer?.pc;
  if (!rtc) return;
  try {
    const stats = await rtc.getStats();
    if (rtc !== peer?.pc) return;
    const row = [...stats.values()].find(x => x.type === 'inbound-rtp' && x.kind === 'video');
    if (row) $('codec').textContent = [row.framesDecoded ?? '—', row.framesDropped ?? '—'].join(' / ');
  } catch { /* The current connection may close between reads. */ }
}, 1_000);
if (role === 'source') {
  $('title').textContent = 'Nguồn camera';
  $('page-description').textContent = 'Đặt thiết bị ở vị trí cố định và giữ trang này mở.';
  $('journal').hidden = true;
  $('settings-alerts').hidden = true;
  $('settings-advanced').hidden = true;
  $('camera-label').textContent = 'Xem trước trên thiết bị';
  $('mute').hidden = $('roi').hidden = $('record').hidden = true;
}
renderEvents();
status('idle');
try {
  const response = await fetch('/api/config', { cache: 'no-store' });
  if (!response.ok) throw new Error();
  config = await response.json();
  if (Number.isFinite(config.cryConfirmThreshold)) sustainedCry.enter = config.cryConfirmThreshold;
  if (Number.isFinite(config.cryConfirmExit)) sustainedCry.exit = config.cryConfirmExit;
  $('connect').disabled = false;
  $('key-label').hidden = config.localFiles || config.localViewer;
  $('microphone-label').hidden = config.localFiles || role === 'watch';
  $('analyze-audio').hidden = role !== 'watch' || !config.cry;
  $('cry-alert-label').hidden = role !== 'watch' || !config.beats;
  $('pose').hidden = role !== 'watch' || !config.pose;
  $('inspect-ai').hidden = role !== 'watch' || !(config.pose || config.face || config.headPose);
  if (config.localFiles) {
    if (role === 'source') location.replace('/');
    $('title').textContent = 'Phân tích video';
    $('page-description').textContent = 'Xem lại, ghi mốc và giữ dữ liệu trên máy này.';
    $('connect-title').textContent = 'Video trên máy';
    $('connect-form').hidden = true;
    $('file-controls').hidden = false;
    $('review').hidden = false;
    $('cry-alert-label').hidden = !config.beats;
    $('pose').hidden = !config.pose;
    document.querySelector('nav').hidden = true;
    $('local-note-text').textContent = 'Trên máy này';
    $('connect-hint').textContent = 'Phát và phân tích ngay trên máy này.';
    $('disconnect').textContent = 'Dừng';
    $('camera-label').textContent = 'Video';
    status('idle');
  } else {
    if (config.localViewer) {
      if (role === 'source') location.replace('/');
      document.querySelector('nav').hidden = true;
      $('pair-btn').hidden = !config.hasPairing;
      $('rtsp-box').hidden = !config.rtsp;
      if ($('neko-analyze')) $('neko-analyze').hidden = !config.neko;
    }
    $('connect').textContent = role === 'source' ? 'Bắt đầu phát' : 'Kết nối';
    $('connect-hint').textContent = config.localViewer
      ? (config.hasPairing ? 'Bấm Kết nối, rồi Ghép máy để quét QR.' : 'Bấm Kết nối, rồi mở nguồn camera.')
      : pairedFromQR || storedKey()
        ? 'Đã nhận khóa từ mã QR.'
        : role === 'source' ? 'Nhập khóa phát.' : 'Nhập khóa xem.';
  }
} catch {
  message('Không đọc được cấu hình máy chủ.');
}

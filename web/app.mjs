import { EventJournal, crySourceNames, eventNames, feedbackNames, observerLabels } from './events.mjs';
import { VideoPose } from './pose.mjs';
import { CryAudio } from './cry-audio.mjs';
import { CryEpisodes, CrySourceAttribution, LiveMonitor, MotionDetector, SustainedCry } from './monitor.mjs';
import { LocalPeer } from './peer.mjs';

const $ = id => document.getElementById(id);
const role = location.pathname === '/capture' ? 'source' : 'watch';
const video = $('video');
const viewport = $('viewport');
const monitor = new LiveMonitor({ staleMs: 2_750 });
const motion = new MotionDetector();
const crying = new CryEpisodes();
const sustainedCry = new SustainedCry();
const crySource = new CrySourceAttribution();
let earlyCry;
let earlyCryAt;
let liveAudioWanted = true;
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
let source;
let fileURL;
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
let review;
let messageOwner;
const clips = new Map();

function status(state) {
  if (lastState !== state) {
    lastState = state;
    $('state').dataset.state = state;
    $('state').querySelector('b').textContent = states[state][0];
    $('cover-title').textContent = states[state][1];
    $('cover-text').textContent = states[state][2];
  }
  $('cover').hidden = state === 'live' || state === 'paused';
  if (fileURL) $('analyze-audio').disabled = state !== 'live' || !remote?.getAudioTracks().length;
  $('file-pause').hidden = !fileURL;
  $('file-pause').textContent = state === 'paused' ? 'Phát tiếp' : 'Tạm dừng';
  if (state !== 'live') $('pose-overlay').hidden = true;
  $('pose').disabled = role !== 'watch' || state !== 'live';
  $('mark-observation').disabled = !fileURL || !['live', 'paused'].includes(state);
  if (config?.localFiles) {
    if (state === 'live') $('state').querySelector('b').textContent = 'Đang phát';
    if (state === 'idle') {
      $('state').querySelector('b').textContent = fileResult || 'Chờ video';
      $('cover-title').textContent = fileResult || 'Chọn video để bắt đầu';
      $('cover-text').textContent = '';
    }
  }
  $('quality').hidden = state !== 'live' || quality !== false;
  $('face-quality').textContent = pose?.label || '';
  $('face-quality').hidden = state !== 'live' || quality !== true || !pose?.label;
  $('frame-time').textContent = fileURL && Number.isFinite(video.duration)
    ? formatPosition(video.currentTime) + ' / ' + formatPosition(video.duration) : frameTime ? 'Khung cuối · ' + time.format(frameTime) : 'Chưa có khung hình';
  $('roi').disabled = role === 'source' || state !== 'live';
  $('record').disabled = role === 'source' || state !== 'live' || !remote || typeof MediaRecorder === 'undefined' || Boolean(capturing);
  placeRegion();
}

function message(text = '', owner = 'ui') {
  messageOwner = text ? owner : null;
  $('problem').textContent = text;
  $('problem').hidden = !text;
}

function announce(text) {
  clearTimeout(toastTimer);
  $('toast').textContent = text;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4_000);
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
  if ((kind === 'lost' && $('alerts').checked)) announce(eventNames[kind]);
  return row;
}

function renderEvents() {
  const type = $('filter').value;
  const date = $('day').value;
  const rows = journal.rows.filter(row => {
    if (type && type !== row.kind) return false;
    if (!date) return true;
    const selected = new Date(date + 'T00:00:00');
    return new Date(row.at).toDateString() === selected.toDateString();
  });
  $('empty').hidden = Boolean(rows.length);
  $('empty').textContent = journal.rows.length ? 'Không có sự kiện theo bộ lọc.' : 'Chưa có sự kiện.';
  $('clear').hidden = !journal.rows.length;
  const items = rows.map(row => {
    const item = document.createElement('li');
    item.className = 'event';
    const heading = document.createElement('b');
    heading.textContent = eventNames[row.kind];
    const detail = document.createElement('small');
    detail.textContent = (Object.hasOwn(observerLabels, row.kind) ? 'Người xem · ' : '') + timeAndDate.format(row.at)
      + (Number.isFinite(row.position) ? ' · Video ' + formatPosition(row.position) : '')
      + (Number.isFinite(row.score) ? ' · Điểm mô hình ' + row.score.toFixed(2) : '')
      + (row.source && Object.hasOwn(crySourceNames, row.source) ? ' · ' + crySourceNames[row.source] : '');
    const label = document.createElement('label');
    label.textContent = 'Đánh dấu';
    const select = document.createElement('select');
    select.append(new Option('Chưa đánh dấu', ''));
    for (const [key, name] of Object.entries(feedbackNames)) select.append(new Option(name, key));
    select.value = row.feedback ?? '';
    select.addEventListener('change', () => {
      journal.mark(row.id, select.value || null);
    });
    label.append(select);
    item.append(heading, detail);
    if (row.kind === 'clip') {
      const href = clips.get(row.id);
      if (href) {
        const button = document.createElement('button');
        button.textContent = 'Xem lại';
        button.type = 'button';
        button.addEventListener('click', () => {
          $('replay').querySelector('video').src = href;
          $('replay').showModal();
        });
        item.append(button);
      } else {
        const note = document.createElement('small');
        note.textContent = 'Đoạn hình lưu trong bộ nhớ của phiên xem.';
        item.append(note);
      }
    }
    if (!Object.hasOwn(observerLabels, row.kind)) item.append(label);
    return item;
  });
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
      if (pose && !selecting && quality === true && !poorSamples) void pose.sample(video, region ?? undefined);
      else if (pose) pose.reset();
    }
    renderStatus();
  };
  frameTask = video.requestVideoFrameCallback(tick);
  void video.play().catch(() => message('Trình duyệt đang chặn phát video. Bấm vào màn hình để tiếp tục.'));
}

function renderStatus() {
  if (!peer && !fileURL) return status('idle');
  if (fileURL && video.paused && video.readyState >= 2 && !video.ended) return status('paused');
  const { state, lost, restored } = monitor.read(performance.now(), {
    waiting: !fileURL && !connection && role === 'watch',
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

function createPeer(key) {
  return new LocalPeer(role, key, {
    onNetwork(ok) {
      if (role === 'watch') networkOK = ok;
      if (ok && messageOwner === 'signal') message();
      renderStatus();
    },
    onCall(call) {
      connection = call;
      $('transport').textContent = call ? 'Đang trao đổi WebRTC' : 'Đang chờ thiết bị';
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
        if (config.pose && !pose) startPose();
        if (!remote.getAudioTracks().length) $('audio-state').textContent = 'Chưa có luồng âm thanh';
        showStream(remote, epoch);
      }
      if (track.kind === 'audio') {
        $('mute').disabled = false;
        $('analyze-audio').disabled = false;
        const syncAudio = () => {
          if (connection !== epoch) return;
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
          $('analyze-audio').disabled = true;
          stopAnalysis();
        }
      });
    },
    onConnection(value) {
      const labels = { connected: 'Đã kết nối WebRTC', failed: 'WebRTC gặp lỗi', disconnected: 'WebRTC gián đoạn' };
      $('transport').textContent = labels[value] ?? 'Đang trao đổi WebRTC';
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
        const fresh = await navigator.mediaDevices.getUserMedia({ video: cameraConstraints, audio: false });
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
  const key = $('key').value.trim();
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
    peer = createPeer(key);
    if (role === 'source') {
      monitor.replace('preview');
      showStream(source, 'preview');
    }
    renderStatus();
    await peer.start(source);
    if (generation !== token) return;
    $('disconnect').disabled = false;
    if (source) watchSourceCamera(source, token);
  } catch (error) {
    if (generation !== token) return;
    await closeSession();
    message(error.name === 'NotAllowedError' ? 'Thiết bị chưa cho phép dùng camera hoặc mic.' : error.message);
  }
}

async function closeSession(keepStats = false) {
  const closing = ++generation;
  const previousPeer = peer;
  const previousFile = fileURL;
  fileURL = null;
  peer = null;
  if (capturing?.state === 'recording') capturing.stop();
  if (previousFile) {
    video.onended = video.onerror = null;
    remote?.getTracks().forEach(track => track.stop());
    video.pause();
    video.removeAttribute('src');
    video.load();
    URL.revokeObjectURL(previousFile);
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
  $('mute').textContent = 'Bật tiếng';
  $('roi').setAttribute('aria-pressed', 'false');
  $('roi').textContent = 'Chọn vùng';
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

function beginRecord() {
  if (!remote || capturing) return;
  const position = fileURL ? video.currentTime : null;
  const recordingGeneration = generation;
  const chunks = [];
  let total = 0;
  try {
    const videoOnly = new MediaStream(remote.getVideoTracks());
    const recorder = new MediaRecorder(videoOnly, { videoBitsPerSecond: 1_200_000 });
    capturing = recorder;
    const timer = setTimeout(() => recorder.state === 'recording' && recorder.stop(), 8_000);
    recorder.ondataavailable = ({ data }) => {
      total += data.size;
      if (total <= 2_500_000 && data.size) chunks.push(data);
    };
    recorder.onerror = () => {
      total = Infinity;
      message('Không thể ghi đoạn hình.');
    };
    recorder.onstop = () => {
      clearTimeout(timer);
      capturing = null;
      $('record').textContent = 'Ghi đoạn 8 giây';
      if (total > 2_500_000 || !chunks.length || generation !== recordingGeneration) return renderStatus();
      while (clips.size >= 5) {
        const id = clips.keys().next().value;
        URL.revokeObjectURL(clips.get(id));
        clips.delete(id);
      }
      const row = journal.add('clip', { position });
      clips.set(row.id, URL.createObjectURL(new Blob(chunks, { type: recorder.mimeType })));
      renderEvents();
      renderStatus();
    };
    recorder.start(500);
    $('record').textContent = 'Đang ghi đoạn…';
    renderStatus();
  } catch {
    capturing = null;
    message('Trình duyệt không thể tạo đoạn xem lại.');
  }
}

function stopAnalysis() {
  sustainedCry.reset();
  earlyCry = null;
  analysis?.close();
  analysis = null;
  crying.reset();
  $('analyze-audio').textContent = 'Phân tích tiếng khóc';
  $('analyze-audio').setAttribute('aria-pressed', 'false');
  if (remote?.getAudioTracks().length) $('audio-state').textContent = 'Đã dừng phân tích';
}

async function toggleAnalysis() {
  if (analysis) return stopAnalysis();
  const track = remote?.getAudioTracks()[0];
  if (!track || (!peer && !fileURL) || !config.cry) return;
  let next;
  try {
    next = new CryAudio(peer ?? fileScorer, track, {
      score(score) {
        if (!Number.isFinite(score)) earlyCry = null;
        if (crying.sample(score) && !sustainedCry.active) {
          const clock = fileURL ? video.currentTime * 1000 : performance.now();
          earlyCry = addEvent('cry', score, fileURL ? video.currentTime : null, crySource.attribute(clock));
          earlyCryAt = fileURL ? video.currentTime : performance.now() / 1000;
        }
      },
      confirm: config.beats ? score => {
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
          renderEvents();
        } else addEvent('crySustained', score, fileURL ? video.currentTime : null, crySrc);
        earlyCry = null;
        if ($('cry-alert').checked) announce(eventNames.crySustained + ' · ' + crySourceNames[crySrc]);
      } : null,
      confirmError() {
        sustainedCry.reset();
        $('audio-state').textContent = 'YAMNet';
        message('BEATs tạm dừng. KoBi vẫn ghi mốc bằng YAMNet.');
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
    $('audio-state').textContent = config.beats ? 'YAMNet + BEATs' : 'YAMNet';
    $('analyze-audio').textContent = 'Dừng phân tích âm thanh';
    $('analyze-audio').setAttribute('aria-pressed', 'true');
  } catch (error) {
    if (analysis === next || !next) {
      stopAnalysis();
      message(error.message);
    }
  }
}

function stopPose() {
  pose?.close();
  pose = null;
  crySource.reset();
  $('pose').setAttribute('aria-pressed', 'false');
}

function startPose() {
  pose = new VideoPose($('pose-overlay'), () => {
    stopPose();
    message('Bộ phân tích hình ảnh chưa sẵn sàng.');
  }, (kind, seconds) => addEvent(kind, null, fileURL ? seconds : null), config.face, peer ?? fileScorer, obs => {
    crySource.observe({
      now: fileURL ? obs.seconds * 1000 : performance.now(),
      clear: quality === true && !poorSamples,
      faces: obs.faces,
      torso: obs.torso,
      faceVisible: obs.faceVisible,
      motionRatio: motion.ratio,
    });
  });
  $('pose').setAttribute('aria-pressed', 'true');
}
$('pose').addEventListener('click', () => pose ? stopPose() : startPose());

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
    if (reply.status === 429) return null;
    if (!reply.ok) throw new Error('Bộ phân tích âm thanh chưa sẵn sàng.');
    return reply.json();
  },
};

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
    if (config.pose) startPose();
    showStream(null, current);
    remote = video.captureStream?.();
    const audio = Boolean(remote?.getAudioTracks().length);
    $('mute').disabled = !audio;
    $('analyze-audio').disabled = !audio;
    $('audio-state').textContent = audio ? (config.beats ? 'YAMNet + BEATs' : config.cry ? 'YAMNet' : 'Chưa cài mô hình') : 'Không có luồng âm thanh';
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
$('export-marks').addEventListener('click', () => {
  if (!review?.events.length) return;
  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([JSON.stringify(review, null, 2)], { type: 'application/json' }));
  link.href = url;
  link.download = 'KoBi-nhat-ky-video.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

for (const [kind, label] of Object.entries(eventNames)) $('filter').append(new Option(label, kind));
$(role + '-nav').setAttribute('aria-current', 'page');
$('connect-form').addEventListener('submit', openSession);
$('disconnect').addEventListener('click', () => { void closeSession(); });
$('filter').addEventListener('change', renderEvents);
$('day').addEventListener('change', renderEvents);
$('clear').addEventListener('click', () => {
  journal.clear();
  if (review) review.events.length = 0;
  $('export-marks').hidden = true;
  for (const href of clips.values()) URL.revokeObjectURL(href);
  clips.clear();
  renderEvents();
});
$('mute').addEventListener('click', () => {
  video.muted = !video.muted;
  $('mute').textContent = video.muted ? 'Bật tiếng' : 'Tắt tiếng';
  void video.play().catch(() => {});
});
$('record').addEventListener('click', beginRecord);
$('analyze-audio').addEventListener('click', () => {
  if (peer) liveAudioWanted = !analysis;
  void toggleAnalysis();
});
$('fullscreen').addEventListener('click', async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (viewport.requestFullscreen) await viewport.requestFullscreen();
    else if (lastState === 'live' && video.webkitEnterFullscreen) video.webkitEnterFullscreen();
    else announce('Thiết bị chưa hỗ trợ toàn màn hình.');
  } catch { announce('Thiết bị chưa mở được toàn màn hình.'); }
});
$('replay').addEventListener('close', () => {
  const player = $('replay').querySelector('video');
  player.pause();
  player.removeAttribute('src');
  player.load();
});
viewport.addEventListener('click', () => { if (video.srcObject) void video.play().catch(() => {}); });
$('roi').addEventListener('click', () => {
  selecting = !selecting;
  pose?.reset();
  crySource.reset();
  if (region) region = null;
  $('roi').textContent = selecting ? 'Hủy chọn' : 'Chọn vùng';
  $('roi').setAttribute('aria-pressed', String(selecting));
  viewport.classList.toggle('selecting', selecting);
  if (selecting) announce('Kéo trên hình để chọn vùng theo dõi.');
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
function endSelection() {
  if (!anchor) return;
  anchor = null;
  if (!region || region.w < 0.05 || region.h < 0.05) region = null;
  selecting = false;
  motion.reset();
  viewport.classList.remove('selecting');
  $('roi').textContent = region ? 'Đổi vùng' : 'Chọn vùng';
  $('roi').setAttribute('aria-pressed', 'false');
  placeRegion();
}
viewport.addEventListener('pointerup', endSelection);
viewport.addEventListener('pointercancel', endSelection);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    if (fileURL) pauseFile();
    else stopAnalysis();
  } else if (peer && liveAudioWanted && !analysis && remote?.getAudioTracks().some(t => t.readyState === 'live' && !t.muted)) void toggleAnalysis();
  renderStatus();
});
window.addEventListener('pagehide', () => { void closeSession(); });
setInterval(renderStatus, 250);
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
  $('subtitle').textContent = 'Chọn thiết bị phát hình và giữ trang này mở.';
  $('journal').hidden = true;
  $('camera-label').textContent = 'Xem trước trên thiết bị';
  $('mute').hidden = $('roi').hidden = $('record').hidden = true;
}
renderEvents();
status('idle');
try {
  const response = await fetch('/api/config', { cache: 'no-store' });
  if (!response.ok) throw new Error();
  config = await response.json();
  $('connect').disabled = false;
  $('key-label').hidden = config.localFiles || config.localViewer;
  $('microphone-label').hidden = config.localFiles || role === 'watch';
  $('analyze-audio').hidden = role !== 'watch' || !config.cry;
  $('cry-alert-label').hidden = role !== 'watch' || !config.beats;
  $('pose').hidden = role !== 'watch' || !config.pose;
  if (config.localFiles) {
    if (role === 'source') location.replace('/');
    $('title').textContent = 'Phân tích video';
    $('connect-title').textContent = 'Video trên máy';
    $('subtitle').hidden = $('connect-form').hidden = true;
    $('file-controls').hidden = false;
    $('review').hidden = false;
    $('cry-alert-label').hidden = !config.beats;
    $('pose').hidden = !config.pose;
    document.querySelector('nav').hidden = true;
    document.querySelector('.local-note').textContent = 'Trên máy này';
    $('connect-hint').textContent = 'Phát và phân tích ở tốc độ 1×.';
    $('disconnect').textContent = 'Dừng';
    $('camera-label').textContent = 'Video';
    status('idle');
  } else {
    if (config.localViewer) {
      if (role === 'source') location.replace('/');
      document.querySelector('nav').hidden = true;
    }
    $('connect').textContent = role === 'source' ? 'Bắt đầu phát' : 'Kết nối';
    $('connect-hint').textContent = config.localViewer ? 'Xem camera trong mạng nhà.' : role === 'source' ? 'Nhập khóa phát.' : 'Nhập khóa xem.';
  }
} catch {
  message('Không đọc được cấu hình máy chủ.');
}
